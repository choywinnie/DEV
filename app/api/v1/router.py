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

@router.get("/health-database")
async def health_database():
    """Cosmos DB connectivity check"""
    from app.db.cosmos_client import get_cosmos_client
    from azure.cosmos.exceptions import CosmosHttpResponseError
    import logging
    
    try:
        # Get the Cosmos DB client
        client = get_cosmos_client()
        
        # Perform a simple operation to verify connectivity
        # Try to list databases to verify connection
        list(client.list_databases())
        
        return {
            "status": "ok",
            "database": "cosmosdb"
        }
    except CosmosHttpResponseError as e:
        logging.error(f"Cosmos DB connectivity error: {str(e)}")
        return {
            "status": "error",
            "database": "cosmosdb",
            "error": str(e)
        }
    except Exception as e:
        logging.error(f"Unexpected error in health-database check: {str(e)}")
        return {
            "status": "error",
            "database": "cosmosdb",
            "error": str(e)
        }
