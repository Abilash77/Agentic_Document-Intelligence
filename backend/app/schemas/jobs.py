from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field


class JobEventSchema(BaseModel):
    timestamp: str
    component: str
    data: str
    progress: Optional[int] = None


class JobStatusResponse(BaseModel):
    success: bool
    job_id: str
    kind: Optional[str] = None
    status: str
    progress: int = 0
    attempts: int = 0
    events: list[JobEventSchema] = Field(default_factory=list)
    next_after: int = 0
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    hint: Optional[str] = None
