"""Pydantic v2 request and response schemas for the FastAPI backend."""

from backend.app.schemas.agent import (
    AgentResponse,
    ChatRequest,
    CitationSchema,
    ConversationTurn,
    JobAcceptedResponse,
    QueryRequest,
    SessionStatusResponse,
)
from backend.app.schemas.common import CredentialsValidationResponse, ErrorResponse, HealthResponse
from backend.app.schemas.documents import (
    DocumentDeleteResponse,
    DocumentRecordResponse,
    DocumentReindexResponse,
    DocumentUploadResponse,
)
from backend.app.schemas.jobs import JobEventSchema, JobStatusResponse

__all__ = [
    "AgentResponse",
    "ChatRequest",
    "CitationSchema",
    "ConversationTurn",
    "CredentialsValidationResponse",
    "DocumentDeleteResponse",
    "DocumentRecordResponse",
    "DocumentReindexResponse",
    "DocumentUploadResponse",
    "ErrorResponse",
    "HealthResponse",
    "JobAcceptedResponse",
    "JobEventSchema",
    "JobStatusResponse",
    "QueryRequest",
    "SessionStatusResponse",
]
