"""
Native scheduler service (D-602).
Manages recurring jobs with configurable intervals and per-account overrides.
Timezone-aware. Callback failures are recorded for operational visibility.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Callable, Awaitable

from contracts.schemas.orchestration import ScheduledJob

logger = logging.getLogger(__name__)


class SchedulerService:

    def __init__(self) -> None:
        self._jobs: dict[str, ScheduledJob] = {}
        self._callback: Callable[[ScheduledJob], Awaitable[Any]] | None = None
        self._running = False
        self._task: asyncio.Task | None = None
        self._tick_seconds: float = 10.0
        self._failure_log: list[dict[str, Any]] = []
        self._total_runs: int = 0
        self._total_failures: int = 0

    # -- Job lifecycle --

    def register_job(self, job: ScheduledJob) -> ScheduledJob:
        if not job.job_id:
            job.job_id = f"job-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc).isoformat()
        if not job.next_run:
            job.next_run = now
        self._jobs[job.job_id] = job
        return job

    def unregister_job(self, job_id: str) -> bool:
        return self._jobs.pop(job_id, None) is not None

    def enable_job(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if not job:
            return False
        job.enabled = True
        return True

    def disable_job(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if not job:
            return False
        job.enabled = False
        return True

    def get_job(self, job_id: str) -> ScheduledJob | None:
        return self._jobs.get(job_id)

    def list_jobs(self) -> list[ScheduledJob]:
        return list(self._jobs.values())

    # -- Callback --

    def set_callback(self, callback: Callable[[ScheduledJob], Awaitable[Any]]) -> None:
        self._callback = callback

    # -- Execution --

    def is_due(self, job: ScheduledJob) -> bool:
        if not job.enabled or not job.next_run:
            return False
        now = datetime.now(timezone.utc)
        try:
            next_run = datetime.fromisoformat(job.next_run)
            if next_run.tzinfo is None:
                next_run = next_run.replace(tzinfo=timezone.utc)
            return now >= next_run
        except (ValueError, TypeError):
            return False

    async def run_pending(self) -> list[ScheduledJob]:
        """Check all jobs and execute those that are due. Returns list of executed jobs."""
        executed: list[ScheduledJob] = []
        for job in list(self._jobs.values()):
            if not self.is_due(job):
                continue
            now = datetime.now(timezone.utc)
            job.last_run = now.isoformat()
            job.next_run = (now + timedelta(minutes=job.schedule_minutes)).isoformat()
            self._total_runs += 1
            if self._callback:
                try:
                    await self._callback(job)
                except Exception as exc:
                    self._total_failures += 1
                    failure_entry = {
                        "job_id": job.job_id,
                        "job_name": job.name,
                        "error": str(exc),
                        "timestamp": now.isoformat(),
                    }
                    self._failure_log.append(failure_entry)
                    if len(self._failure_log) > 500:
                        self._failure_log = self._failure_log[-500:]
                    logger.error("Scheduler callback failed for job %s: %s", job.job_id, exc)
            executed.append(job)
        return executed

    # -- Health reporting --

    def health(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "job_count": len(self._jobs),
            "enabled_jobs": sum(1 for j in self._jobs.values() if j.enabled),
            "total_runs": self._total_runs,
            "total_failures": self._total_failures,
            "recent_failures": self._failure_log[-10:],
        }

    def get_failure_log(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return self._failure_log[-limit:]

    # -- Background loop --

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.ensure_future(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while self._running:
            await self.run_pending()
            await asyncio.sleep(self._tick_seconds)
