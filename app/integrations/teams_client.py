from httpx import AsyncClient
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

class TeamsClient:
    def __init__(self):
        self.base_url = settings.TEAMS_BASE_URL
        self.client = AsyncClient(timeout=30.0)
        
    async def send_message(self, channel_id: str, message: dict):
        """Send a message to Microsoft Teams"""
        try:
            # Prepare the message payload
            payload = {
                "channel_id": channel_id,
                "message": message
            }
            
            # Make asynchronous call to Teams API
            response = await self.client.post(
                f"{self.base_url}/send",
                json=payload
            )
            
            response.raise_for_status()
            
            # Log the transaction
            logger.info(f"Message sent to Teams channel {channel_id}")
            
            return response.json()
            
        except Exception as e:
            logger.error(f"Error sending message to Teams: {str(e)}")
            raise
        finally:
            # Ensure client is closed
            await self.client.aclose()
