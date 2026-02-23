from app.db.mongo_client import get_mongo_client
from typing import Optional, Dict, Any
import logging
from datetime import datetime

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
        sys_id = incident.get("sys_id", "unknown")

        try:
            # Directly insert dictionary into MongoDB
            if incident_number != "unknown":
                result = self.collection.insert_one(incident)
                logger.info(f"Incident {incident_number} and sys_id {sys_id} created successfully with ID: {result.inserted_id}")
                return result
            else:
                logger.error(f"Error creating incident_number {incident_number} and sys_id {sys_id} ")

        except Exception as e:
            # Safe error logging - no dot notation on dict
            logger.error(f"Error creating incident_number {incident_number}and sys_id {sys_id}: {str(e)}")
            raise

    async def get_incident(self, incident_number: str, sys_id: str) -> Optional[dict]:
        """Get incident by incident_number and sys_id (logical partition key)"""
        try:
            incident_doc = self.collection.find_one(
                {"incident_number": incident_number, "sys_id": sys_id}
            )
            # Return raw dictionary instead of Pydantic model
            return incident_doc if incident_doc else None
        except Exception as e:
            logger.error(f"Error retrieving incident_number {incident_number} and sys_id {sys_id}: {str(e)}")
            raise

    async def update_incident(
        self,
        incident_number: str,
        sys_id: str,
        push: Optional[Dict[str, Any]] = None,
        set: Optional[Dict[str, Any]] = None
    ):
        """
        - push: { "serviceNow": entry } OR { "aiStudio": entry } OR { "teams": entry }
        - set: { "status": "SN_RECEIVED", "ai_studio_sessionId": "..." }
        """
        if not incident_number or not sys_id:
            raise ValueError("incident_number and sys_id are required")

        # Build update operations
        update_ops = {}

        # Handle array push (genuine $push for multiple entries)
        if push and isinstance(push, dict):
            update_ops["$push"] = push

        # Handle field updates (always include updatedAt)
        if set and isinstance(set, dict):
            set["updatedAt"] = datetime.now().replace(tzinfo=None) 
            update_ops["$set"] = set

        if not update_ops:
            return None

        try:
            result = self.collection.update_one(
                {"incident_number": incident_number, "sys_id": sys_id},
                update_ops
            )

            if result.matched_count == 0:
                logger.warning(f"No incident found for update: {incident_number}/{sys_id}")
            else:
                logger.info(
                    f"Updated incident {incident_number}/{sys_id} | "
                    f"Push: {list(push.keys()) if push else 'none'} | "
                    f"Set: {list(set.keys()) if set else 'none'}"
                )
            return result
        except Exception as e:
            logger.error(f"Failed to update incident {incident_number}/{sys_id}: {str(e)}", exc_info=True)
            raise
