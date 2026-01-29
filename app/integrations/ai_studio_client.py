from httpx import AsyncClient
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

class AIStudioClient:
    def __init__(self):
        self.base_url = settings.AI_STUDIO_BASE_URL
        self.client = AsyncClient(timeout=30.0)
        
    async def analyze_incident(self, incident_data):
        """Send incident data to AI Studio for analysis"""
        try:
            # Prepare the payload for AI Studio
            payload = {
                "incident_id": incident_data.id,
                "incident_number": incident_data.incidentNumber,
                "service_now_data": incident_data.serviceNow.dict(),
                # Add other relevant data for AI analysis
            }
            
            # Make asynchronous call to AI Studio
            response = await self.client.post(
                f"{self.base_url}/analyze",
                json=payload
            )
            
            response.raise_for_status()
            
            # Log the transaction
            logger.info(f"AI analysis request sent for incident {incident_data.incidentNumber}")
            
            return response.json()
            
        except Exception as e:
            logger.error(f"Error sending incident {incident_data.incidentNumber} to AI Studio: {str(e)}")
            raise
        finally:
            # Ensure client is closed
            await self.client.aclose()
