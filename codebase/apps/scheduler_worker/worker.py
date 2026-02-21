from __future__ import annotations

import uuid
from typing import Any, Awaitable, Callable

from contracts.schemas.orchestration import ScheduledJob
from services.orchestration.scheduler_service import SchedulerService


class SchedulerWorker:
    """
    Dedicated scheduler process bootstrap.
    Bridges the SchedulerService with the OrchestrationRuntime:
    when a job fires, it dispatches a scheduled_task event to the runtime.
    """

    def __init__(
        self,
        *,
        scheduler: SchedulerService,
        event_dispatcher: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
    ) -> None:
        self._scheduler = scheduler
        self._event_dispatcher = event_dispatcher
        scheduler.set_callback(self._on_job_fired)

    async def _on_job_fired(self, job: ScheduledJob) -> None:
        if self._event_dispatcher:
            await self._event_dispatcher({
                "type": "scheduled_task",
                "agent": job.agent,
                "task_type": job.task_type,
                "description": job.description,
                "client": job.client,
                "marketplace": job.marketplace,
                "correlation_id": uuid.uuid4().hex[:12],
            })

    async def start(self) -> None:
        await self._scheduler.start()

    async def stop(self) -> None:
        await self._scheduler.stop()
