"""
Unified process bootstrap (development convenience).
Starts API gateway, scheduler worker, and Slack worker in a single process.

For production, run each process independently:
  python -m apps.api_gateway.run
  python -m apps.scheduler_worker.run
  python -m apps.slack_gateway.run
"""

import asyncio
import os

from platform_foundation.config.settings import get_settings
from platform_foundation.state_store.repository import InMemoryStateRepository
from services.orchestration.runtime import OrchestrationRuntime
from services.orchestration.router import AssistantRouter
from services.orchestration.scheduler_service import SchedulerService
from apps.scheduler_worker.worker import SchedulerWorker
from apps.slack_gateway.worker import SlackWorker


async def startup_runtime() -> dict:
    """
    Start all services in a single process for development.
    Uses native settings and services only — no backend.* imports.
    """
    settings = get_settings()

    state_store = InMemoryStateRepository()
    router = AssistantRouter()
    runtime = OrchestrationRuntime(state_store=state_store, router=router)
    scheduler = SchedulerService()

    from apps.api_gateway.app import create_api_app
    api_app = create_api_app()

    slack_worker = SlackWorker()
    slack_worker.set_message_handler(runtime.handle_event)

    scheduler_worker = SchedulerWorker(
        scheduler=scheduler,
        event_dispatcher=runtime.handle_event,
    )
    await scheduler_worker.start()

    return {
        "api_app": api_app,
        "slack_worker": slack_worker,
        "state_store": state_store,
        "scheduler_service": scheduler,
    }


def main() -> None:
    asyncio.run(startup_runtime())


if __name__ == "__main__":
    main()
