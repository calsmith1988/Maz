"""
HTTP integration tests for orchestration API endpoints.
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
                marketplaces=["US"],
                profile_ids={"US": "prof-1"},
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
# Health / Status
# ---------------------------------------------------------------------------


class TestOrchestrationStatus:
    def test_status_endpoint(self, client):
        resp = client.get("/v1/orchestration/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["service"] == "orchestration"
        assert "heartbeat" in data
        assert data["heartbeat"]["status"] in ("healthy", "degraded")

    def test_status_includes_jobs(self, client):
        resp = client.get("/v1/orchestration/status")
        assert "jobs" in resp.json()


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------


class TestHeartbeat:
    def test_trigger_heartbeat(self, client):
        resp = client.post("/v1/orchestration/heartbeat")
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert "heartbeat" in data

    def test_heartbeat_records_trace(self, client):
        client.post("/v1/orchestration/heartbeat")
        resp = client.get("/v1/orchestration/traces")
        traces = resp.json()["traces"]
        assert any(t["event"] == "heartbeat" for t in traces)


# ---------------------------------------------------------------------------
# Traces
# ---------------------------------------------------------------------------


class TestTraces:
    def test_empty_traces(self, client):
        resp = client.get("/v1/orchestration/traces")
        assert resp.status_code == 200
        assert resp.json()["count"] == 0

    def test_traces_after_dispatch(self, client):
        client.post("/v1/orchestration/dispatch", json={
            "text": "check budget", "client": "TestCo", "marketplace": "US",
        })
        resp = client.get("/v1/orchestration/traces")
        data = resp.json()
        assert data["count"] >= 1

    def test_traces_filter_by_correlation(self, client):
        result = client.post("/v1/orchestration/dispatch", json={
            "text": "check budget",
        }).json()
        cid = result.get("correlation_id", "")
        resp = client.get(f"/v1/orchestration/traces?correlation_id={cid}")
        data = resp.json()
        assert data["count"] >= 1
        assert all(t["correlation_id"] == cid for t in data["traces"])


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


class TestJobs:
    def test_list_empty(self, client):
        resp = client.get("/v1/orchestration/jobs")
        assert resp.status_code == 200
        assert resp.json()["jobs"] == []

    def test_register_job(self, client):
        resp = client.post("/v1/orchestration/jobs", json={
            "name": "daily_report",
            "schedule_minutes": 1440,
            "agent": "report_generator",
            "description": "Daily report generation",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "daily_report"
        assert data["job_id"].startswith("job-")

        jobs = client.get("/v1/orchestration/jobs").json()["jobs"]
        assert len(jobs) == 1

    def test_unregister_job(self, client):
        data = client.post("/v1/orchestration/jobs", json={
            "name": "temp", "schedule_minutes": 60,
        }).json()
        resp = client.delete(f"/v1/orchestration/jobs/{data['job_id']}")
        assert resp.status_code == 200
        assert resp.json()["removed"] is True

        assert len(client.get("/v1/orchestration/jobs").json()["jobs"]) == 0

    def test_unregister_nonexistent(self, client):
        resp = client.delete("/v1/orchestration/jobs/nonexistent")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Dispatch (message routing)
# ---------------------------------------------------------------------------


class TestDispatch:
    def test_dispatch_routes_budget(self, client):
        resp = client.post("/v1/orchestration/dispatch", json={
            "text": "Check the budget for SP Brand",
            "client": "TestCo",
            "marketplace": "US",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["agent"] == "budget_monitor"

    def test_dispatch_routes_report(self, client):
        resp = client.post("/v1/orchestration/dispatch", json={
            "text": "Generate a performance report",
        })
        data = resp.json()
        assert data["agent"] == "report_generator"

    def test_dispatch_no_handler_returns_error(self, client):
        resp = client.post("/v1/orchestration/dispatch", json={
            "text": "Check the budget",
        })
        data = resp.json()
        assert data["success"] is True
        assert "no_handler" in data["result"]["error"]

    def test_dispatch_records_events(self, client):
        resp = client.post("/v1/orchestration/dispatch", json={
            "text": "budget check",
        })
        cid = resp.json()["correlation_id"]
        events = client.get(f"/v1/orchestration/events?correlation_id={cid}").json()
        assert events["count"] >= 1


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


class TestEvents:
    def test_empty_events(self, client):
        resp = client.get("/v1/orchestration/events")
        assert resp.status_code == 200
        assert resp.json()["count"] == 0

    def test_events_after_dispatch(self, client):
        client.post("/v1/orchestration/dispatch", json={"text": "budget"})
        resp = client.get("/v1/orchestration/events")
        assert resp.json()["count"] >= 1
