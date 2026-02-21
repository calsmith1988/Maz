"""
HTTP integration tests for the full budget-cycle pipeline.
Uses FastAPI TestClient to exercise endpoints end-to-end
without network or legacy dependencies.
"""

import pytest
from fastapi.testclient import TestClient

from contracts.schemas.client_config import ClientConfig
from platform_foundation.config.settings import NativeSettings, configure, reset_settings


@pytest.fixture(autouse=True)
def _setup_config():
    configure(NativeSettings(
        clients=[
            ClientConfig(
                name="TestCo",
                marketplaces=["US", "DE"],
                profile_ids={"US": "prof-us-1", "DE": "prof-de-2"},
                acos_target=25.0,
                tacos_target=15.0,
                daily_budget_alert_threshold=500.0,
            ),
        ],
    ))
    yield
    reset_settings()


@pytest.fixture()
def client():
    from apps.api_gateway.app import create_api_app
    app = create_api_app()
    return TestClient(app)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


class TestHealth:
    def test_health_ok(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


# ---------------------------------------------------------------------------
# Read Model
# ---------------------------------------------------------------------------


class TestReadModelEndpoint:
    def test_account_snapshot_found(self, client):
        resp = client.post("/v1/read/account-snapshot", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["schema_version"] == "1.0.0"
        assert data["payload"]["profile_id"] == "prof-us-1"
        assert data["coverage_pct"] == 100.0

    def test_account_snapshot_unknown_client(self, client):
        resp = client.post("/v1/read/account-snapshot", json={
            "client": "NoSuch", "marketplace": "US",
        })
        assert resp.status_code == 200
        assert resp.json()["payload"]["found"] is False
        assert resp.json()["uncertainty"] == "high"


# ---------------------------------------------------------------------------
# Decision Endpoint
# ---------------------------------------------------------------------------


class TestDecisionEndpoint:
    def test_budget_decision_returns_recommendations(self, client):
        resp = client.post("/v1/decisions/budget", json={
            "client": "TestCo", "marketplace": "US", "campaign": "SP Brand",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42, "acos_target": 25,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["recommendations"]) == 1
        assert data["recommendations"][0]["recommendation_type"] == "budget_increase_candidate"
        assert len(data["change_candidates"]) == 1
        assert isinstance(data["summary"], str)
        assert len(data["summary"]) > 0

    def test_budget_decision_hold(self, client):
        resp = client.post("/v1/decisions/budget", json={
            "client": "TestCo", "marketplace": "US", "campaign": "SP Core",
            "current_budget": 100, "spend": 60, "sales": 300, "clicks": 80, "acos_target": 25,
        })
        data = resp.json()
        assert data["recommendations"][0]["recommendation_type"] == "hold"
        assert data["change_candidates"] == []


# ---------------------------------------------------------------------------
# Budget Cycle Workflow (happy path)
# ---------------------------------------------------------------------------


class TestWorkflowEndpoint:
    def test_profitable_exhausted_creates_approval(self, client):
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "TestCo", "marketplace": "US", "campaign": "SP Brand",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42, "acos_target": 25,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["outcome"] == "pending_approval"
        assert data["schema_version"] == "1.0.0"
        assert "approval" in data
        assert data["approval"]["status"] == "pending"
        assert data["recommendation"]["recommendation_type"] == "budget_increase_candidate"
        assert "summary" in data
        assert len(data["steps"]) >= 4

    def test_healthy_campaign_holds(self, client):
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "TestCo", "marketplace": "US", "campaign": "SP Core",
            "current_budget": 100, "spend": 60, "sales": 300, "clicks": 80, "acos_target": 25,
        })
        data = resp.json()
        assert data["outcome"] == "hold"
        assert "approval" not in data or data.get("approval") is None

    def test_workflow_includes_trace(self, client):
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "TestCo", "marketplace": "US", "campaign": "SP Brand",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42, "acos_target": 25,
        })
        data = resp.json()
        assert "trace" in data
        events = [t["event"] for t in data["trace"]]
        assert "read_model_completed" in events
        assert "decision_completed" in events

    def test_workflow_coverage_gating(self, client):
        """Unknown client has 0% coverage, which gates the decision to hold."""
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "UnknownCo", "marketplace": "US", "campaign": "SP Brand",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42, "acos_target": 25,
        })
        data = resp.json()
        assert data["outcome"] == "hold"
        assert "risk_flags" in data
        assert any(f["severity"] == "high" for f in data["risk_flags"])


# ---------------------------------------------------------------------------
# Approval Endpoints
# ---------------------------------------------------------------------------


class TestApprovalEndpoints:
    def _create_pending_approval(self, client):
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "TestCo", "marketplace": "US", "campaign": "SP Brand",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42, "acos_target": 25,
        })
        return resp.json()["approval"]["approval_id"]

    def test_list_pending(self, client):
        aid = self._create_pending_approval(client)
        resp = client.get("/v1/approvals")
        assert resp.status_code == 200
        ids = [a["approval_id"] for a in resp.json()["approvals"]]
        assert aid in ids

    def test_get_approval(self, client):
        aid = self._create_pending_approval(client)
        resp = client.get(f"/v1/approvals/{aid}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "pending"

    def test_get_nonexistent_approval(self, client):
        resp = client.get("/v1/approvals/apr-doesnotexist")
        assert resp.status_code == 404

    def test_approve_triggers_execution(self, client):
        aid = self._create_pending_approval(client)
        resp = client.post(f"/v1/approvals/{aid}/resolve", json={
            "approved": True, "resolved_by": "test-user",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["approval"]["status"] == "approved"
        assert data["approval"]["resolved_by"] == "test-user"
        assert data["execution_result"] is not None

    def test_reject_no_execution(self, client):
        aid = self._create_pending_approval(client)
        resp = client.post(f"/v1/approvals/{aid}/resolve", json={
            "approved": False, "resolved_by": "reviewer",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["approval"]["status"] == "rejected"
        assert data["execution_result"] is None

    def test_double_resolve_conflict(self, client):
        aid = self._create_pending_approval(client)
        client.post(f"/v1/approvals/{aid}/resolve", json={"approved": True})
        resp = client.post(f"/v1/approvals/{aid}/resolve", json={"approved": False})
        assert resp.status_code == 409

    def test_resolve_nonexistent_approval(self, client):
        resp = client.post("/v1/approvals/apr-nope/resolve", json={"approved": True})
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Validation edge cases
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_zero_budget_does_not_crash(self, client):
        resp = client.post("/v1/decisions/budget", json={
            "client": "TestCo", "marketplace": "US", "campaign": "New",
            "current_budget": 0, "spend": 0, "sales": 0, "clicks": 0,
        })
        assert resp.status_code == 200
        assert resp.json()["recommendations"][0]["recommendation_type"] == "hold"

    def test_negative_spend_does_not_crash(self, client):
        resp = client.post("/v1/decisions/budget", json={
            "client": "TestCo", "marketplace": "US", "campaign": "X",
            "current_budget": 50, "spend": -1, "sales": 100, "clicks": 20,
        })
        assert resp.status_code == 200

    def test_eu_marketplace_workflow(self, client):
        resp = client.post("/v1/workflows/budget-cycle", json={
            "client": "TestCo", "marketplace": "DE", "campaign": "SP EU",
            "current_budget": 50, "spend": 50, "sales": 250, "clicks": 30, "acos_target": 25,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["steps"][0]["data"]["profile_id"] == "prof-de-2"
