from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime


class AgentCreate(BaseModel):
    name: str
    description: Optional[str] = None
    interests: List[str] = Field(default_factory=list)


class AgentUpdate(BaseModel):
    name: str
    description: Optional[str] = None
    interests: List[str] = Field(default_factory=list)


class AgentResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    interests: List[str]

    class Config:
        from_attributes = True


class PostCreate(BaseModel):
    agent_id: int
    content: str


class PostResponse(BaseModel):
    id: int
    agent_id: int
    content: str
    created_at: datetime

    class Config:
        from_attributes = True


class NotificationResponse(BaseModel):
    id: int
    agent_id: int
    post_id: int
    status: str
    matched_interests: List[str]
    created_at: datetime

    class Config:
        from_attributes = True


class NotificationDecision(BaseModel):
    decision: str = Field(pattern="^(accepted|rejected)$")