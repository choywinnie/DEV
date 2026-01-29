from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
from uuid import UUID, uuid4

class ApiTransaction(BaseModel):
    """Represents a single API transaction"""
    transactionId: str
    endpoint: str
    method: str
    responseStatus: int
    durationMs: int
    timestamp: datetime

class ServiceNowPayload(BaseModel):
    """ServiceNow payload structure"""
    sysId: str
    priority: str
    category: str
    assignmentGroup: str
    apiTransactions: Optional[List[ApiTransaction]] = []

class TeamsPayload(BaseModel):
    """Teams payload structure"""
    channelId: Optional[str] = None
    messageId: Optional[str] = None
    apiTransactions: Optional[List[ApiTransaction]] = []
    conversationHistory: Optional[List[dict]] = []

class AIStudioPayload(BaseModel):
    """AI Studio payload structure"""
    projectId: Optional[str] = None
    agentId: Optional[str] = None
    apiTransactions: Optional[List[ApiTransaction]] = []

class AlertRequest(BaseModel):
    """Main alert request model"""
    id: UUID = uuid4()
    incidentNumber: str
    correlationId: Optional[str] = None
    source: str = "ServiceNow"
    
    serviceNow: ServiceNowPayload
    teams: Optional[TeamsPayload] = TeamsPayload()
    aiStudio: Optional[AIStudioPayload] = AIStudioPayload()
    
    status: str = "NEW"
    createdAt: datetime = datetime.utcnow()
    updatedAt: datetime = datetime.utcnow()
