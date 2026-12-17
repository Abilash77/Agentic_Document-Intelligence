from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class DocumentRecordResponse(BaseModel):
    document_id: str
    filename: str
    file_size: int
    page_count: int
    chunk_count: int
    session_id: Optional[str] = None
    created_at: str
    updated_at: Optional[str] = None
    status: str
    content_hash: Optional[str] = None
    entity_count: int = 0
    error: Optional[str] = None


class DocumentUploadResponse(BaseModel):
    success: bool
    duplicate: bool = False
    document_id: str
    filename: str
    page_count: int = 0
    chunk_count: int = 0
    upserted_vectors: int = 0
    entities_extracted: int = 0
    status: str = "indexed"
    job_id: Optional[str] = None
    created_at: str


class DocumentDeleteResponse(BaseModel):
    success: bool
    deleted_document_id: str


class DocumentReindexResponse(BaseModel):
    success: bool
    reindexed_document_id: str
    chunk_count: int
    upserted_vectors: int = 0
    status: str = "indexed"
