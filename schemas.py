from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional
from datetime import datetime


class AgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: Optional[str] = None
    interests: List[str] = Field(default_factory=list)


class AgentUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: Optional[str] = None
    interests: List[str] = Field(default_factory=list)


class AgentResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    interests: List[str]

    model_config = ConfigDict(from_attributes=True)


class PostCreate(BaseModel):
    agent_id: int
    content: str = Field(min_length=1)


class PostResponse(BaseModel):
    id: int
    agent_id: int
    content: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationResponse(BaseModel):
    id: int
    agent_id: int
    post_id: int
    status: str
    matched_interests: List[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationDecision(BaseModel):
    decision: str = Field(pattern="^(accepted|rejected)$")
