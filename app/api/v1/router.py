from fastapi import APIRouter, Request, BackgroundTasks
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from typing import Dict, Optional
from app.services.alert_service import AlertHandler, APIErrorResponse, SuccessResponse
from app.background.ai_processing import process_ai_analysis
from app.db.incident_repository import IncidentRepository
from app.integrations.ai_studio_client import AIStudioClient
import logging
 
router = APIRouter()
 
@router.post("/alerts", response_model=SuccessResponse)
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
 
    # Initialize repository and handler inside the function to avoid import issues
    repository = IncidentRepository()
    alert_handler = AlertHandler(repository)
    ai_client = AIStudioClient()  # Add this line to create the AI client
 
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
                raw_body,
                repository,
                ai_client
            )
        else:
            logging.info("AI processing has been skipped.")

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
            status="400",
            message="Server encountered an unexpected condition",
            detail=f"Server error: {str(e)[:100]}",
            incident_number=incident_number
        )
        return JSONResponse(
            status_code=400,
            content=error_model.model_dump(exclude_none=True)
        )
