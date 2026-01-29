from app.models.alert import AlertRequest
from app.db.incident_repository import IncidentRepository
from app.background.ai_processing import process_ai_analysis
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

async def process_alert(alert: AlertRequest):
    """
    Process incoming alert from ServiceNow
    - Persist raw payload in Cosmos DB
    - Enqueue background processing for AI analysis
    """
    try:
        # Initialize repository
        repository = IncidentRepository()
        
        # Persist raw payload immediately
        await repository.create_incident(alert)
        
        # Queue background processing for AI analysis
        # This will run asynchronously without blocking the HTTP response
        await process_ai_analysis(alert.id)
        
        logger.info(f"Alert {alert.incidentNumber} processed successfully")
        
    except Exception as e:
        logger.error(f"Error processing alert {alert.incidentNumber}: {str(e)}")
        raise
