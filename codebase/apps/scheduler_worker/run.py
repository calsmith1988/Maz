"""
Standalone scheduler worker process.
Runs independently from the API gateway.
Dispatches due jobs to the orchestration runtime.

Usage:
    python -m apps.scheduler_worker.run
"""

import asyncio
import os
import sys

from platform_foundation.state_store.repository import InMemoryStateRepository
from services.orchestration.runtime import OrchestrationRuntime
from services.orchestration.router import AssistantRouter
from services.orchestration.scheduler_service import SchedulerService
from apps.scheduler_worker.worker import SchedulerWorker
from contracts.schemas.orchestration import ScheduledJob


async def main() -> None:
    tick_seconds = float(os.environ.get("SCHEDULER_TICK_SECONDS", "10"))

    state_store = InMemoryStateRepository()
    router = AssistantRouter()
    runtime = OrchestrationRuntime(state_store=state_store, router=router)
    scheduler = SchedulerService()
    scheduler._tick_seconds = tick_seconds

    worker = SchedulerWorker(
        scheduler=scheduler,
        event_dispatcher=runtime.handle_event,
    )

    print(f"Scheduler worker starting (tick={tick_seconds}s)")
    try:
        await worker.start()
        while True:
            await asyncio.sleep(60)
    except (KeyboardInterrupt, asyncio.CancelledError):
        await worker.stop()
        print("Scheduler worker stopped")


if __name__ == "__main__":
    asyncio.run(main())
