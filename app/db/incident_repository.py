from bson.objectid import ObjectId, InvalidId
from pymongo import MongoClient
from app.db.mongo_client import get_mongo_client
from typing import Optional
import logging

logger = logging.getLogger(__name__)

class IncidentRepository:
    def __init__(self):
        self.client = get_mongo_client()
        self.database_name = "aiops"
        self.collection_name = "incidents"

        self.database = self.client[self.database_name]
        self.collection = self.database[self.collection_name]
        
        self._verify_database_and_collection()
    
    def _verify_database_and_collection(self):
        """Check if database and collection exist, create if they don't"""
        try:
            databases = self.client.list_database_names()
            if self.database_name not in databases:
                logger.info(f"Database '{self.database_name}' does not exist, will be created on first write")
            
            collections = self.database.list_collection_names()
            if self.collection_name not in collections:
                logger.info(f"Collection '{self.collection_name}' does not exist, will be created on first write")
                
        except Exception as e:
            logger.error(f"Error verifying database/collection existence: {str(e)}")
            raise

    def create_incident(self, incident: dict):
        incident_number = incident.get("incident_number", "unknown")

        try:
            # Directly insert dictionary into MongoDB (no serialization needed)
            if incident_number != "unknown":
                result = self.collection.insert_one(incident)
                logger.info(f"Incident {incident_number} created successfully with ID: {result.inserted_id}")
                return result
            else:
                logger.error(f"Error creating incident {incident_number}")

        except Exception as e:
            # Safe error logging - no dot notation on dict
            logger.error(f"Error creating incident {incident_number}: {str(e)}")
            raise

    def get_incident(self, incident_number: str) -> Optional[dict]:
        """Get incident by incident_number (logical partition key)"""
        try:
            incident_doc = self.collection.find_one({"incident_number": incident_number})
            # Return raw dictionary instead of Pydantic model
            return incident_doc if incident_doc else None
        except Exception as e:
            logger.error(f"Error retrieving incident {incident_number}: {str(e)}")
            raise

    def update_incident_status(self, incident_number: str, status: str):
        """Update incident status by incident_number (logical partition key)"""
        try:
            result = self.collection.update_one(
                {"incident_number": incident_number},
                {"$set": {"status": status}}
            )
            if result.matched_count == 0:
                raise Exception(f"Incident {incident_number} not found")
            logger.info(f"Incident {incident_number} status updated to: {status}")
            return result
        except Exception as e:
            logger.error(f"Error updating incident {incident_number} status: {str(e)}")
            raise
