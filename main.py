from fastapi import FastAPI
from app.api.v1.router import router
from app.db.mongo_client import initialize_mongo_client
from app.core.config import settings
import logging
import uvicorn


# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="AIOps Application",
    version="1.0.0",
    description="Backend API for IT incident alerts orchestration with AI-driven analysis"
)

# Initialize Mongo DB client
initialize_mongo_client()

# Include API routers
app.include_router(router, prefix="/v1")

@app.get("/")
async def health_check():
    """Application liveness check"""
    return {
        "status": "ok",
        "service": "aiops-application"
    }

@app.get("/health")
async def health_check():
    """Application liveness check"""
    return {
        "status": "ok",
        "service": "aiops-application"
    }

@app.get("/health-database")
async def health_database():
    """Mongo DB connectivity check"""
    from app.db.mongo_client import get_mongo_client
    try:
        # Get the MongoDB client and test connectivity
        client = get_mongo_client()
        # Perform a simple ping operation to test connectivity
        client.admin.command('ping')
        return {
            "status": "ok",
            "database": "mongodb"
        }
    except Exception as e:
        logger.error(f"MongoDB connectivity check failed: {str(e)}")
        raise

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
