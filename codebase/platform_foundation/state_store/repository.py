from __future__ import annotations

from typing import Any


class StateRepository:
    """
    Persistence contract for task events, trace events, and thread context.
    Implementations: InMemoryStateRepository (native), or future SQL/Redis adapters.
    """

    async def save_task_event(self, event: dict[str, Any]) -> None:
        raise NotImplementedError

    async def get_task_events(
        self, *, correlation_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def save_trace_event(self, event: dict[str, Any]) -> None:
        raise NotImplementedError

    async def get_trace_events(
        self, *, correlation_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def get_thread_context(
        self, channel: str, thread_ts: str
    ) -> dict[str, Any]:
        raise NotImplementedError

    async def set_thread_context(
        self, channel: str, thread_ts: str, data: dict[str, Any]
    ) -> None:
        raise NotImplementedError


class InMemoryStateRepository(StateRepository):
    """
    Native in-memory state store.
    Suitable for single-process deployments and testing.
    Replace with SQL/Redis adapter for production persistence.
    """

    def __init__(self, max_events: int = 10_000) -> None:
        self._task_events: list[dict[str, Any]] = []
        self._trace_events: list[dict[str, Any]] = []
        self._thread_contexts: dict[str, dict[str, Any]] = {}
        self._max_events = max_events

    async def save_task_event(self, event: dict[str, Any]) -> None:
        self._task_events.append(event)
        if len(self._task_events) > self._max_events:
            self._task_events = self._task_events[-self._max_events:]

    async def get_task_events(
        self, *, correlation_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        events = self._task_events
        if correlation_id:
            events = [e for e in events if e.get("correlation_id") == correlation_id]
        return events[-limit:]

    async def save_trace_event(self, event: dict[str, Any]) -> None:
        self._trace_events.append(event)
        if len(self._trace_events) > self._max_events:
            self._trace_events = self._trace_events[-self._max_events:]

    async def get_trace_events(
        self, *, correlation_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        events = self._trace_events
        if correlation_id:
            events = [e for e in events if e.get("correlation_id") == correlation_id]
        return events[-limit:]

    async def get_thread_context(
        self, channel: str, thread_ts: str
    ) -> dict[str, Any]:
        return self._thread_contexts.get(f"{channel}:{thread_ts}", {})

    async def set_thread_context(
        self, channel: str, thread_ts: str, data: dict[str, Any]
    ) -> None:
        self._thread_contexts[f"{channel}:{thread_ts}"] = data
