"""
Operational safety test suite.

Covers:
- Approval lifecycle: create → resolve → revert, double-resolve rejection, audit trail
- Execution idempotency: duplicate key rejection, unique audit refs
- Execution retry: transient errors are retried, permanent errors fail fast
- Execution audit: before/after state recording, correlation tracking
- Revert payload construction: budget, bid, campaign state, non-reversible
- Scheduler fault tolerance: callback failures recorded, health reporting
- Readiness/liveness: /health, /ready endpoint checks
- API integration: approval history, revert via HTTP, execution audit via HTTP
"""

import asyncio
from dataclasses import asdict

import pytest

from contracts.schemas.approvals import ApprovalRecord
from contracts.schemas.execution import ExecutionResult
from services.policy_and_execution.approval_service import ApprovalService
from services.policy_and_execution.execution_engine import (
    ExecutionEngine,
    _is_transient,
)
from services.policy_and_execution.account_operator_service import AccountOperatorService
from services.orchestration.scheduler_service import SchedulerService
from contracts.schemas.orchestration import ScheduledJob


# ---------------------------------------------------------------------------
# Mock API client
# ---------------------------------------------------------------------------

class SuccessClient:
    async def request(self, *, method, endpoint, profile_id, marketplace,
                      body=None, params=None, headers_override=None):
        return {"campaignId": "c-1", "status": "updated"}


class TransientFailClient:
    """Fails N times with a transient error, then succeeds."""
    def __init__(self, fail_count: int = 2):
        self.calls = 0
        self._fail_count = fail_count

    async def request(self, *, method, endpoint, profile_id, marketplace,
                      body=None, params=None, headers_override=None):
        self.calls += 1
        if self.calls <= self._fail_count:
            raise ConnectionError("Connection timeout — transient")
        return {"ok": True}


class PermanentFailClient:
    async def request(self, *, method, endpoint, profile_id, marketplace,
                      body=None, params=None, headers_override=None):
        raise ValueError("Invalid campaign ID — permanent")


class CountingClient:
    def __init__(self):
        self.calls = 0

    async def request(self, *, method, endpoint, profile_id, marketplace,
                      body=None, params=None, headers_override=None):
        self.calls += 1
        return {"call": self.calls}


BUDGET_ACTION = {
    "action_type": "budget_increase",
    "execution": {
        "method": "PUT",
        "endpoint": "/v2/sp/campaigns",
        "profile_id": "prof-1",
        "marketplace": "US",
        "body": {
            "campaign": "SP - Brand",
            "budget": 60.0,
            "previous_budget": 50.0,
        },
    },
}


# ===================================================================
# APPROVAL LIFECYCLE
# ===================================================================

class TestApprovalRevert:
    def test_revert_approved_record(self):
        svc = ApprovalService()
        record = svc.create(action_type="budget_increase_candidate",
                            description="test", details={})
        svc.resolve(approval_id=record.approval_id, approved=True)
        reverted = svc.revert(approval_id=record.approval_id, reverted_by="ops",
                              reason="price spike")
        assert reverted.status == "reverted"
        assert reverted.resolved_by == "ops"

    def test_revert_pending_raises(self):
        svc = ApprovalService()
        record = svc.create(action_type="test", description="d", details={})
        with pytest.raises(ValueError, match="Only approved"):
            svc.revert(approval_id=record.approval_id)

    def test_revert_rejected_raises(self):
        svc = ApprovalService()
        record = svc.create(action_type="test", description="d", details={})
        svc.resolve(approval_id=record.approval_id, approved=False)
        with pytest.raises(ValueError, match="Only approved"):
            svc.revert(approval_id=record.approval_id)

    def test_revert_unknown_raises(self):
        svc = ApprovalService()
        with pytest.raises(KeyError, match="not found"):
            svc.revert(approval_id="apr-nonexistent")


class TestApprovalHistory:
    def test_list_all_includes_every_status(self):
        svc = ApprovalService()
        a1 = svc.create(action_type="a", description="1", details={})
        a2 = svc.create(action_type="b", description="2", details={})
        a3 = svc.create(action_type="c", description="3", details={})
        svc.resolve(approval_id=a1.approval_id, approved=True)
        svc.resolve(approval_id=a2.approval_id, approved=False)
        all_records = svc.list_all()
        assert len(all_records) == 3
        statuses = {r.status for r in all_records}
        assert statuses == {"approved", "rejected", "pending"}

    def test_list_by_status(self):
        svc = ApprovalService()
        svc.create(action_type="a", description="1", details={})
        a2 = svc.create(action_type="b", description="2", details={})
        svc.resolve(approval_id=a2.approval_id, approved=True)
        approved = svc.list_by_status("approved")
        assert len(approved) == 1
        assert approved[0].approval_id == a2.approval_id


class TestApprovalAuditTrail:
    def test_trail_records_create_and_resolve(self):
        svc = ApprovalService()
        record = svc.create(action_type="test", description="d", details={})
        svc.resolve(approval_id=record.approval_id, approved=True)
        trail = svc.get_audit_trail(approval_id=record.approval_id)
        assert len(trail) == 2
        assert trail[0]["action"] == "created"
        assert trail[1]["action"] == "approved"

    def test_trail_records_revert(self):
        svc = ApprovalService()
        record = svc.create(action_type="test", description="d", details={})
        svc.resolve(approval_id=record.approval_id, approved=True)
        svc.revert(approval_id=record.approval_id, reason="oops")
        trail = svc.get_audit_trail(approval_id=record.approval_id)
        assert len(trail) == 3
        assert trail[2]["action"] == "reverted"
        assert trail[2]["reason"] == "oops"

    def test_trail_filtered_by_approval_id(self):
        svc = ApprovalService()
        a1 = svc.create(action_type="a", description="1", details={})
        a2 = svc.create(action_type="b", description="2", details={})
        trail_a1 = svc.get_audit_trail(approval_id=a1.approval_id)
        assert all(e["approval_id"] == a1.approval_id for e in trail_a1)


# ===================================================================
# EXECUTION IDEMPOTENCY
# ===================================================================

class TestExecutionIdempotency:
    def test_duplicate_key_returns_replay(self):
        client = CountingClient()
        engine = ExecutionEngine(api_client=client)
        r1 = asyncio.run(engine.execute(BUDGET_ACTION, idempotency_key="idem-1"))
        r2 = asyncio.run(engine.execute(BUDGET_ACTION, idempotency_key="idem-1"))
        assert r1.success is True
        assert r2.success is True
        assert r2.details.get("idempotent_replay") is True
        assert client.calls == 1

    def test_different_keys_execute_twice(self):
        client = CountingClient()
        engine = ExecutionEngine(api_client=client)
        asyncio.run(engine.execute(BUDGET_ACTION, idempotency_key="k-1"))
        asyncio.run(engine.execute(BUDGET_ACTION, idempotency_key="k-2"))
        assert client.calls == 2

    def test_no_key_always_executes(self):
        client = CountingClient()
        engine = ExecutionEngine(api_client=client)
        asyncio.run(engine.execute(BUDGET_ACTION))
        asyncio.run(engine.execute(BUDGET_ACTION))
        assert client.calls == 2

    def test_idempotent_replay_preserves_audit_ref(self):
        engine = ExecutionEngine(api_client=SuccessClient())
        r1 = asyncio.run(engine.execute(BUDGET_ACTION, idempotency_key="idem-x"))
        r2 = asyncio.run(engine.execute(BUDGET_ACTION, idempotency_key="idem-x"))
        assert r2.audit_ref == "idem-x"


# ===================================================================
# EXECUTION RETRY
# ===================================================================

class TestExecutionRetry:
    def test_transient_error_retried_and_succeeds(self):
        client = TransientFailClient(fail_count=2)
        engine = ExecutionEngine(api_client=client)
        result = asyncio.run(engine.execute(BUDGET_ACTION))
        assert result.success is True
        assert client.calls == 3
        assert result.details["attempts"] == 3

    def test_permanent_error_fails_immediately(self):
        engine = ExecutionEngine(api_client=PermanentFailClient())
        result = asyncio.run(engine.execute(BUDGET_ACTION))
        assert result.success is False
        assert "Invalid campaign ID" in result.error

    def test_transient_detection(self):
        assert _is_transient("Connection timeout") is True
        assert _is_transient("HTTP 502 Bad Gateway") is True
        assert _is_transient("rate limit exceeded") is True
        assert _is_transient("Invalid campaign ID") is False
        assert _is_transient("Budget validation failed") is False

    def test_all_retries_exhausted(self):
        client = TransientFailClient(fail_count=10)
        engine = ExecutionEngine(api_client=client)
        result = asyncio.run(engine.execute(BUDGET_ACTION))
        assert result.success is False
        assert "transient" in result.error.lower() or "timeout" in result.error.lower()
        assert result.details["attempts"] == 3


# ===================================================================
# EXECUTION AUDIT
# ===================================================================

class TestExecutionAudit:
    def test_success_recorded_in_audit(self):
        engine = ExecutionEngine(api_client=SuccessClient())
        asyncio.run(engine.execute(BUDGET_ACTION, correlation_id="corr-1"))
        log = engine.get_audit_log()
        assert len(log) == 1
        assert log[0]["success"] is True
        assert log[0]["correlation_id"] == "corr-1"
        assert log[0]["action_type"] == "budget_increase"
        assert log[0]["timestamp"] != ""

    def test_failure_recorded_in_audit(self):
        engine = ExecutionEngine(api_client=PermanentFailClient())
        asyncio.run(engine.execute(BUDGET_ACTION, correlation_id="corr-2"))
        log = engine.get_audit_log()
        assert len(log) == 1
        assert log[0]["success"] is False
        assert "Invalid campaign ID" in log[0]["error"]

    def test_before_state_captured(self):
        engine = ExecutionEngine(api_client=SuccessClient())
        asyncio.run(engine.execute(BUDGET_ACTION))
        log = engine.get_audit_log()
        assert log[0]["before_state"] == 50.0
        assert log[0]["requested_state"]["budget"] == 60.0

    def test_no_client_recorded_in_audit(self):
        engine = ExecutionEngine()
        asyncio.run(engine.execute(BUDGET_ACTION))
        log = engine.get_audit_log()
        assert len(log) == 1
        assert log[0]["success"] is False
        assert "No API client" in log[0]["error"]

    def test_get_execution_by_id(self):
        engine = ExecutionEngine(api_client=SuccessClient())
        result = asyncio.run(engine.execute(BUDGET_ACTION, idempotency_key="lookup-1"))
        record = engine.get_execution("lookup-1")
        assert record is not None
        assert record["execution_id"] == "lookup-1"

    def test_get_execution_not_found(self):
        engine = ExecutionEngine(api_client=SuccessClient())
        assert engine.get_execution("nonexistent") is None


# ===================================================================
# REVERT PAYLOADS
# ===================================================================

class TestRevertPayloads:
    def setup_method(self):
        self.ops = AccountOperatorService()

    def test_budget_revert_payload(self):
        exec_record = {
            "execution_id": "exec-abc",
            "action_type": "budget_increase",
            "requested_state": {"campaign": "SP Brand", "budget": 60.0},
        }
        payload = self.ops.build_revert_payload(
            original_action_type="budget_increase",
            profile_id="prof-1",
            marketplace="US",
            before_state=50.0,
            execution_record=exec_record,
        )
        assert payload is not None
        assert payload["action_type"] == "budget_revert"
        assert payload["execution"]["body"]["budget"] == 50.0
        assert payload["execution"]["body"]["revert_of"] == "exec-abc"

    def test_bid_revert_payload(self):
        exec_record = {"execution_id": "exec-bid"}
        payload = self.ops.build_revert_payload(
            original_action_type="bid_change",
            profile_id="prof-2",
            marketplace="DE",
            before_state={"keyword_id": "kw-1", "bid": 1.50},
            execution_record=exec_record,
        )
        assert payload is not None
        assert payload["action_type"] == "bid_revert"
        assert payload["execution"]["body"]["bid"] == 1.50

    def test_campaign_state_revert_payload(self):
        exec_record = {"execution_id": "exec-state"}
        payload = self.ops.build_revert_payload(
            original_action_type="campaign_state_change",
            profile_id="prof-3",
            marketplace="JP",
            before_state={"campaign_id": "c-1", "state": "enabled"},
            execution_record=exec_record,
        )
        assert payload is not None
        assert payload["action_type"] == "campaign_state_revert"

    def test_non_reversible_returns_none(self):
        payload = self.ops.build_revert_payload(
            original_action_type="unknown_action",
            profile_id="p",
            marketplace="US",
            before_state=None,
            execution_record={},
        )
        assert payload is None

    def test_budget_revert_without_before_state(self):
        payload = self.ops.build_revert_payload(
            original_action_type="budget_increase",
            profile_id="p",
            marketplace="US",
            before_state=None,
            execution_record={},
        )
        assert payload is None

    def test_is_reversible(self):
        assert self.ops.is_reversible("budget_increase") is True
        assert self.ops.is_reversible("bid_change") is True
        assert self.ops.is_reversible("campaign_state_change") is True
        assert self.ops.is_reversible("keyword_promotion") is False


# ===================================================================
# SCHEDULER FAULT TOLERANCE
# ===================================================================

class TestSchedulerFaultTolerance:
    def test_callback_failure_recorded(self):
        scheduler = SchedulerService()
        fail_count = 0

        async def failing_callback(job):
            nonlocal fail_count
            fail_count += 1
            raise RuntimeError("External service down")

        scheduler.set_callback(failing_callback)
        job = ScheduledJob(
            job_id="fail-job", name="Failing Job",
            schedule_minutes=1, enabled=True,
        )
        scheduler.register_job(job)
        asyncio.run(scheduler.run_pending())
        health = scheduler.health()
        assert health["total_failures"] == 1
        assert len(health["recent_failures"]) == 1
        assert "External service down" in health["recent_failures"][0]["error"]

    def test_callback_failure_does_not_stop_scheduler(self):
        scheduler = SchedulerService()
        call_order = []

        async def mixed_callback(job):
            call_order.append(job.job_id)
            if job.job_id == "bad":
                raise RuntimeError("fail")

        scheduler.set_callback(mixed_callback)
        scheduler.register_job(ScheduledJob(
            job_id="bad", name="Bad", schedule_minutes=1, enabled=True,
        ))
        scheduler.register_job(ScheduledJob(
            job_id="good", name="Good", schedule_minutes=1, enabled=True,
        ))
        asyncio.run(scheduler.run_pending())
        assert "bad" in call_order
        assert "good" in call_order

    def test_health_reports_running_state(self):
        scheduler = SchedulerService()
        scheduler.register_job(ScheduledJob(
            job_id="j1", name="Job 1", schedule_minutes=5, enabled=True,
        ))
        scheduler.register_job(ScheduledJob(
            job_id="j2", name="Job 2", schedule_minutes=5, enabled=False,
        ))
        health = scheduler.health()
        assert health["job_count"] == 2
        assert health["enabled_jobs"] == 1
        assert health["total_runs"] == 0
        assert health["total_failures"] == 0

    def test_failure_log_bounded(self):
        scheduler = SchedulerService()

        async def always_fail(job):
            raise RuntimeError("boom")

        scheduler.set_callback(always_fail)
        job = ScheduledJob(job_id="spam", name="Spam", schedule_minutes=0, enabled=True)
        scheduler.register_job(job)
        for _ in range(10):
            job.next_run = "2000-01-01T00:00:00+00:00"
            asyncio.run(scheduler.run_pending())
        log = scheduler.get_failure_log(limit=50)
        assert len(log) == 10


# ===================================================================
# HTTP INTEGRATION TESTS
# ===================================================================

@pytest.fixture(scope="module")
def client():
    import sys, os
    codebase = os.path.join(os.path.dirname(__file__), "..")
    if codebase not in sys.path:
        sys.path.insert(0, codebase)
    from apps.api_gateway.app import create_api_app
    from fastapi.testclient import TestClient
    app = create_api_app()
    return TestClient(app)


class TestHealthEndpoints:
    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_readiness(self, client):
        resp = client.get("/ready")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] in ("ready", "degraded")
        assert "checks" in data
        assert "canonical_store" in data["checks"]
        assert "approval_service" in data["checks"]
        assert "scheduler" in data["checks"]


class TestApprovalHTTPSafety:
    def _create_workflow_approval(self, client):
        """
        Create an approval by running the budget-cycle with full canonical coverage.
        Seeds 7 days of data so the read model returns coverage > 50%.
        """
        rows = []
        for day_offset in range(7):
            rows.append({
                "campaignName": "SP - Brand - Exact", "campaignId": "c-1",
                "impressions": "1000", "clicks": "42", "cost": "50.0",
                "attributedSales7d": "300.0", "budget": "50.0",
                "date": f"2026-02-{14 + day_offset:02d}", "status": "ENABLED",
                "campaignType": "SP", "targetingType": "MANUAL",
            })
        client.post("/v1/canonical/ingest", json={
            "client": "TestClient", "marketplace": "US",
            "profile_id": "prof-1", "report_type": "campaign",
            "rows": rows,
            "expected_dates": [f"2026-02-{14 + d:02d}" for d in range(7)],
        })
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "TestClient", "marketplace": "US",
            "campaign": "SP - Brand - Exact", "current_budget": 50.0,
            "spend": 50.0, "sales": 300.0, "clicks": 42, "acos_target": 25.0,
        })
        data = resp.json()
        return data.get("approval", {}).get("approval_id")

    def test_approval_history_endpoint(self, client):
        self._create_workflow_approval(client)
        resp = client.get("/v1/approvals/history")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data["approvals"], list)
        assert data["count"] >= 0

    def test_approval_history_filter_by_status(self, client):
        resp = client.get("/v1/approvals/history?status=pending")
        assert resp.status_code == 200
        data = resp.json()
        assert all(a["status"] == "pending" for a in data["approvals"])

    def test_approval_audit_trail_endpoint(self, client):
        resp = client.get("/v1/approvals/audit-trail")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data["trail"], list)

    def test_double_resolve_returns_409(self, client):
        approval_id = self._create_workflow_approval(client)
        if not approval_id:
            pytest.skip("No approval created in workflow")
        client.post(f"/v1/approvals/{approval_id}/resolve",
                    json={"approved": True})
        resp = client.post(f"/v1/approvals/{approval_id}/resolve",
                           json={"approved": False})
        assert resp.status_code == 409

    def test_resolve_nonexistent_returns_404(self, client):
        resp = client.post("/v1/approvals/apr-fake/resolve",
                           json={"approved": True})
        assert resp.status_code == 404

    def test_revert_nonexistent_returns_404(self, client):
        resp = client.post("/v1/approvals/apr-fake/revert",
                           json={"reverted_by": "test"})
        assert resp.status_code == 404

    def test_revert_pending_returns_409(self, client):
        approval_id = self._create_workflow_approval(client)
        if not approval_id:
            pytest.skip("No approval created")
        resp = client.post(f"/v1/approvals/{approval_id}/revert",
                           json={"reverted_by": "test"})
        assert resp.status_code == 409


class TestExecutionAuditHTTP:
    def test_execution_audit_endpoint(self, client):
        resp = client.get("/v1/execution/audit")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data["audit_log"], list)

    def test_execution_detail_not_found(self, client):
        resp = client.get("/v1/execution/nonexistent")
        assert resp.status_code == 404


class TestIdempotencyHTTP:
    def test_approval_resolve_idempotent(self, client):
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "TestClient", "marketplace": "US",
            "campaign": "SP - Idem Test", "current_budget": 50.0,
            "spend": 50.0, "sales": 300.0, "clicks": 42, "acos_target": 25.0,
        })
        data = resp.json()
        approval_id = data.get("approval", {}).get("approval_id")
        if not approval_id:
            pytest.skip("No approval created")
        r1 = client.post(f"/v1/approvals/{approval_id}/resolve",
                         json={"approved": True})
        assert r1.status_code == 200
        r2 = client.post(f"/v1/approvals/{approval_id}/resolve",
                         json={"approved": True})
        assert r2.status_code == 409


class TestDashboardOverviewSafety:
    def test_overview_includes_execution_stats(self, client):
        resp = client.get("/v1/dashboard/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert "execution" in data
        assert "audit_entries" in data["execution"]

    def test_overview_includes_scheduler_health(self, client):
        resp = client.get("/v1/dashboard/overview")
        data = resp.json()
        sched = data["scheduler"]
        assert "total_runs" in sched
        assert "total_failures" in sched
