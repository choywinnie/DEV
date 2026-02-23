from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from uuid import UUID, uuid4

# class ApiTransaction(BaseModel):
#     """Represents a single API transaction"""
#     transactionId: str
#     endpoint: str
#     method: str
#     responseStatus: int
#     durationMs: int
#     timestamp: datetime

class ServiceNowPayload(BaseModel):
    """ServiceNow payload structure for MongoDB storage"""
    request_payload: Dict[str, Any]
    response_payload: Optional[Dict[str, Any]] = None
    createdAt: datetime
    sn_status: str = Field(..., pattern=r"^success|rejected$")

class AIStudioPayload(BaseModel):
    """AI Studio payload structure for MongoDB storage"""
    request_payload: Dict[str, Any]
    response_payload: Optional[Dict[str, Any]] = None
    createdAt: str
    aiStudio_status: str = Field(..., pattern=r"^success|fail|requested$")

class TeamsPayload(BaseModel):
    """Teams payload structure for MongoDB storage"""
    request_payload: Dict[str, Any]
    response_payload: Optional[Dict[str, Any]] = None
    conversation_id: Optional[str] = None
    createdAt: Optional[str] = None
    teams_status: str = Field(..., pattern=r"^success|fail|requested$")

class AlertRequest(BaseModel):
    """Main alert request model"""
    incident_number: str
    sys_id: str
    ai_studio_sessionId: Optional[str] = None
    source: str = "ServiceNow"
    serviceNow: List[ServiceNowPayload] = []
    aiStudio: List[AIStudioPayload] = []
    teams: List[TeamsPayload] = []
    state: str
    status: str = Field(..., pattern=r"^SN_RECEIVED|SN_REJECTED|SN_SUCCESS|AI_STUDIO_REQUESTED|AI_STUDIO_SUCCEEDED|AI_STUDIO_FAILED|TEAMS_REQUESTED|TEAMS_SUCCEEDED|TEAMS_FAILED$")
    createdAt: datetime
    updatedAt: datetime

class APIErrorResponse(BaseModel):
    status: str
    message: str
    detail: Optional[str] = Field(None)
 
class SuccessResponse(BaseModel):
    status: str = "200"
    incident_number: Optional[str] = Field("")
    message: Optional[str] = Field("")
