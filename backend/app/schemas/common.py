from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    ok: bool = True
    service: str = "Agentic Document Intelligence"
    version: str = "0.2.0"


class ErrorResponse(BaseModel):
    detail: str
    code: str = "bad_request"


class ProviderStatus(BaseModel):
    provider: str
    status: str
    models: list[str] = Field(default_factory=list)
    index_name: Optional[str] = None
    detail: Optional[str] = None


class CredentialsValidationResponse(BaseModel):
    valid: bool
    llm: dict[str, Any]
    vector_store: dict[str, Any]
    openai: dict[str, Any]
    pinecone: dict[str, Any]
    graph_db: dict[str, Any]
    sql_db: dict[str, Any]
    errors: list[str] = Field(default_factory=list)


class ProviderSettingsUpdate(BaseModel):
    llm_provider: Optional[str] = None
    embedding_provider: Optional[str] = None
    vector_store: Optional[str] = None
    ollama_base_url: Optional[str] = None
    ollama_chat_model: Optional[str] = None
    ollama_embed_model: Optional[str] = None
    openai_pipeline_model: Optional[str] = None
    openai_answer_model: Optional[str] = None


class ProviderSettingsResponse(BaseModel):
    llm_provider: str
    embedding_provider: str
    vector_store: str
    ollama_base_url: str
    ollama_chat_model: str
    ollama_embed_model: str
    openai_pipeline_model: str
    openai_answer_model: str
    has_openai_key: bool
    has_groq_key: bool
    has_pinecone_key: bool
    preflight: dict[str, Any] = Field(default_factory=dict)
