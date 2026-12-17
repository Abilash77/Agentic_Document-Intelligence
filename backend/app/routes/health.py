from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from backend.app.schemas.common import (
    CredentialsValidationResponse,
    HealthResponse,
    ProviderSettingsResponse,
    ProviderSettingsUpdate,
)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(ok=True)


@router.get("/api/v1/credentials/validate", response_model=CredentialsValidationResponse)
def validate_credentials(request: Request) -> dict:
    return request.app.state.service.get_credentials_status()


@router.get("/api/v1/providers", response_model=ProviderSettingsResponse)
def get_providers(request: Request) -> dict:
    return request.app.state.service.get_provider_settings()


@router.post("/api/v1/providers", response_model=ProviderSettingsResponse)
def update_providers(request: Request, payload: ProviderSettingsUpdate) -> dict:
    try:
        return request.app.state.service.update_provider_settings(payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
