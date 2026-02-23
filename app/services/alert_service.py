from app.models.alert import APIErrorResponse, SuccessResponse, AlertRequest, ServiceNowPayload
from app.db.incident_repository import IncidentRepository
from app.core.config import settings
import logging
from typing import Dict, Optional, Tuple, Any
from datetime import datetime
from uuid import uuid4
 

logging.basicConfig(
    level=logging.DEBUG
)    
logging.getLogger("pymongo").setLevel(logging.WARNING)
logging.getLogger("asyncio").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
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
        "incident_number": "incident_number",
        "incident_state": "incident_state",
        "incident_sys_id": "incident_sys_id",
        "incident_created_on": "incident_created_on",
        "caller_id": "caller_id",
        "category": "category",
        "sub_category": "sub_category",
        "channel": "channel",
        "priority": "priority",
        "short_description": "short_description",
        "incident_description": "incident_description"
    }
     
        # "service_name": "service_name",
        # "service_offering": "service_offering",
        # "configuration_index": "configuration_index",
        # "resolver_group": "resolver_group",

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
        
        # Additional validation for links object if present
        if "links" in raw_body and raw_body["links"]:
            links_obj = raw_body["links"]
            if not isinstance(links_obj, dict):
                missing_fields.append("links object must be a valid JSON object")
            else:
                # Check if required URL fields are present in links object
                required_urls = ["service_now_url", "elk_logs_url"]
                for url_field in required_urls:
                    if url_field not in links_obj or not links_obj[url_field]:
                        missing_fields.append(f"links.{url_field}")
 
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
        state = payload.get("incident_state", "").strip().capitalize()
        if state not in self.VALID_STATE:
            errors.append(f"Invalid state '{state}' (only 'New' is allowed)")

        if errors:
            return False, "; ".join(errors)
        return True, ""
    
    async def check_duplicate_incident(self, repository: IncidentRepository, incident_number: str, sys_id: str) -> bool:
        """Check MongoDB for duplicate incident_number and sys_id with specific business logic:
        BUSINESS RULE:
        - Same incident_number + sys_id WITH ANY sn_status = "success" → IS duplicate (return True)
        - Same incident_number + sys_id WITH NO sn_status = "success" → NOT duplicate (return False)
        - No existing incident → NOT duplicate (return False)"""
        try:
            # Find existing incident with the same incident_number and sys_id
            existing_incident = await repository.get_incident(incident_number, sys_id)
            
            # If no existing incident, it's not a duplicate
            if not existing_incident:
                return False
            
            # Get all serviceNow entries for this incident
            service_now_entries = existing_incident.get("serviceNow", [])

            # Check if ANY entry has sn_status = "success"
            has_success_status = any(
                entry.get("sn_status") == "success" 
                for entry in service_now_entries
            )

            # Return True (duplicate) only if success status exists
            return has_success_status
            
        except Exception as e:
            logger.warning(f"Error checking duplicate incident_number {incident_number} and {sys_id}: {str(e)}", exc_info=True)
            return False

    async def _record_service_now_incident(self, repository: IncidentRepository, incident_number: str, sys_id: str, 
                                    sn_payload: Dict[str, Any], response_payload: Dict[str, Any], 
                                    sn_status: str, status: str, error_code: str):
        """Record a ServiceNow incident in MongoDB with proper structure - handles both success and failure cases"""
        try:
            current_time = datetime.now().replace(tzinfo=None)

            new_service_now_entry = {
                "request_payload": sn_payload,
                "response_payload": response_payload,
                "createdAt": current_time,
                "sn_status": sn_status
            }

            # Check if incident already exists (same incident_number + sys_id)
            existing_incident = await repository.get_incident(incident_number, sys_id)

            if existing_incident:
                # Rule: Append to existing serviceNow array (same incident = same array)
                # Only update MongoDB if logging is enabled
                if settings.ENABLE_LOGGING:
                    await repository.update_incident(
                        incident_number=incident_number,
                        sys_id=sys_id,
                        push={"serviceNow": new_service_now_entry},  # Push to array
                        set={  # Update fields (no $set operator!)
                            "status": status,
                            "state": sn_payload.get("incident_state")
                        }
                    )

                    logger.info(
                        f"Appended to existing incident {incident_number}/{sys_id}",
                        extra={"type": "Audit"}
                    )
            else:
                # Create new incident document with initial serviceNow array
                incident_data = {
                    "incident_number": incident_number,
                    "sys_id": sys_id,
                    "source": "ServiceNow",
                    "serviceNow": [new_service_now_entry],
                    "aiStudio": [],                
                    "teams": [],
                    "state": sn_payload.get("incident_state"),
                    "status": status,
                    "createdAt": current_time,
                    "updatedAt": current_time
                }

                # Only create incident in MongoDB if logging is enabled
                if settings.ENABLE_LOGGING:
                    # Create new document
                    repository.create_incident(incident_data)
                    logger.info(
                        f"Created new incident {incident_number}/{sys_id} with initial serviceNow entry",
                        extra={"type": "Audit"}
                    )
        except Exception as e:
            logger.error(f"Failed to record/update ServiceNow incident for incident {incident_number} abd sys_id {sys_id}: {str(e)}", exc_info=True)
 
    async def process_alert(self, sn_payload: Dict[str, Any], request_headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        # Initialize repository early for duplicate checks        
        repository = IncidentRepository()
        incident_number = sn_payload.get("incident_number", "").strip()
        sys_id = sn_payload.get("incident_sys_id", "").strip()  
        
        try:
            #Log Incoming Request(Info Level, Audit Type)
            logger.info(
                f"Incoming alert request from Service Now| Incident Number: {incident_number} and sys_id: {sys_id}",
                extra={"type": "Audit"}
            )
            
            # Validate Headers
            headers_valid, header_err_msg = self.validate_headers(request_headers)
            if not headers_valid:
                logger.debug(f"Error: Invalid request - Header validation failed: {header_err_msg}", extra={"type": "Error"})

                # Use get_api_error directly for response payload
                response_payload, status_code = self.get_api_error(400, header_err_msg)

                # Record rejection in MongoDB
                await self._record_service_now_incident(
                    repository, incident_number, sys_id, sn_payload, 
                    response_payload, "rejected", "SN_REJECTED", status_code
                )
                return response_payload, status_code

            if not isinstance(sn_payload, dict):
                logger.debug(f"Error: Invalid request - Payload is not JSON object: {type(sn_payload)}", extra={"type": "Error"})
                # Use get_api_error directly for response payload
                response_payload, status_code = self.get_api_error(400, "Payload must be a JSON object")

                # Record rejection in MongoDB
                await self._record_service_now_incident(
                    repository, incident_number, sys_id, sn_payload,
                    response_payload, "rejected", "SN_REJECTED", status_code
                )
                return response_payload, status_code
           
            # Validate Mandatory Fields
            fields_valid, field_err_msg = self.validate_mandatory_fields(sn_payload)
            if not fields_valid:
                logger.debug(f"Error: Invalid request - Missing mandatory fields: {field_err_msg}", extra={"type": "Error"})
                # Use get_api_error directly for response payload
                response_payload, status_code = self.get_api_error(422, field_err_msg)

                # Record rejection in MongoDB
                await self._record_service_now_incident(
                    repository, incident_number, sys_id, sn_payload,
                    response_payload, "rejected", "SN_REJECTED", status_code
                )
                return response_payload, status_code
            
            # Validate Business Rules (Priority + Status)
            rule_valid, rule_err_msg = self.validate_business_rules(sn_payload)
            if not rule_valid:
                logger.debug(f"Error: Invalid request - Business rule violation: {rule_err_msg}", extra={"type": "Error"})
                # Use get_api_error directly for response payload
                response_payload, status_code = self.get_api_error(422, rule_err_msg)

                # Record rejection in MongoDB
                await self._record_service_now_incident(
                    repository, incident_number, sys_id, sn_payload,
                    response_payload, "rejected", "SN_REJECTED", status_code
                )
                return response_payload, status_code
            
            is_duplicate = await self.check_duplicate_incident(repository, incident_number, sys_id)

            # Create success response (handles duplicate/non-duplicate cases)
            if is_duplicate:
                message = f"Received ServiceNow alert {incident_number}/{sys_id} (duplicate - existing success status)"
                sn_status = "duplicate"
                status = "SN_REJECTED"
                status_code = 400
                logger.info(f"Processing duplicate incident: {incident_number}", extra={"type": "Audit"})
                response_payload, status_code = self.get_api_error(status_code, message)
                
            else:
                message = f"Received ServiceNow alert {incident_number}/{sys_id} and queued for processing"
                sn_status = "success"
                status = "SN_SUCCESS"
                status_code = 200
                logger.info(f"Processing new/valid incident: {incident_number}", extra={"type": "Audit"})

            if status_code ==200:
            # Create success response
                success_response = SuccessResponse(
                    status="200",
                    incident_number=incident_number,
                    message=message
                )
                response_payload = success_response.model_dump(exclude_none=True)
            
            # Create incident data with proper structure
            await self._record_service_now_incident(
                repository, incident_number, sys_id, sn_payload,
                response_payload,sn_status,status, status_code
            )

            logger.info(f"Alert processed successfully - {incident_number} (stored in MongoDB)", extra={"type": "Audit"})
 
            return response_payload, status_code
 
        except Exception as e:
            logger.error(f"Unexpected error processing alert: {str(e)}", exc_info=True)
            return self.get_api_error(500, f"Server error: {str(e)[:100]}")
