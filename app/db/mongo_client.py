from pymongo import MongoClient
from app.core.config import settings
import logging
import os

logger = logging.getLogger(__name__)

# Global client instance
_mongo_client = None

def initialize_mongo_client():
    """Initialize MongoDB client based on environment"""
    global _mongo_client
    if _mongo_client is not None:
        return _mongo_client
    
    try:
        # Check if we're in local environment
        if settings.ENVIRONMENT == "local":
            # Use direct MongoDB endpoint for local development
            logger.info("Using local MongoDB connection")
            mongo_client = MongoClient(settings.MONGO_DB_ENDPOINT)
        else:
            # Use Azure MSI for non-local environments (develop, production, etc.)
            logger.info("Using Azure MSI for MongoDB connection")
            # Get connection string from environment variable for non-local environments
            # This assumes the connection string is stored in an environment variable
            # For Azure environments, we'll use the existing approach from the original file
            key_vault_url = os.environ.get("KEY_VAULT_URL")
            secret_name = os.environ.get("COSMOS_MONGO_CONN_SECRET_NAME")
            
            if not key_vault_url or not secret_name:
                raise ValueError("KEY_VAULT_URL and COSMOS_MONGO_CONN_SECRET_NAME must be set for Azure environments")
                
            from azure.identity import DefaultAzureCredential
            from azure.keyvault.secrets import SecretClient
            
            # Uses Managed Identity automatically in Azure (AKS/App Service/VM/etc.)
            credential = DefaultAzureCredential()
            
            # Read the full Cosmos Mongo connection string from Key Vault
            secret_client = SecretClient(vault_url=key_vault_url, credential=credential)
            mongo_conn_str = secret_client.get_secret(secret_name).value
            
            # Connect with PyMongo
            mongo_client = MongoClient(mongo_conn_str, serverSelectionTimeoutMS=30000)
        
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
