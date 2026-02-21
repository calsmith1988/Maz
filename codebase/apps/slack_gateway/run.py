"""
Standalone Slack gateway worker process.

Connects to Slack via socket mode and dispatches events
to the orchestration runtime.

Usage:
    python -m apps.slack_gateway.run

Requires:
    SLACK_BOT_TOKEN and SLACK_APP_TOKEN environment variables
    (set directly or via .env / config.yaml).
"""

import asyncio
import logging
import os
from pathlib import Path


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.is_file():
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)

    # Load config (clients, settings)
    from platform_foundation.config.settings import get_settings
    settings = get_settings()

    bot_token = os.environ.get("SLACK_BOT_TOKEN", "")
    app_token = os.environ.get("SLACK_APP_TOKEN", "")
    channel = os.environ.get("SLACK_CHANNEL", "#agent-maz")

    if not bot_token or not app_token:
        print("ERROR: SLACK_BOT_TOKEN and SLACK_APP_TOKEN must be set.")
        print("       Add them to codebase/.env or set as environment variables.")
        return

    from platform_foundation.state_store.repository import InMemoryStateRepository
    from services.orchestration.runtime import OrchestrationRuntime
    from services.orchestration.router import AssistantRouter
    from apps.slack_gateway.worker import SlackWorker

    state_store = InMemoryStateRepository()
    router = AssistantRouter()
    runtime = OrchestrationRuntime(state_store=state_store, router=router)

    slack_worker = SlackWorker(
        bot_token=bot_token,
        app_token=app_token,
        channel=channel,
    )
    slack_worker.set_message_handler(_make_message_handler(runtime, slack_worker))
    slack_worker.set_approval_handler(_make_approval_handler(runtime, slack_worker))

    print(f"Slack gateway starting (channel={channel}, clients={len(settings.clients)})")

    asyncio.run(slack_worker.start())


def _make_message_handler(runtime, slack_worker):
    """Bridge Slack message events to orchestration runtime."""
    async def handler(*, text, user_id, thread_ts, channel):
        result = await runtime.handle_event({
            "type": "message",
            "text": text,
            "user_id": user_id,
            "thread_ts": thread_ts,
            "channel": channel,
        })
        response_text = result.get("response", result.get("text", ""))
        if response_text:
            return response_text
        return None
    return handler


def _make_approval_handler(runtime, slack_worker):
    """Bridge Slack approval button clicks to the approval service."""
    async def handler(*, approval_id, approved, user_id, channel, message_ts=None):
        from services.policy_and_execution.approval_service import ApprovalService
        svc = ApprovalService()
        try:
            record = svc.resolve(
                approval_id=approval_id,
                approved=approved,
                resolved_by=user_id,
            )
            status = "approved" if approved else "rejected"
            await slack_worker.post_message(
                text=f"Action {status} by <@{user_id}>.",
                channel=channel,
                thread_ts=message_ts,
            )
        except (KeyError, ValueError) as exc:
            await slack_worker.post_message(
                text=f"Could not process approval: {exc}",
                channel=channel,
                thread_ts=message_ts,
            )
    return handler


if __name__ == "__main__":
    main()
