from azure.cosmos import CosmosClient
from app.core.config import settings
import logging

logger = logging.getLogger(__name__)

# Global client instance
_cosmos_client = None

def initialize_cosmos_client():
    """Initialize Cosmos DB client"""
    global _cosmos_client
    
    if _cosmos_client is not None:
        return _cosmos_client
    
    try:
        # Initialize Cosmos DB client using Managed Identity
        # In production, this would use Managed Identity for authentication
        cosmos_client = CosmosClient(
            account_url=settings.COSMOS_DB_ENDPOINT,
            credential=settings.COSMOS_DB_CREDENTIAL
        )
        
        _cosmos_client = cosmos_client
        logger.info("Cosmos DB client initialized successfully")
        return cosmos_client
        
    except Exception as e:
        logger.error(f"Failed to initialize Cosmos DB client: {str(e)}")
        raise

def get_cosmos_client():
    """Get the initialized Cosmos DB client"""
    if _cosmos_client is None:
        raise Exception("Cosmos DB client not initialized. Call initialize_cosmos_client() first.")
    return _cosmos_client
