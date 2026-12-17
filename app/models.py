
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from enum import Enum


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskCreate(BaseModel):
    task_type: str
    duration: float = Field(gt=0)       #Duration shoud be positive
    priority: str = "medium"
    scheduled_at: Optional[datetime] = None

#API response ka structure define karta hai.
class TaskResponse(BaseModel):
    task_id: str
    task_type: str
    status: TaskStatus
    priority: str
    duration: float
    scheduled_at: Optional[datetime] = None
    execution_time: Optional[float] = None
    result: Optional[str] = None
    error: Optional[str] = None
    retries: int = 0
