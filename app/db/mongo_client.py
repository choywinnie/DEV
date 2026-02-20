from pymongo import MongoClient
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

# Global client instance
_mongo_client = None

def initialize_mongo_client():
    """Initialize MongoDB client"""
    global _mongo_client
    if _mongo_client is not None:
        return _mongo_client
    
    try:
        # Initialize MongoDB client
        mongo_client = MongoClient(settings.MONGO_DB_ENDPOINT)
        
        # Test the connection
        mongo_client.admin.command('ping')
        
        _mongo_client = mongo_client
        logger.info("MongoDB client initialized successfully")
        return mongo_client
        
    except Exception as e:
        logger.error(f"Failed to initialize MongoDB client: {str(e)}")
        raise

def get_mongo_client():
    """Get the initialized MongoDB client"""
    if _mongo_client is None:
        raise Exception("MongoDB client not initialized. Call initialize_mongo_client() first.")
    return _mongo_client
