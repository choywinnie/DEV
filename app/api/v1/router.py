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
