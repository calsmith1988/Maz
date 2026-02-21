from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Protocol, runtime_checkable

from contracts.schemas.orchestration import HeartbeatResult, ScheduledJob, TaskEvent
from platform_foundation.observability.tracing import build_trace_event
from platform_foundation.state_store.repository import StateRepository


@runtime_checkable
class TaskHandlerCallable(Protocol):
    """Structural protocol for dispatching agent work. Satisfied by app-layer handlers."""

    async def __call__(self, task: TaskEvent) -> dict[str, Any]: ...


class OrchestrationRuntime:
    """
    Native orchestration runtime (D-601, D-603, D-604).

    Responsibilities:
    - Event dispatch (message, scheduled_task, heartbeat, background_task)
    - Trace event recording via StateRepository
    - Background task management
    - Handler registration per agent (app layer wires concrete handlers)

    Does NOT own business logic — it dispatches to registered handlers
    and records the lifecycle.
    """

    def __init__(
        self,
        *,
        state_store: StateRepository,
        router: Any | None = None,
    ) -> None:
        self._state_store = state_store
        self._router = router
        self._handlers: dict[str, TaskHandlerCallable] = {}
        self._default_handler: TaskHandlerCallable | None = None

    # -- Handler registration (app layer calls these at startup) --

    def register_handler(self, agent: str, handler: TaskHandlerCallable) -> None:
        self._handlers[agent] = handler

    def set_default_handler(self, handler: TaskHandlerCallable) -> None:
        self._default_handler = handler

    # -- Event dispatch --

    async def handle_event(self, event: dict[str, Any]) -> dict[str, Any]:
        event_type = event.get("type", "")
        correlation_id = event.get("correlation_id") or uuid.uuid4().hex[:12]

        if event_type == "message":
            return await self._handle_message(event, correlation_id)
        if event_type == "scheduled_task":
            return await self._handle_scheduled_task(event, correlation_id)
        if event_type == "heartbeat":
            return await self._handle_heartbeat(event, correlation_id)
        if event_type == "background_task":
            return await self._handle_background_task(event, correlation_id)

        return {"success": False, "error": f"unsupported_event_type:{event_type}"}

    # -- Message handling --

    async def _handle_message(
        self, event: dict[str, Any], correlation_id: str
    ) -> dict[str, Any]:
        text = event.get("text", "")
        context = {
            "client": event.get("client", ""),
            "marketplace": event.get("marketplace", ""),
            "channel": event.get("channel", ""),
            "thread_ts": event.get("thread_ts", ""),
            "user_id": event.get("user_id", ""),
        }

        # Restore thread context if available
        if context["channel"] and context["thread_ts"]:
            stored = await self._state_store.get_thread_context(
                context["channel"], context["thread_ts"]
            )
            if stored:
                for k, v in stored.items():
                    if k not in context or not context[k]:
                        context[k] = v

        # Route
        route = None
        if self._router:
            route = await self._router.route(text, context)

        agent = route["agent"] if route else "unknown"

        task_event = TaskEvent(
            event_id=uuid.uuid4().hex[:12],
            event_type="message",
            status="running",
            correlation_id=correlation_id,
            agent=agent,
            details={"text": text, "context": context},
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        await self._state_store.save_task_event(_task_event_to_dict(task_event))
        await self._state_store.save_trace_event(
            build_trace_event(correlation_id, "message_routed", {"agent": agent, "text": text[:100]})
        )

        # Dispatch to handler
        result = await self._dispatch(agent, task_event)

        task_event.status = "completed" if result.get("success", False) else "failed"
        task_event.completed_at = datetime.now(timezone.utc).isoformat()
        task_event.error = result.get("error", "")
        task_event.details["result"] = result
        await self._state_store.save_task_event(_task_event_to_dict(task_event))

        # Persist thread context
        if context["channel"] and context["thread_ts"]:
            thread_data = {**context, "last_agent": agent, "last_correlation_id": correlation_id}
            await self._state_store.set_thread_context(
                context["channel"], context["thread_ts"], thread_data
            )

        await self._state_store.save_trace_event(
            build_trace_event(correlation_id, "message_completed", {
                "agent": agent, "success": result.get("success", False),
            })
        )

        return {"success": True, "agent": agent, "correlation_id": correlation_id, "result": result}

    # -- Scheduled task handling --

    async def _handle_scheduled_task(
        self, event: dict[str, Any], correlation_id: str
    ) -> dict[str, Any]:
        agent = event.get("agent", event.get("agent_id", ""))
        task_type = event.get("task_type", "scheduled_task")

        task_event = TaskEvent(
            event_id=uuid.uuid4().hex[:12],
            event_type="scheduled_task",
            status="running",
            correlation_id=correlation_id,
            agent=agent,
            details={
                "task_type": task_type,
                "description": event.get("description", ""),
                "client": event.get("client", ""),
                "marketplace": event.get("marketplace", ""),
            },
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        await self._state_store.save_task_event(_task_event_to_dict(task_event))
        await self._state_store.save_trace_event(
            build_trace_event(correlation_id, "scheduled_task_started", {"agent": agent})
        )

        result = await self._dispatch(agent, task_event)

        task_event.status = "completed" if result.get("success", False) else "failed"
        task_event.completed_at = datetime.now(timezone.utc).isoformat()
        task_event.error = result.get("error", "")
        await self._state_store.save_task_event(_task_event_to_dict(task_event))
        await self._state_store.save_trace_event(
            build_trace_event(correlation_id, "scheduled_task_completed", {
                "agent": agent, "success": result.get("success", False),
            })
        )

        return {"success": True, "agent": agent, "correlation_id": correlation_id, "result": result}

    # -- Heartbeat --

    async def _handle_heartbeat(
        self, event: dict[str, Any], correlation_id: str
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        checks: dict[str, Any] = {
            "state_store": "ok",
            "handlers_registered": len(self._handlers),
            "router_available": self._router is not None,
        }
        status = "healthy"
        if not self._handlers:
            status = "degraded"
            checks["warning"] = "no_handlers_registered"

        heartbeat = HeartbeatResult(
            timestamp=now.isoformat(),
            status=status,
            checks=checks,
            correlation_id=correlation_id,
        )

        await self._state_store.save_trace_event(
            build_trace_event(correlation_id, "heartbeat", {
                "status": status, "checks": checks,
            })
        )

        return {
            "success": True,
            "heartbeat": {
                "timestamp": heartbeat.timestamp,
                "status": heartbeat.status,
                "checks": heartbeat.checks,
                "correlation_id": heartbeat.correlation_id,
            },
        }

    # -- Background task --

    async def _handle_background_task(
        self, event: dict[str, Any], correlation_id: str
    ) -> dict[str, Any]:
        agent = event.get("agent", "")
        task_event = TaskEvent(
            event_id=uuid.uuid4().hex[:12],
            event_type="background_task",
            status="running",
            correlation_id=correlation_id,
            agent=agent,
            details=event.get("details", {}),
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        await self._state_store.save_task_event(_task_event_to_dict(task_event))

        result = await self._dispatch(agent, task_event)

        task_event.status = "completed" if result.get("success", False) else "failed"
        task_event.completed_at = datetime.now(timezone.utc).isoformat()
        await self._state_store.save_task_event(_task_event_to_dict(task_event))
        await self._state_store.save_trace_event(
            build_trace_event(correlation_id, "background_task_completed", {
                "agent": agent, "success": result.get("success", False),
            })
        )

        return {"success": True, "agent": agent, "correlation_id": correlation_id, "result": result}

    # -- Internal dispatch --

    async def _dispatch(self, agent: str, task_event: TaskEvent) -> dict[str, Any]:
        handler = self._handlers.get(agent) or self._default_handler
        if handler is None:
            return {"success": False, "error": f"no_handler_for_agent:{agent}"}
        try:
            return await handler(task_event)
        except Exception as exc:
            return {"success": False, "error": str(exc)}


def _task_event_to_dict(te: TaskEvent) -> dict[str, Any]:
    return {
        "event_id": te.event_id,
        "event_type": te.event_type,
        "status": te.status,
        "correlation_id": te.correlation_id,
        "agent": te.agent,
        "details": te.details,
        "created_at": te.created_at,
        "completed_at": te.completed_at,
        "error": te.error,
    }
