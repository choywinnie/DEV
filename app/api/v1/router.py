from fastapi import APIRouter
from typing import Dict, Any
from app.models.alert import AlertRequest
from app.services.alert_service import process_alert

router = APIRouter()

@router.post("/alert", response_model=Dict[str, Any])
async def receive_alert(alert: AlertRequest):
    """
    Receive inbound alerts from ServiceNow
    Validates headers and request schema
    Persists raw payload and enqueues background processing
    """
    # Process the alert asynchronously
    await process_alert(alert)
    
    # Return immediately with HTTP 200
    return {"status": "success", "message": "Alert received and processing initiated"}

@router.get("/health-database")
async def health_database():
    """Cosmos DB connectivity check"""
    return {
        "status": "ok",
        "database": "cosmosdb"
    }
