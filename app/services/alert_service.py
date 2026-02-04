from app.models.alert import AlertRequest, APIErrorResponse, SuccessResponse
from app.db.incident_repository import IncidentRepository
from app.background.ai_processing import process_ai_analysis
from app.core.config import settings
import logging
from typing import Dict, Optional, Tuple, Any
 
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
        "incident_number": "Incident_number",
        "category": "Category",
        "subcategory": "Subcategory",
        "cmdb_ci": "Cmdb_ci",
        "assignment_group": "Assignment_group",
        "contact_type": "Contact_type",
        "priority": "Priority",
        "severity": "Severity",
        "short_description": "Short_description",
        "description": "Description"
    }
 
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
 
    def _store_servicenow_payload(self, payload: Dict[str, Any]) -> None:
        logger.info(f"Storing raw ServiceNow payload for incident: {payload.get('incident_number', 'unknown')}")
 
    async def process_alert(self, sn_payload: Dict[str, Any], request_headers: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
        try:
            incident_number = sn_payload.get("incident_number", "").strip()
 
            headers_valid, header_err_msg = self.validate_headers(request_headers)
            if not headers_valid:
                return self.get_api_error(400, header_err_msg)
           
            if not isinstance(sn_payload, dict):
                return self.get_api_error(400, "Payload must be a JSON object")
           
            self._store_servicenow_payload(sn_payload)
 
            fields_valid, field_err_msg = self.validate_mandatory_fields(sn_payload)
            if not fields_valid:
                return self.get_api_error(422, field_err_msg)
 
            success_model = SuccessResponse(
                status="200",
                incident_number=incident_number,
                message=f"Received ServiceNow alert {incident_number} and queued for processing"
            )
            return success_model.model_dump(exclude_none=True), 200
 
        except Exception as e:
            logger.error(f"Unexpected error processing alert: {str(e)}", exc_info=True)
            return self.get_api_error(500, f"Server error: {str(e)[:100]}")
 
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from typing import Dict
from app.models.alert import AlertRequest
from app.services.alert_service import AlertHandler, APIErrorResponse, SuccessResponse
import logging
 
router = APIRouter()
alert_handler = AlertHandler()
 
class ServiceNowAdditionalInfo(BaseModel):
    alert_id: str
    alert_severity: str
    event_source: str
    correlation_id: str
    trigger_type: str
 
class ServiceNowLinks(BaseModel):
    record_url: str
    api_url: str
 
class ServiceNowBody(BaseModel):
    event: str
    incident_number: str
    service_offering: str = Field(..., alias="Service Offering")
    category: str
    subcategory: str
    cmdb_ci: str
    assignment_group: str
    priority: str
    impact: str
    urgency: str
    severity: str
    assigned_to: str
    caller_id: str
    short_description: str
    description: str
    opened_by: str
    opened_at: str
    business_service: str
    location: str
    contact_type: str
    watch_list: str
    work_notes: str
    comments: str
    additional_info: ServiceNowAdditionalInfo
    links: ServiceNowLinks
 
def extract_incident_number(raw_body: dict) -> str:
    return raw_body.get("incident_number", "").strip()
 
@router.api_route("/alert", methods=["GET", "PUT", "DELETE", "PATCH"])
async def method_not_allowed():
    error_model = APIErrorResponse(
        status="405",
        message="METHOD NOT ALLOWED",
        detail="Only POST method is supported for this endpoint"
    )
    return JSONResponse(
        status_code=405,
        content=error_model.model_dump(exclude_none=True)
    )
 
@router.post("/alert", response_model=SuccessResponse)
async def receive_alert(request: Request, raw_body: Dict = None):
    if raw_body is None:
        error_model = APIErrorResponse(
            status="400",
            message="Invalid request format or missing required parameters",
            detail="Missing required request body: JSON payload is required"
        )
        return JSONResponse(
            status_code=400,
            content=error_model.model_dump(exclude_none=True)
        )
 
    incident_number = extract_incident_number(raw_body)
 
    try:
        body = ServiceNowBody(**raw_body)
        handler_response, handler_status = await alert_handler.process_alert(raw_body, dict(request.headers))
        if handler_status != 200:
            error_model = APIErrorResponse(**handler_response)
            return JSONResponse(
                status_code=handler_status,
                content=error_model.model_dump(exclude_none=True)
            )
        success_model = SuccessResponse(
            status="200",
            incident_number=incident_number,
            message=f"Received ServiceNow alert {incident_number} API call"
        )
        return JSONResponse(
            status_code=200,
            content=success_model.model_dump(exclude_none=True)
        )
 
    except Exception as e:
        logging.error(f"Unexpected error: {str(e)}", exc_info=True)
        error_model = APIErrorResponse(
            status="500",
            message="Server encountered an unexpected condition",
            detail=f"Server error: {str(e)[:100]}",
            incident_number=incident_number
        )
        return JSONResponse(
            status_code=500,
            content=error_model.model_dump(exclude_none=True)
        )
 