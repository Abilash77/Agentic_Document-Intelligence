from __future__ import annotations

import asyncio
import json
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from backend.app.schemas.jobs import JobStatusResponse

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobStatusResponse)
def get_job_status(
    request: Request,
    job_id: str,
    after: int = Query(0, ge=0),
) -> dict:
    result = request.app.state.service.get_job_status(job_id, after=after)
    if result.get("status") == "not_found":
        raise HTTPException(status_code=404, detail=result)
    return result


@router.get("/{job_id}/stream")
async def stream_job_events(request: Request, job_id: str) -> StreamingResponse:
    """Server-Sent Events endpoint streaming job telemetry, completion, and errors."""

    async def _event_generator():
        after = 0
        tick = 0
        while True:
            status = request.app.state.service.get_job_status(job_id, after=after)
            if status.get("status") == "not_found":
                yield f"event: error\ndata: {json.dumps({'error': 'Job not found'})}\n\n"
                break

            for event in status.get("events", []):
                yield f"event: telemetry\ndata: {json.dumps(event)}\n\n"

            after = int(status.get("next_after", after))

            if status.get("status") == "completed":
                yield f"event: complete\ndata: {json.dumps(status.get('result') or {})}\n\n"
                break
            if status.get("status") == "failed":
                yield f"event: error\ndata: {json.dumps({'error': status.get('error') or 'Job failed'})}\n\n"
                break

            tick += 1
            if tick % 10 == 0:
                yield ": ping\n\n"

            await asyncio.sleep(0.15)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
