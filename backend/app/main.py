from __future__ import annotations

import logging
import os
from typing import Optional

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.routes import agent, demo, documents, health, jobs
from backend.app.security import RateLimiter, verify_api_key
from backend.app.service import AgenticDocumentService

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def create_app(
    service: Optional[AgenticDocumentService] = None,
    rate_limiter: Optional[RateLimiter] = None,
) -> FastAPI:
    """Builds and configures the independent Agentic Document Intelligence FastAPI app."""
    limiter = rate_limiter or RateLimiter()

    app = FastAPI(
        title="Agentic Document Intelligence API",
        version="0.2.0",
        description="Clean-room multi-source RAG and LangGraph document intelligence backend.",
        dependencies=[Depends(verify_api_key), Depends(limiter.check)],
    )

    allowed_origins_raw = os.getenv("ADI_CORS_ORIGINS", "*").strip()
    allow_origins = [o.strip() for o in allowed_origins_raw.split(",") if o.strip()] or ["*"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.service = service or AgenticDocumentService()
    app.state.rate_limiter = limiter

    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(agent.router)
    app.include_router(jobs.router)
    app.include_router(demo.router)

    return app


app = create_app()
