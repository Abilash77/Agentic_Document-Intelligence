from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field


class ConversationTurn(BaseModel):
    turn_id: str = ""
    user_query: str = ""
    resolved_query: str = ""
    answer_summary: str = ""
    sources_used: list[str] = Field(default_factory=list)


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    conversation_history: list[ConversationTurn] = Field(default_factory=list)


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    session_id: str = Field(default="default", min_length=1, max_length=80)
    conversation_history: list[ConversationTurn] = Field(default_factory=list)


class CitationSchema(BaseModel):
    index: int
    source_type: str
    display_label: str
    title: str
    source_file: Optional[str] = None
    page_number: Optional[int] = None
    section: Optional[str] = None
    chunk_text: str = ""
    entity_names: list[str] = Field(default_factory=list)
    relationship_type: Optional[str] = None
    table_name: Optional[str] = None
    sql_query: Optional[str] = None
    evidence_id: Optional[str] = None


class AgentResponse(BaseModel):
    status: str
    answer: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    evaluation: dict[str, Any] = Field(default_factory=dict)
    sources_used: list[str] = Field(default_factory=list)
    original_query: str
    resolved_query: str
    guardrails: dict[str, Any] = Field(default_factory=dict)
    events: list[dict[str, Any]] = Field(default_factory=list)
    runtime_history: list[dict[str, Any]] = Field(default_factory=list)


class JobAcceptedResponse(BaseModel):
    success: bool = True
    job_id: str
    status: str = "running"


class SessionStatusResponse(BaseModel):
    session_id: str
    has_any_data: bool
    uploaded_files: list[str] = Field(default_factory=list)
    uploaded_documents: list[dict[str, Any]] = Field(default_factory=list)
    questions_remaining: int
    graph_node_count: int = 0
    demo_corpus: Optional[dict[str, Any]] = None
