from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

from backend.app.schemas.agent import JobAcceptedResponse
from backend.app.security import sanitize_session_id

router = APIRouter(prefix="/api/v1", tags=["demo"])


@router.post("/demo-hydrate/jobs", response_model=JobAcceptedResponse)
def demo_hydrate(request: Request, session_id: str = Query(...)) -> dict:
    safe_session = sanitize_session_id(session_id)
    job_id = request.app.state.service.create_demo_hydrate_job(safe_session)
    return {"success": True, "job_id": job_id, "status": "running"}


@router.get("/graph")
def get_graph(request: Request, session_id: str = Query(...)) -> dict:
    safe_session = sanitize_session_id(session_id)
    return request.app.state.service.get_graph_payload(safe_session)


@router.get("/demo-assets/{asset_id:path}")
def download_demo_asset(request: Request, asset_id: str) -> FileResponse:
    try:
        asset = request.app.state.service.get_demo_asset(asset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown demo asset: {asset_id}") from exc
    return FileResponse(
        path=asset["path"],
        media_type=asset["media_type"],
        filename=asset["filename"],
    )
