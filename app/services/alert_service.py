from app.models.alert import AlertRequest, APIErrorResponse, SuccessResponse
from app.db.incident_repository import IncidentRepository
from app.background.ai_processing import process_ai_analysis
from app.core.config import settings
import logging
from typing import Dict, Optional, Tuple, Any
from app.integrations.teams_client import TeamsClient
from datetime import datetime
from uuid import uuid4
 

logging.basicConfig(
    level=logging.DEBUG
)    
logging.getLogger("pymongo").setLevel(logging.WARNING)
logging.getLogger("asyncio").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)
 
API_ERROR_DEFAULTS = {
    400: APIErrorResponse(
        status="400",
        message="BAD REQUEST",
        detail="Invalid request format or missing required parameters"
    ),
    401: APIErrorResponse(
        status="401",
        message="UNAUTHORIZED",
        detail="Authentication required or invalid credentials"
    ),
    405: APIErrorResponse(
        status="405",
        message="METHOD NOT ALLOWED",
        detail="Only POST method is supported for this endpoint"
    ),
    422: APIErrorResponse(
        status="422",
        message="UNPROCESSABLE ENTITY",
        detail="UNPROCESSABLE ENTITY"
    ),
    500: APIErrorResponse(
        status="500",
        message="INTERNAL SERVER ERROR",
        detail="Server encountered an unexpected condition"
    ),
    502: APIErrorResponse(
        status="502",
        message="BAD GATEWAY",
        detail="Upstream service returned an invalid response"
    ),
    504: APIErrorResponse(
        status="504",
        message="GATEWAY TIMEOUT",
        detail="Upstream service did not respond in time"
    )
}
 
class AlertHandler:
    REQUIRED_HEADERS = {
        "content-type": "application/json",
        "accept": "application/json",
        "user-agent": None,
        "x-servicenow-instance": None,
        "x-servicenow-table": None,
        "x-servicenow-event": None,
        "x-servicenow-domain": None,
        "authorization": None
    }
 
    MANDATORY_FIELDS = {
        "number": "number",
        "state": "state",
        "sys_id": "sys_id",
        "created": "created",
        "service_offering": "service_offering",
        "caller": "caller",
        "category": "category",
        "subcategory": "subcategory",
        "configuration_item": "configuration_item",
        "resolver_group": "resolver_group",
        "channel": "channel",
        "class": "class",
        "location": "location",
        "priority": "priority",
        "severity": "severity",
        "short_description": "short_description",
        "description": "description"
    }

    # Valid values for validation rules
    VALID_PRIORITIES = ["P3", "P4"]
    VALID_STATE = ["New"]  # Case-insensitive validation
 
    def get_api_error(self, status_code: int, detail: Optional[str] = None) -> Tuple[Dict[str, Any], int]:
        error_model = API_ERROR_DEFAULTS.get(status_code, API_ERROR_DEFAULTS[500]).model_copy()
        if detail:
            error_model.detail = detail
        return error_model.model_dump(exclude_none=True), status_code
 
    def validate_headers(self, headers: Dict[str, Any]) -> Tuple[bool, str]:
        normalized_headers = {k.lower(): v.strip() if (v and v.strip()) else "" for k, v in headers.items()}
        header_errors = []
 
        for hdr_key, expected_val in self.REQUIRED_HEADERS.items():
            if hdr_key not in normalized_headers:
                header_errors.append(f"Missing required header: {hdr_key.title()}")
            elif normalized_headers[hdr_key] == "":
                header_errors.append(f"Missing required values in header {hdr_key.title()}")
            elif hdr_key in ["content-type", "accept"] and normalized_headers[hdr_key] != expected_val:
                header_errors.append(f'Invalid {hdr_key.title()} header: must be "application/json"')
 
        if header_errors:
            return False, " ,".join(header_errors)
        return True, ""
 
    def validate_mandatory_fields(self, raw_body: Dict[str, Any]) -> Tuple[bool, str]:
        missing_fields = []
        for field_key, display_name in self.MANDATORY_FIELDS.items():
            field_val = raw_body.get(field_key, "").strip()
            if not field_val:
                missing_fields.append(display_name)
 
        if missing_fields:
            return False, f"Missing {', '.join(missing_fields)} value"
        return True, ""
 
    def validate_business_rules(self, payload: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Validate business rules:
        1. priority must be P3/P4 (case-insensitive)
        2. state must be "New" (case-insensitive)
        """
        errors = []

        # Validate priority
        priority = payload.get("priority", "").strip().upper()
        if priority not in self.VALID_PRIORITIES:
            errors.append(f"Invalid priority '{priority}' (only P3/P4 are allowed)")

        # Validate state (case-insensitive check)
        state = payload.get("state", "").strip().capitalize()
        if state not in self.VALID_STATE:
            errors.append(f"Invalid state '{state}' (only 'New' is allowed)")

        if errors:
            return False, "; ".join(errors)
        return True, ""
    
    def check_duplicate_incident(self, repository: IncidentRepository, incident_number: str, sys_id: str) -> bool:
        """Check MongoDB for duplicate incident_number and sys_id (returns True if duplicate exists)"""
        try:
            existing_incident = repository.collection.find_one(
            { 
              "incident_number": incident_number,
              "sys_id": sys_id
            },
                {"_id": 1}  # Only fetch ID to minimize load
            )
            return existing_incident is not None
        except Exception as e:
            logger.warning(f"Access: Error checking duplicate incident {incident_number} and {sys_id}: {str(e)}", exc_info=True)
            return False
    
    async def process_alert(self, sn_payload: Dict[str, Any], request_headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        # Initialize repository early for duplicate checks        
        repository = IncidentRepository()
        incident_number = sn_payload.get("number", "").strip()
        sys_id = sn_payload.get("sys_id", "").strip()  
        
        try:
            #Log Incoming Request(Info Level, Audit Type)
            logger.info(
                f"Incoming alert request | Incident Number: {incident_number}",
                extra={"type": "Audit", "incident_number": incident_number}
            )
            
            #Valid Headers
            headers_valid, header_err_msg = self.validate_headers(request_headers)
            if not headers_valid:
                logger.debug(f"Error: Invalid request - Header validation failed: {header_err_msg}", extra={"type": "Error", "incident_number": incident_number})
                return self.get_api_error(400, header_err_msg)

            if not isinstance(sn_payload, dict):
                logger.debug(f"Error: Invalid request - Payload is not JSON object: {type(sn_payload)}", extra={"type": "Error", "incident_number": incident_number})
                return self.get_api_error(400, "Payload must be a JSON object")
           
            # Validate Mandatory Fields
            fields_valid, field_err_msg = self.validate_mandatory_fields(sn_payload)
            if not fields_valid:
                logger.debug(f"Error: Invalid request - Missing mandatory fields: {field_err_msg}", extra={"type": "Error", "incident_number": incident_number})
                return self.get_api_error(422, field_err_msg)
            
            #Validate Business Rules (Priority + Status)
            rule_valid, rule_err_msg = self.validate_business_rules(sn_payload)
            if not rule_valid:
                logger.debug(f"Error: Invalid request - Business rule violation: {rule_err_msg}", extra={"type": "Error", "incident_number": incident_number})
                return self.get_api_error(422, rule_err_msg)
            
            #Duplicate incident_number and sys_id Check
            if self.check_duplicate_incident(repository, incident_number, sys_id):
                logger.debug(f"Duplicate incident detected - {incident_number} and {sys_id}", extra={"type": "Audit", "incident_number": incident_number})
                return self.get_api_error(400, f"Duplicate incident number and sys_id: {incident_number} and {sys_id} (already exists)")

            success_response = SuccessResponse(
                status="200",
                incident_number=incident_number,
                message=f"Received ServiceNow alert {incident_number} ans {sys_id} and queued for processing"
            )
            optimized_response_payload = success_response.model_dump(exclude_none=True)
            # Create proper incident structure with serviceNow nesting
            current_time = datetime.now().replace(tzinfo=None)
            incident_data = {
                "incident_number": incident_number,
                "sys_id": sys_id,
                "source": "ServiceNow",
                "serviceNow": {
                    "request_payload": sn_payload,
                    "response_payload": optimized_response_payload,
                    "createdAt": current_time
                },
                "teams": {
                    "request_payload": None,
                    "response_payload": None,
                    "createdAt": None
                },
                "aiStudio": {
                    "request_payload": None,
                    "response_payload": None,
                    "createdAt": None
                },
                "state": sn_payload.get("state"),
                "createdAt": current_time,
                "updatedAt": current_time
            }
            
            # Persist structured incident data
            repository.create_incident(incident_data)
            logger.info(f"Alert processed successfully - {incident_number} (stored in MongoDB)", extra={"type": "Audit", "incident_number": incident_number})
            
            #await process_ai_analysis(incident_number)
 
            return optimized_response_payload, 200
 
        except Exception as e:
            logger.error(f"Unexpected error processing alert: {str(e)}", exc_info=True)
            return self.get_api_error(500, f"Server error: {str(e)[:100]}")
