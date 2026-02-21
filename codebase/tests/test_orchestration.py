"""
Tests for the orchestration layer:
  - AssistantRouter (intent routing)
  - OrchestrationRuntime (event dispatch, trace recording, thread context)
  - SchedulerService (job lifecycle, run_pending, due detection)
  - InMemoryStateRepository (state persistence)
  - SlackWorker (event normalization)
  - SchedulerWorker (job -> event bridge)
  - Orchestration API endpoints (HTTP integration)
"""

import asyncio
from dataclasses import asdict
from datetime import datetime, timezone, timedelta

import pytest

from contracts.schemas.orchestration import (
    HeartbeatResult,
    RouteDecision,
    ScheduledJob,
    TaskEvent,
)
from platform_foundation.state_store.repository import InMemoryStateRepository
from services.orchestration.agent_contracts import AgentResult, AgentTask
from services.orchestration.router import AssistantRouter
from services.orchestration.runtime import OrchestrationRuntime
from services.orchestration.scheduler_service import SchedulerService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _echo_handler(task_event: TaskEvent) -> dict:
    return {"success": True, "agent": task_event.agent, "echo": True}


async def _failing_handler(task_event: TaskEvent) -> dict:
    raise RuntimeError("handler_exploded")


# ---------------------------------------------------------------------------
# AssistantRouter
# ---------------------------------------------------------------------------


class TestAssistantRouter:
    def test_routes_budget(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Check the budget pacing", {"client": "A", "marketplace": "US"}))
        assert result["agent"] == "budget_monitor"
        assert result["client"] == "A"

    def test_routes_bid(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Optimize bidding strategy", {}))
        assert result["agent"] == "bid_optimizer"

    def test_routes_keyword(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Find new keywords", {}))
        assert result["agent"] == "keyword_researcher"

    def test_routes_search_term(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Analyze search term report", {}))
        assert result["agent"] == "keyword_researcher"

    def test_routes_asin(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Research this ASIN", {}))
        assert result["agent"] == "asin_researcher"

    def test_routes_audit(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Run an account audit", {}))
        assert result["agent"] == "account_auditor"

    def test_routes_health(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Check account health", {}))
        assert result["agent"] == "account_auditor"

    def test_routes_report(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("Generate a report", {}))
        assert result["agent"] == "report_generator"

    def test_routes_default(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("What is the overall performance?", {}))
        assert result["agent"] == "campaign_analyst"

    def test_routes_empty_text(self):
        router = AssistantRouter()
        result = asyncio.run(router.route("", {}))
        assert result["agent"] == "campaign_analyst"

    def test_routes_none_text(self):
        router = AssistantRouter()
        result = asyncio.run(router.route(None, {}))
        assert result["agent"] == "campaign_analyst"


# ---------------------------------------------------------------------------
# InMemoryStateRepository
# ---------------------------------------------------------------------------


class TestInMemoryStateRepository:
    def test_save_and_get_task_events(self):
        store = InMemoryStateRepository()
        asyncio.run(store.save_task_event({"event_id": "1", "correlation_id": "c1"}))
        asyncio.run(store.save_task_event({"event_id": "2", "correlation_id": "c2"}))
        all_events = asyncio.run(store.get_task_events())
        assert len(all_events) == 2

    def test_filter_by_correlation_id(self):
        store = InMemoryStateRepository()
        asyncio.run(store.save_task_event({"event_id": "1", "correlation_id": "c1"}))
        asyncio.run(store.save_task_event({"event_id": "2", "correlation_id": "c2"}))
        filtered = asyncio.run(store.get_task_events(correlation_id="c1"))
        assert len(filtered) == 1
        assert filtered[0]["event_id"] == "1"

    def test_limit(self):
        store = InMemoryStateRepository()
        for i in range(10):
            asyncio.run(store.save_task_event({"event_id": str(i), "correlation_id": "c"}))
        limited = asyncio.run(store.get_task_events(limit=3))
        assert len(limited) == 3

    def test_save_and_get_trace_events(self):
        store = InMemoryStateRepository()
        asyncio.run(store.save_trace_event({"event": "test", "correlation_id": "t1"}))
        traces = asyncio.run(store.get_trace_events())
        assert len(traces) == 1

    def test_trace_filter_by_correlation(self):
        store = InMemoryStateRepository()
        asyncio.run(store.save_trace_event({"event": "a", "correlation_id": "t1"}))
        asyncio.run(store.save_trace_event({"event": "b", "correlation_id": "t2"}))
        filtered = asyncio.run(store.get_trace_events(correlation_id="t2"))
        assert len(filtered) == 1

    def test_thread_context(self):
        store = InMemoryStateRepository()
        asyncio.run(store.set_thread_context("C01", "ts1", {"client": "TestCo"}))
        ctx = asyncio.run(store.get_thread_context("C01", "ts1"))
        assert ctx["client"] == "TestCo"

    def test_thread_context_missing(self):
        store = InMemoryStateRepository()
        ctx = asyncio.run(store.get_thread_context("C01", "ts_missing"))
        assert ctx == {}

    def test_max_events_cap(self):
        store = InMemoryStateRepository(max_events=5)
        for i in range(10):
            asyncio.run(store.save_task_event({"event_id": str(i)}))
        all_events = asyncio.run(store.get_task_events(limit=100))
        assert len(all_events) == 5


# ---------------------------------------------------------------------------
# OrchestrationRuntime
# ---------------------------------------------------------------------------


class TestOrchestrationRuntime:
    def _make_runtime(self):
        store = InMemoryStateRepository()
        router = AssistantRouter()
        rt = OrchestrationRuntime(state_store=store, router=router)
        return rt, store

    def test_message_dispatch_with_handler(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _echo_handler)
        result = asyncio.run(rt.handle_event({
            "type": "message",
            "text": "check budget",
            "client": "TestCo",
            "marketplace": "US",
        }))
        assert result["success"] is True
        assert result["agent"] == "budget_monitor"
        assert result["result"]["echo"] is True

    def test_message_dispatch_no_handler(self):
        rt, store = self._make_runtime()
        result = asyncio.run(rt.handle_event({
            "type": "message",
            "text": "check budget",
        }))
        assert result["success"] is True
        assert "no_handler" in result["result"]["error"]

    def test_message_dispatch_with_default_handler(self):
        rt, store = self._make_runtime()
        rt.set_default_handler(_echo_handler)
        result = asyncio.run(rt.handle_event({
            "type": "message",
            "text": "something random",
        }))
        assert result["success"] is True
        assert result["result"]["echo"] is True

    def test_message_records_task_events(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _echo_handler)
        asyncio.run(rt.handle_event({"type": "message", "text": "budget"}))
        events = asyncio.run(store.get_task_events())
        assert len(events) >= 2  # running + completed

    def test_message_records_trace_events(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _echo_handler)
        asyncio.run(rt.handle_event({"type": "message", "text": "budget"}))
        traces = asyncio.run(store.get_trace_events())
        event_names = [t["event"] for t in traces]
        assert "message_routed" in event_names
        assert "message_completed" in event_names

    def test_message_persists_thread_context(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _echo_handler)
        asyncio.run(rt.handle_event({
            "type": "message", "text": "budget",
            "channel": "C01", "thread_ts": "ts1",
            "client": "TestCo", "marketplace": "US",
        }))
        ctx = asyncio.run(store.get_thread_context("C01", "ts1"))
        assert ctx["client"] == "TestCo"
        assert ctx["last_agent"] == "budget_monitor"

    def test_message_restores_thread_context(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _echo_handler)
        asyncio.run(store.set_thread_context("C01", "ts1", {
            "client": "Restored", "marketplace": "DE",
        }))
        result = asyncio.run(rt.handle_event({
            "type": "message", "text": "budget",
            "channel": "C01", "thread_ts": "ts1",
        }))
        assert result["success"] is True

    def test_handler_exception_returns_error(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _failing_handler)
        result = asyncio.run(rt.handle_event({"type": "message", "text": "budget"}))
        assert result["success"] is True
        assert result["result"]["success"] is False
        assert "handler_exploded" in result["result"]["error"]

    def test_heartbeat(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _echo_handler)
        result = asyncio.run(rt.handle_event({"type": "heartbeat"}))
        assert result["success"] is True
        assert result["heartbeat"]["status"] == "healthy"
        assert result["heartbeat"]["checks"]["handlers_registered"] == 1

    def test_heartbeat_degraded_no_handlers(self):
        rt, store = self._make_runtime()
        result = asyncio.run(rt.handle_event({"type": "heartbeat"}))
        assert result["heartbeat"]["status"] == "degraded"

    def test_heartbeat_records_trace(self):
        rt, store = self._make_runtime()
        asyncio.run(rt.handle_event({"type": "heartbeat"}))
        traces = asyncio.run(store.get_trace_events())
        assert any(t["event"] == "heartbeat" for t in traces)

    def test_scheduled_task_dispatch(self):
        rt, store = self._make_runtime()
        rt.register_handler("report_generator", _echo_handler)
        result = asyncio.run(rt.handle_event({
            "type": "scheduled_task",
            "agent": "report_generator",
            "task_type": "daily_report",
        }))
        assert result["success"] is True
        assert result["agent"] == "report_generator"

    def test_scheduled_task_records_traces(self):
        rt, store = self._make_runtime()
        rt.register_handler("report_generator", _echo_handler)
        asyncio.run(rt.handle_event({
            "type": "scheduled_task", "agent": "report_generator",
        }))
        traces = asyncio.run(store.get_trace_events())
        event_names = [t["event"] for t in traces]
        assert "scheduled_task_started" in event_names
        assert "scheduled_task_completed" in event_names

    def test_background_task_dispatch(self):
        rt, store = self._make_runtime()
        rt.register_handler("report_puller", _echo_handler)
        result = asyncio.run(rt.handle_event({
            "type": "background_task",
            "agent": "report_puller",
            "details": {"report_id": "r123"},
        }))
        assert result["success"] is True

    def test_unsupported_event_type(self):
        rt, store = self._make_runtime()
        result = asyncio.run(rt.handle_event({"type": "unknown_type"}))
        assert result["success"] is False
        assert "unsupported_event_type" in result["error"]

    def test_correlation_id_propagation(self):
        rt, store = self._make_runtime()
        rt.register_handler("budget_monitor", _echo_handler)
        result = asyncio.run(rt.handle_event({
            "type": "message", "text": "budget",
            "correlation_id": "my-custom-id",
        }))
        assert result["correlation_id"] == "my-custom-id"
        traces = asyncio.run(store.get_trace_events(correlation_id="my-custom-id"))
        assert len(traces) >= 1


# ---------------------------------------------------------------------------
# SchedulerService
# ---------------------------------------------------------------------------


class TestSchedulerService:
    def test_register_and_list(self):
        svc = SchedulerService()
        job = svc.register_job(ScheduledJob(
            job_id="", name="daily_report",
            schedule_minutes=1440, agent="report_generator",
        ))
        assert job.job_id.startswith("job-")
        assert len(svc.list_jobs()) == 1

    def test_register_with_explicit_id(self):
        svc = SchedulerService()
        job = svc.register_job(ScheduledJob(
            job_id="my-job", name="test", schedule_minutes=60,
        ))
        assert job.job_id == "my-job"

    def test_unregister(self):
        svc = SchedulerService()
        job = svc.register_job(ScheduledJob(
            job_id="j1", name="test", schedule_minutes=60,
        ))
        assert svc.unregister_job("j1") is True
        assert svc.unregister_job("j1") is False
        assert len(svc.list_jobs()) == 0

    def test_enable_disable(self):
        svc = SchedulerService()
        svc.register_job(ScheduledJob(
            job_id="j1", name="test", schedule_minutes=60,
        ))
        assert svc.disable_job("j1") is True
        assert svc.get_job("j1").enabled is False
        assert svc.enable_job("j1") is True
        assert svc.get_job("j1").enabled is True

    def test_enable_nonexistent(self):
        svc = SchedulerService()
        assert svc.enable_job("nope") is False

    def test_is_due_when_past(self):
        svc = SchedulerService()
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        job = ScheduledJob(job_id="j1", name="t", schedule_minutes=60, next_run=past)
        svc.register_job(job)
        assert svc.is_due(job) is True

    def test_is_due_when_future(self):
        svc = SchedulerService()
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        job = ScheduledJob(job_id="j2", name="t", schedule_minutes=60, next_run=future)
        svc.register_job(job)
        assert svc.is_due(job) is False

    def test_is_due_disabled(self):
        svc = SchedulerService()
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        job = ScheduledJob(
            job_id="j3", name="t", schedule_minutes=60,
            next_run=past, enabled=False,
        )
        svc.register_job(job)
        assert svc.is_due(job) is False

    def test_run_pending_executes_due_jobs(self):
        svc = SchedulerService()
        executed = []

        async def cb(job):
            executed.append(job.job_id)

        svc.set_callback(cb)
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        svc.register_job(ScheduledJob(
            job_id="j1", name="t", schedule_minutes=60, next_run=past,
        ))
        svc.register_job(ScheduledJob(
            job_id="j2", name="t2", schedule_minutes=60,
            next_run=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        ))
        result = asyncio.run(svc.run_pending())
        assert len(result) == 1
        assert result[0].job_id == "j1"
        assert "j1" in executed

    def test_run_pending_updates_next_run(self):
        svc = SchedulerService()
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        job = svc.register_job(ScheduledJob(
            job_id="j1", name="t", schedule_minutes=30, next_run=past,
        ))
        asyncio.run(svc.run_pending())
        next_run = datetime.fromisoformat(job.next_run)
        assert next_run > datetime.now(timezone.utc)

    def test_run_pending_updates_last_run(self):
        svc = SchedulerService()
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        job = svc.register_job(ScheduledJob(
            job_id="j1", name="t", schedule_minutes=30, next_run=past,
        ))
        asyncio.run(svc.run_pending())
        assert job.last_run != ""

    def test_run_pending_callback_exception_does_not_crash(self):
        svc = SchedulerService()

        async def bad_cb(job):
            raise RuntimeError("boom")

        svc.set_callback(bad_cb)
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        svc.register_job(ScheduledJob(
            job_id="j1", name="t", schedule_minutes=60, next_run=past,
        ))
        result = asyncio.run(svc.run_pending())
        assert len(result) == 1  # still recorded as executed


# ---------------------------------------------------------------------------
# Agent Contracts
# ---------------------------------------------------------------------------


class TestAgentContracts:
    def test_agent_task_fields(self):
        task = AgentTask(agent_id="budget_monitor", task_type="evaluation")
        assert task.agent_id == "budget_monitor"
        assert task.parameters == {}

    def test_agent_result_fields(self):
        result = AgentResult(agent_id="budget_monitor", task_type="evaluation", success=True)
        assert result.success is True
        assert result.error == ""


# ---------------------------------------------------------------------------
# Orchestration Contract Shapes
# ---------------------------------------------------------------------------


class TestOrchestrationContracts:
    def test_route_decision_serializes(self):
        rd = RouteDecision(agent="budget_monitor", client="A", marketplace="US")
        d = asdict(rd)
        assert d["agent"] == "budget_monitor"

    def test_task_event_serializes(self):
        te = TaskEvent(
            event_id="e1", event_type="message",
            status="completed", correlation_id="c1",
        )
        d = asdict(te)
        assert d["event_type"] == "message"

    def test_scheduled_job_serializes(self):
        sj = ScheduledJob(
            job_id="j1", name="daily", schedule_minutes=1440,
            agent="report_generator",
        )
        d = asdict(sj)
        assert d["schedule_minutes"] == 1440

    def test_heartbeat_result_serializes(self):
        hr = HeartbeatResult(
            timestamp="2026-01-01T00:00:00Z", status="healthy",
        )
        d = asdict(hr)
        assert d["status"] == "healthy"


# ---------------------------------------------------------------------------
# SlackWorker (event normalization)
# ---------------------------------------------------------------------------


class TestSlackWorker:
    def test_normalize_message_event(self):
        from apps.slack_gateway.worker import SlackWorker
        w = SlackWorker()
        normalized = w.normalize_message_event({
            "text": "Check budget",
            "user": "U123",
            "channel": "C01",
            "ts": "1234.5678",
        })
        assert normalized["type"] == "message"
        assert normalized["text"] == "Check budget"
        assert normalized["user_id"] == "U123"
        assert normalized["thread_ts"] == "1234.5678"

    def test_normalize_action_event_approval(self):
        from apps.slack_gateway.worker import SlackWorker
        w = SlackWorker()
        normalized = w.normalize_action_event({
            "action_id": "approve_budget",
            "value": "apr-123",
            "user": "U456",
            "channel": "C01",
        })
        assert normalized["type"] == "approval_action"

    def test_normalize_action_event_other(self):
        from apps.slack_gateway.worker import SlackWorker
        w = SlackWorker()
        normalized = w.normalize_action_event({
            "action_id": "some_button",
            "value": "val",
        })
        assert normalized["type"] == "action"

    def test_handle_message_with_handler(self):
        from apps.slack_gateway.worker import SlackWorker

        called = {}

        async def handler(event):
            called["event"] = event
            return {"success": True}

        w = SlackWorker()
        w.set_message_handler(handler)
        result = asyncio.run(w.handle_message({"text": "hi", "user": "U1"}))
        assert result["success"] is True
        assert "event" in called

    def test_handle_message_no_handler(self):
        from apps.slack_gateway.worker import SlackWorker
        w = SlackWorker()
        result = asyncio.run(w.handle_message({"text": "hi"}))
        assert result["success"] is False


# ---------------------------------------------------------------------------
# SchedulerWorker
# ---------------------------------------------------------------------------


class TestSchedulerWorker:
    def test_job_fires_dispatch(self):
        from apps.scheduler_worker.worker import SchedulerWorker
        dispatched = []

        async def dispatcher(event):
            dispatched.append(event)

        svc = SchedulerService()
        worker = SchedulerWorker(scheduler=svc, event_dispatcher=dispatcher)

        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        svc.register_job(ScheduledJob(
            job_id="j1", name="test", schedule_minutes=60,
            agent="report_generator", next_run=past,
            client="TestCo", marketplace="US",
        ))
        asyncio.run(svc.run_pending())
        assert len(dispatched) == 1
        assert dispatched[0]["type"] == "scheduled_task"
        assert dispatched[0]["agent"] == "report_generator"
        assert dispatched[0]["client"] == "TestCo"
