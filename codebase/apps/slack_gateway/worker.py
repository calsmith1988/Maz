"""
Native Slack gateway worker.

Connects to Slack via socket mode (slack_bolt), normalizes events into
generic orchestration events, and dispatches to registered handlers.
Also provides post_message / update_message / post_approval for outbound comms.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Awaitable, Callable, Optional

logger = logging.getLogger(__name__)


class SlackWorker:

    def __init__(
        self,
        *,
        bot_token: str = "",
        app_token: str = "",
        channel: str = "",
    ) -> None:
        self._bot_token = bot_token
        self._app_token = app_token
        self._channel = channel
        self._app: Any | None = None
        self._socket_handler: Any | None = None
        self._initialized = False

        self._message_handler: Callable[..., Awaitable[Any]] | None = None
        self._approval_handler: Callable[..., Awaitable[Any]] | None = None
        self._revert_handler: Callable[..., Awaitable[Any]] | None = None
        self._budget_apply_handler: Callable[..., Awaitable[Any]] | None = None

    # -- Handler registration --

    def set_message_handler(self, handler: Callable[..., Awaitable[Any]]) -> None:
        self._message_handler = handler

    def set_approval_handler(self, handler: Callable[..., Awaitable[Any]]) -> None:
        self._approval_handler = handler

    def set_revert_handler(self, handler: Callable[..., Awaitable[Any]]) -> None:
        self._revert_handler = handler

    def set_budget_apply_handler(self, handler: Callable[..., Awaitable[Any]]) -> None:
        self._budget_apply_handler = handler

    # -- Slack SDK initialization --

    def _ensure_app(self) -> None:
        if self._app is not None:
            return

        if not self._bot_token or not self._app_token:
            logger.warning("Slack tokens not configured — bot will not connect.")
            return

        from slack_bolt.async_app import AsyncApp
        from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler

        self._app = AsyncApp(token=self._bot_token)
        self._socket_handler = AsyncSocketModeHandler(self._app, self._app_token)

        @self._app.event("app_mention")
        async def handle_mention(event, say):
            await self._on_message(event, say)

        @self._app.event("message")
        async def handle_message(event, say):
            if event.get("channel_type") == "im":
                await self._on_message(event, say)

        @self._app.action("approval_approve")
        async def handle_approve(ack, body, say):
            await ack()
            await self._on_approval(body, approved=True, say=say)

        @self._app.action("approval_reject")
        async def handle_reject(ack, body, say):
            await ack()
            await self._on_approval(body, approved=False, say=say)

        @self._app.action("approval_revert")
        async def handle_revert(ack, body, say):
            await ack()
            await self._on_revert(body, say=say)

        @self._app.action("budget_apply_suggestions")
        async def handle_budget_apply(ack, body, say):
            await ack()
            await self._on_budget_apply(body, say=say)

        self._initialized = True
        logger.info("Slack bot initialized (channel=%s)", self._channel)

    # -- Start / Stop --

    async def start(self) -> None:
        self._ensure_app()
        if self._socket_handler:
            logger.info("Starting Slack bot in socket mode...")
            await self._socket_handler.start_async()

    @property
    def connected(self) -> bool:
        return self._initialized and self._app is not None

    # -- Inbound event handlers --

    async def _on_message(self, event: dict, say: Callable) -> None:
        text = event.get("text", "")
        user_id = event.get("user", "")
        thread_ts = event.get("thread_ts") or event.get("ts")
        channel = event.get("channel", self._channel)

        text = re.sub(r"<@[A-Z0-9]+>", "", text).strip()
        if not text:
            return

        logger.info("Slack message from %s: %s", user_id, text[:100])

        if self._message_handler:
            try:
                response = await self._message_handler(
                    text=text,
                    user_id=user_id,
                    thread_ts=thread_ts,
                    channel=channel,
                )
                if response:
                    await say(text=response, thread_ts=thread_ts)
            except Exception as exc:
                logger.error("Message handler failed: %s", exc, exc_info=True)
                await say(
                    text="Sorry, I encountered an error processing your request.",
                    thread_ts=thread_ts,
                )

    async def _on_approval(self, body: dict, *, approved: bool, say: Callable) -> None:
        user_id = body.get("user", {}).get("id", "")
        actions = body.get("actions", [])
        if not actions:
            return
        approval_id = actions[0].get("value", "")
        channel = body.get("channel", {}).get("id", self._channel)

        logger.info("Approval %s: %s by %s", "approved" if approved else "rejected", approval_id, user_id)

        if self._approval_handler:
            try:
                await self._approval_handler(
                    approval_id=approval_id,
                    approved=approved,
                    user_id=user_id,
                    channel=channel,
                    message_ts=body.get("message", {}).get("ts"),
                )
            except Exception as exc:
                logger.error("Approval handler failed: %s", exc, exc_info=True)
                await say(text=f"Error processing approval: {exc}", channel=channel)

    async def _on_revert(self, body: dict, *, say: Callable) -> None:
        user_id = body.get("user", {}).get("id", "")
        actions = body.get("actions", [])
        if not actions:
            return
        approval_id = actions[0].get("value", "")
        channel = body.get("channel", {}).get("id", self._channel)
        message_ts = body.get("message", {}).get("ts")

        logger.info("Revert requested: %s by %s", approval_id, user_id)

        if self._revert_handler:
            try:
                await self._revert_handler(
                    approval_id=approval_id,
                    user_id=user_id,
                    channel=channel,
                    message_ts=message_ts,
                )
            except Exception as exc:
                logger.error("Revert handler failed: %s", exc, exc_info=True)
                await say(text=f"Error processing revert: {exc}", channel=channel)

    async def _on_budget_apply(self, body: dict, *, say: Callable) -> None:
        user_id = body.get("user", {}).get("id", "")
        actions = body.get("actions", [])
        if not actions:
            return
        batch_id = actions[0].get("value", "")
        channel = body.get("channel", {}).get("id", self._channel)
        message = body.get("message", {}) or {}
        message_ts = message.get("ts")
        thread_ts = message.get("thread_ts") or message_ts

        if self._budget_apply_handler:
            try:
                await self._budget_apply_handler(
                    batch_id=batch_id,
                    user_id=user_id,
                    channel=channel,
                    thread_ts=thread_ts,
                    message_ts=message_ts,
                )
            except Exception as exc:
                logger.error("Budget apply handler failed: %s", exc, exc_info=True)
                await say(text=f"Error preparing suggested changes: {exc}", channel=channel)

    # -- Programmatic dispatch (tests, API, non-Slack callers) --

    async def handle_message(self, raw_event: dict[str, Any]) -> dict[str, Any]:
        """Normalize and dispatch a message event without Slack SDK context."""
        normalized = self.normalize_message_event(raw_event)
        if self._message_handler:
            return await self._message_handler(normalized)
        return {"success": False, "error": "no_message_handler"}

    async def handle_approval_action(self, raw_event: dict[str, Any]) -> dict[str, Any]:
        """Normalize and dispatch an approval action without Slack SDK context."""
        normalized = self.normalize_action_event(raw_event)
        if self._approval_handler:
            return await self._approval_handler(normalized)
        return {"success": False, "error": "no_approval_handler"}

    async def handle_revert_action(self, raw_event: dict[str, Any]) -> dict[str, Any]:
        if self._revert_handler:
            return await self._revert_handler(raw_event)
        return {"success": False, "error": "no_revert_handler"}

    # -- Event normalization (for orchestration dispatch) --

    def normalize_message_event(self, raw_event: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "message",
            "text": raw_event.get("text", ""),
            "user_id": raw_event.get("user", ""),
            "channel": raw_event.get("channel", ""),
            "thread_ts": raw_event.get("thread_ts") or raw_event.get("ts", ""),
            "client": raw_event.get("client", ""),
            "marketplace": raw_event.get("marketplace", ""),
        }

    def normalize_action_event(self, raw_event: dict[str, Any]) -> dict[str, Any]:
        action_id = raw_event.get("action_id", "")
        return {
            "type": "approval_action" if "approve" in action_id or "reject" in action_id else "action",
            "action_id": action_id,
            "value": raw_event.get("value", ""),
            "user_id": raw_event.get("user", ""),
            "channel": raw_event.get("channel", ""),
            "thread_ts": raw_event.get("thread_ts", ""),
        }

    # -- Outbound messaging --

    async def post_message(
        self,
        text: str,
        channel: Optional[str] = None,
        thread_ts: Optional[str] = None,
        blocks: Optional[list] = None,
    ) -> Optional[str]:
        """Post a message to Slack. Returns the message timestamp."""
        self._ensure_app()
        if not self._app:
            logger.warning("Slack not configured, cannot post message")
            return None
        try:
            result = await self._app.client.chat_postMessage(
                channel=channel or self._channel,
                text=text,
                thread_ts=thread_ts,
                blocks=blocks,
            )
            if not result.get("ok", True):
                logger.error("Slack post_message non-ok: %s", dict(result))
                return None
            return result.get("ts")
        except Exception as exc:
            logger.error("Failed to post Slack message: %s", exc, exc_info=True)
            return None

    async def update_message(
        self,
        channel: str,
        ts: str,
        text: str,
        blocks: Optional[list] = None,
    ) -> bool:
        """Update an existing Slack message."""
        if not channel or not ts:
            return False
        self._ensure_app()
        if not self._app:
            return False
        try:
            await self._app.client.chat_update(
                channel=channel, ts=ts, text=text, blocks=blocks,
            )
            return True
        except Exception as exc:
            logger.error("Failed to update Slack message: %s", exc, exc_info=True)
            return False

    async def post_approval(
        self,
        approval_data: dict[str, Any],
        channel: Optional[str] = None,
        thread_ts: Optional[str] = None,
    ) -> Optional[str]:
        """Post an approval request with interactive buttons."""
        blocks = approval_data.get("blocks", [])
        return await self.post_message(
            text="Approval required",
            channel=channel,
            thread_ts=thread_ts,
            blocks=blocks,
        )

    async def upload_file(
        self,
        file_path: str,
        title: str = "",
        channel: Optional[str] = None,
        thread_ts: Optional[str] = None,
    ) -> bool:
        """Upload a file to Slack."""
        self._ensure_app()
        if not self._app:
            return False
        try:
            await self._app.client.files_upload_v2(
                channel=channel or self._channel,
                file=file_path,
                title=title or file_path.split("/")[-1],
                thread_ts=thread_ts,
            )
            return True
        except Exception as exc:
            logger.error("Failed to upload file: %s", exc, exc_info=True)
            return False
