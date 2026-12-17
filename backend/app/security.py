from __future__ import annotations

import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import Header, HTTPException, Request

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def sanitize_session_id(session_id: Optional[str]) -> str:
    """Validates session_id against safe identifier rules to prevent path/log injection."""
    if not session_id or not session_id.strip():
        raise HTTPException(status_code=400, detail="session_id must not be empty.")
    cleaned = session_id.strip()
    if ".." in cleaned or not _SESSION_ID_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="Invalid session_id format.")
    return cleaned


def verify_api_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> None:
    """
    Authentication-ready dependency. When ADI_API_KEY is configured in the environment,
    requires matching X-API-Key or Bearer token via constant-time comparison.
    When ADI_API_KEY is unset (local dev default), allows unauthenticated local requests.
    """
    expected = os.getenv("ADI_API_KEY", "").strip()
    if not expected:
        return

    candidate = (x_api_key or "").strip()
    if not candidate and authorization and authorization.lower().startswith("bearer "):
        candidate = authorization[7:].strip()

    if not candidate or not secrets.compare_digest(candidate, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


class RateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by client host."""

    def __init__(self, max_requests_per_minute: Optional[int] = None) -> None:
        self.default_limit = max_requests_per_minute
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def _current_limit(self) -> int:
        if self.default_limit is not None:
            return self.default_limit
        raw = os.getenv("ADI_RATE_LIMIT_PER_MINUTE", "120").strip()
        try:
            return max(1, int(raw))
        except ValueError:
            return 120

    def check(self, request: Request) -> None:
        limit = self._current_limit()
        client_key = request.client.host if request.client and request.client.host else "local"
        now = time.monotonic()
        cutoff = now - 60.0

        with self._lock:
            bucket = self._buckets[client_key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded. Please retry shortly.",
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
