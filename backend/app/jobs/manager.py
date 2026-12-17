from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class JobEvent:
    timestamp: str
    component: str
    data: str
    progress: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "component": self.component,
            "data": self.data,
            "progress": self.progress,
        }


@dataclass
class JobRecord:
    job_id: str
    kind: str
    session_id: str
    status: str = "queued"
    progress: int = 0
    attempts: int = 0
    max_retries: int = 1
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    events: list[JobEvent] = field(default_factory=list)


class JobManager:
    """
    Thread-safe asynchronous job manager supporting progress tracking,
    bounded retry execution, incremental event polling, and SSE consumption.
    """

    def __init__(self, max_workers: int = 4) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}

    def create_job(self, kind: str, session_id: str, max_retries: int = 1) -> JobRecord:
        job_id = f"{kind}-{uuid.uuid4().hex[:16]}"
        record = JobRecord(
            job_id=job_id,
            kind=kind,
            session_id=session_id,
            status="queued",
            progress=0,
            max_retries=max(0, max_retries),
        )
        with self._lock:
            self._jobs[job_id] = record
        return record

    def add_event(
        self,
        job_id: str,
        component: str,
        data: str,
        progress: Optional[int] = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            if progress is not None:
                job.progress = max(0, min(100, int(progress)))
            job.events.append(
                JobEvent(
                    timestamp=_utc_iso(),
                    component=component,
                    data=data,
                    progress=job.progress,
                )
            )

    def submit(
        self,
        kind: str,
        session_id: str,
        runner: Callable[[str], dict[str, Any]],
        max_retries: int = 1,
    ) -> JobRecord:
        record = self.create_job(kind=kind, session_id=session_id, max_retries=max_retries)
        self._executor.submit(self._execute_with_retries, record.job_id, runner)
        return record

    def _execute_with_retries(self, job_id: str, runner: Callable[[str], dict[str, Any]]) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            max_attempts = 1 + job.max_retries
            job.status = "running"

        self.add_event(job_id, "JobManager", "Processing started.", progress=5)

        last_exc: Optional[Exception] = None
        for attempt in range(1, max_attempts + 1):
            with self._lock:
                job = self._jobs[job_id]
                job.attempts = attempt
                if attempt > 1:
                    job.status = "retrying"

            if attempt > 1:
                self.add_event(job_id, "JobManager", f"Retrying job (attempt {attempt}/{max_attempts}).", progress=10)

            try:
                result = runner(job_id)
                with self._lock:
                    job = self._jobs[job_id]
                    job.status = "completed"
                    job.progress = 100
                    job.result = result
                    job.error = None
                self.add_event(job_id, "JobManager", "Processing completed.", progress=100)
                return
            except ValueError as exc:
                # Validation/input errors are non-retryable
                last_exc = exc
                break
            except Exception as exc:
                last_exc = exc
                logger.warning("Job '%s' attempt %d/%d failed: %s", job_id, attempt, max_attempts, exc)

        error_msg = str(last_exc) if last_exc else "Job failed."
        with self._lock:
            job = self._jobs[job_id]
            job.status = "failed"
            job.error = error_msg
            job.result = {"status": "failed", "error": error_msg}
        self.add_event(job_id, "Error", f"Processing failed: {error_msg}")

    def mark_completed(self, job_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job:
                job.status = "completed"
                job.progress = 100
                job.result = result
                job.error = None

    def get_status(self, job_id: str, after: int = 0) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return {
                    "success": False,
                    "job_id": job_id,
                    "status": "not_found",
                    "progress": 0,
                    "attempts": 0,
                    "events": [],
                    "next_after": 0,
                    "error": "Unknown job_id.",
                    "hint": "Submit a new job and poll or stream using the returned job_id.",
                }
            sliced = [ev.to_dict() for ev in job.events[after:]]
            return {
                "success": True,
                "job_id": job.job_id,
                "kind": job.kind,
                "status": job.status,
                "progress": job.progress,
                "attempts": job.attempts,
                "events": sliced,
                "next_after": len(job.events),
                "result": job.result,
                "error": job.error,
            }

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
