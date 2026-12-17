from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile

from backend.app.schemas.documents import (
    DocumentDeleteResponse,
    DocumentRecordResponse,
    DocumentReindexResponse,
    DocumentUploadResponse,
)
from backend.app.security import sanitize_session_id

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    session_id: str = Query(...),
    async_process: bool = Query(False),
) -> dict:
    safe_session = sanitize_session_id(session_id)
    content = await file.read()
    try:
        return request.app.state.service.upload_document(
            filename=file.filename or "uploaded_document",
            content=content,
            session_id=safe_session,
            async_process=async_process,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Document ingestion failed.") from exc


@router.get("", response_model=list[DocumentRecordResponse])
def list_documents(
    request: Request,
    session_id: Optional[str] = Query(None),
) -> list[dict]:
    safe_session = sanitize_session_id(session_id) if session_id is not None else None
    return request.app.state.service.list_documents(session_id=safe_session)


@router.get("/{document_id}", response_model=DocumentRecordResponse)
def get_document(
    request: Request,
    document_id: str,
    session_id: Optional[str] = Query(None),
) -> dict:
    safe_session = sanitize_session_id(session_id) if session_id is not None else None
    try:
        return request.app.state.service.get_document(document_id, session_id=safe_session)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{document_id}", response_model=DocumentDeleteResponse)
def delete_document(
    request: Request,
    document_id: str,
    session_id: Optional[str] = Query(None),
) -> dict:
    safe_session = sanitize_session_id(session_id) if session_id is not None else None
    try:
        return request.app.state.service.delete_document(document_id, session_id=safe_session)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{document_id}/reindex", response_model=DocumentReindexResponse)
def reindex_document(
    request: Request,
    document_id: str,
    session_id: Optional[str] = Query(None),
) -> dict:
    safe_session = sanitize_session_id(session_id) if session_id is not None else None
    try:
        return request.app.state.service.reindex_document(document_id, session_id=safe_session)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
