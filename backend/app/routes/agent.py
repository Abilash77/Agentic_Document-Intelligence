from __future__ import annotations

import json
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from backend.app.schemas.agent import (
    AgentResponse,
    ChatRequest,
    JobAcceptedResponse,
    QueryRequest,
    SessionStatusResponse,
)
from backend.app.security import sanitize_session_id

router = APIRouter(prefix="/api/v1", tags=["agent"])


@router.get("/session-status", response_model=SessionStatusResponse)
def session_status(request: Request, session_id: str = Query(...)) -> dict:
    safe_session = sanitize_session_id(session_id)
    return request.app.state.service.get_session_status(safe_session)


@router.post("/chat/jobs", response_model=JobAcceptedResponse)
def create_chat_job(
    request: Request,
    payload: ChatRequest,
    session_id: str = Query(...),
) -> dict:
    safe_session = sanitize_session_id(session_id)
    if not payload.query.strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")
    history = [turn.model_dump() for turn in payload.conversation_history]
    job_id = request.app.state.service.create_chat_job(safe_session, payload.query.strip(), history)
    return {"success": True, "job_id": job_id, "status": "running"}


@router.post("/chat", response_model=AgentResponse)
def chat_sync(
    request: Request,
    payload: ChatRequest,
    session_id: str = Query("default"),
) -> dict:
    safe_session = sanitize_session_id(session_id)
    if not payload.query.strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")
    history = [turn.model_dump() for turn in payload.conversation_history]
    try:
        return request.app.state.service.run_sync_query(safe_session, payload.query.strip(), history)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/query", response_model=AgentResponse)
def query_sync(request: Request, payload: QueryRequest) -> dict:
    safe_session = sanitize_session_id(payload.session_id)
    if not payload.query.strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")
    history = [turn.model_dump() for turn in payload.conversation_history]
    try:
        return request.app.state.service.run_sync_query(safe_session, payload.query.strip(), history)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat/stream")
def chat_stream(
    request: Request,
    payload: ChatRequest,
    session_id: str = Query("default"),
) -> StreamingResponse:
    """Direct SSE streaming endpoint executing the agent pipeline and emitting telemetry + final answer."""
    safe_session = sanitize_session_id(session_id)
    if not payload.query.strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")
    history = [turn.model_dump() for turn in payload.conversation_history]

    def _stream():
        events_buffer: list[str] = []

        def _on_event(component: str, data: str) -> None:
            events_buffer.append(f"event: telemetry\ndata: {json.dumps({'component': component, 'data': data})}\n\n")

        try:
            yield f"event: telemetry\ndata: {json.dumps({'component': 'Pipeline', 'data': 'Processing started.'})}\n\n"
            result = request.app.state.service.run_sync_query(
                safe_session,
                payload.query.strip(),
                history,
                emit_event=_on_event,
            )
            for chunk in events_buffer:
                yield chunk
            yield f"event: complete\ndata: {json.dumps(result)}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'error': str(exc)})}\n\n"

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
