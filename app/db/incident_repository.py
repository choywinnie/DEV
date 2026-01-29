from azure.cosmos import CosmosClient
from app.db.cosmos_client import get_cosmos_client
from app.models.alert import AlertRequest
from typing import Optional
import logging

logger = logging.getLogger(__name__)

class IncidentRepository:
    def __init__(self):
        self.client: CosmosClient = get_cosmos_client()
        self.database_name = "aiops"
        self.container_name = "incidents"
        
        # Get or create database and container
        try:
            self.database = self.client.get_database_client(self.database_name)
        except Exception:
            self.database = self.client.create_database(self.database_name)
            
        try:
            self.container = self.database.get_container_client(self.container_name)
        except Exception:
            self.container = self.database.create_container(
                id=self.container_name,
                partition_key={"kind": "Hash", "paths": ["/incidentNumber"]}
            )

    async def create_incident(self, incident: AlertRequest):
        """Create a new incident record in Cosmos DB"""
        try:
            # Convert Pydantic model to dict for Cosmos DB
            incident_dict = incident.dict()
            
            # Insert into Cosmos DB
            result = self.container.create_item(body=incident_dict)
            logger.info(f"Incident {incident.incidentNumber} created successfully")
            return result
        except Exception as e:
            logger.error(f"Error creating incident {incident.incidentNumber}: {str(e)}")
            raise

    async def get_incident(self, incident_id: str) -> Optional[AlertRequest]:
        """Retrieve an incident by ID"""
        try:
            # Query by ID
            query = f"SELECT * FROM c WHERE c.id = '{incident_id}'"
            items = list(self.container.query_items(query, enable_cross_partition_query=True))
            
            if items:
                # Convert back to Pydantic model
                return AlertRequest(**items[0])
            return None
        except Exception as e:
            logger.error(f"Error retrieving incident {incident_id}: {str(e)}")
            raise

    async def update_incident_status(self, incident_id: str, status: str):
        """Update incident status"""
        try:
            # Get current incident
            incident = await self.get_incident(incident_id)
            if not incident:
                raise Exception(f"Incident {incident_id} not found")
            
            # Update status
            incident.status = status
            incident.updatedAt = incident.updatedAt  # This will be updated by Pydantic
            
            # Replace in Cosmos DB
            self.container.upsert_item(body=incident.dict())
            logger.info(f"Incident {incident_id} status updated to {status}")
            
        except Exception as e:
            logger.error(f"Error updating incident {incident_id} status: {str(e)}")
            raise
