from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from typing import Dict
from app.models.alert import AlertRequest
from app.services.alert_service import AlertHandler, APIErrorResponse, SuccessResponse
import logging
 
router = APIRouter()
alert_handler = AlertHandler()
 
class ServiceNowBody(BaseModel):
  number: str
  state: str
  sys_id: str
  created: str
  service_offering: str
  caller: str
  category: str
  subcategory: str
  configuration_item: str
  resolver_group: str
  channel: str
  class_field: str = Field(alias='class')
  location: str
  priority: str
  severity: str
  short_description: str
  description: str
 
def extract_incident_number(raw_body: dict) -> str:
    return raw_body.get("number", "").strip()
 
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
    """MongoDB connectivity check"""
    from app.db.mongo_client import get_mongo_client
    import logging
    
    try:
        # Get the MongoDB client
        client = get_mongo_client()
        
        # Perform a simple operation to verify connectivity
        # Try to ping the database to verify connection
        client.admin.command('ping')
        
        return {
            "status": "ok",
            "database": "mongodb"
        }
    except Exception as e:
        logging.error(f"MongoDB connectivity error: {str(e)}")
        return {
            "status": "error",
            "database": "mongodb",
            "error": str(e)
        }
