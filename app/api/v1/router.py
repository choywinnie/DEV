from fastapi import APIRouter, Request, BackgroundTasks
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from typing import Dict, Optional
from app.services.alert_service import AlertHandler, APIErrorResponse, SuccessResponse
from app.background.ai_processing import process_ai_analysis
import logging
 
router = APIRouter()
alert_handler = AlertHandler()

class ServiceNowLinks(BaseModel):
    service_now_url: str
    elk_logs_url: str
 
class ServiceNowBody(BaseModel):
  incident_number: str
  incident_state: str
  incident_sys_id: str
  incident_created_on: str
  service_name: str
  service_offering: str
  caller_id: str
  category: str
  sub_category: str
  configuration_index: str
  resolver_group: str
  channel: str
  priority: str
  short_description: str
  incident_description: str
  links: ServiceNowLinks
 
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
async def receive_alert(
    request: Request, 
    raw_body: Dict = None,
    background_tasks: BackgroundTasks = None
):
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
 
    incident_number = raw_body.get("incident_number","").strip()
    sys_id = raw_body.get("incident_sys_id","").strip()
 
    try:
        #Validate and Log ServiceNow Payload
        handler_response, handler_status = await alert_handler.process_alert(raw_body, dict(request.headers))
        if handler_status != 200:
            error_model = APIErrorResponse(**handler_response)
            return JSONResponse(
                status_code=handler_status,
                content=error_model.model_dump(exclude_none=True)
            )
        
        #Add background task (ai_processing.py)
        if background_tasks:
            background_tasks.add_task(
                process_ai_analysis,
                incident_number,
                sys_id,
                raw_body
            )

        success_model = SuccessResponse(
            status="200",
            incident_number=incident_number,
            message=f"Received ServiceNow alert {incident_number} and {sys_id} and queued for processing"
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
