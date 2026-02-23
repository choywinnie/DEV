from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    # Application settings
    APP_NAME: str = "AIOps Application"
    VERSION: str = "1.0.0"
    
    # Teams Bot Config
    TEAMS_BOT_PORT: int = 3978
    CLIENT_ID: str = ""
    CLIENT_SECRET: str = ""
    BOT_TYPE: str = "UserAssignedMsi"
    TENANT_ID: str = ""
    CARD_TEMPLATE_PATH: str
        
    # Database settings
    MONGO_DB_ENDPOINT: str
    
    # AI Studio settings
    AI_STUDIO_BASE_URL: str
    AI_STUDIO_API_KEY: str
    AI_STUDIO_USER_GROUP: str
    AI_STUDIO_WORKFLOW_ID: str
    
    # Teams settings
    TEAMS_BASE_URL: str
    
    # Environment settings
    ENVIRONMENT: str = "local"

    # Azure Key Vault settings for non-local environments
    KEY_VAULT_URL: Optional[str] = None
    COSMOS_MONGO_CONN_SECRET_NAME: Optional[str] = None

    # Enable Logging in CosmoDB
    ENABLE_LOGGING: bool
    
    class Config:
        env_file = "app/config/config.env"
        case_sensitive = True

# Initialize settings
settings = Settings()
