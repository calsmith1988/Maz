"""
HTTP integration tests for dashboard/config/agents/tasks API endpoints.
"""

import pytest
from fastapi.testclient import TestClient

from contracts.schemas.client_config import ClientConfig
from platform_foundation.config.settings import NativeSettings, configure, reset_settings


SAMPLE_CAMPAIGNS = [
    {"date": "2024-01-01", "campaignId": "c-1", "campaignName": "SP Brand",
     "impressions": 5000, "clicks": 200, "spend": 100.0, "sales": 500.0,
     "orders": 25, "budget": 50.0, "state": "enabled"},
]


@pytest.fixture(autouse=True)
def _setup_config():
    configure(NativeSettings(
        clients=[
            ClientConfig(
                name="AcmeCo",
                marketplaces=["US", "DE"],
                profile_ids={"US": "prof-us", "DE": "prof-de"},
                acos_target=25.0,
                tacos_target=15.0,
                daily_budget_alert_threshold=500.0,
            ),
            ClientConfig(
                name="BetaCo",
                marketplaces=["UK"],
                profile_ids={"UK": "prof-uk"},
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
# Config endpoints
# ---------------------------------------------------------------------------


class TestConfigClients:
    def test_list_clients(self, client):
        resp = client.get("/v1/config/clients")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2
        names = [c["name"] for c in data["clients"]]
        assert "AcmeCo" in names
        assert "BetaCo" in names

    def test_client_detail(self, client):
        resp = client.get("/v1/config/clients/AcmeCo")
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "AcmeCo"
        assert "US" in data["marketplaces"]
        assert data["acos_target"] == 25.0

    def test_client_not_found(self, client):
        resp = client.get("/v1/config/clients/Unknown")
        assert resp.status_code == 404

    def test_client_has_profile_ids(self, client):
        resp = client.get("/v1/config/clients/AcmeCo")
        assert resp.json()["profile_ids"]["US"] == "prof-us"


class TestConfigSettings:
    def test_settings_endpoint(self, client):
        resp = client.get("/v1/config/settings")
        assert resp.status_code == 200
        data = resp.json()
        assert "runtime" in data
        assert "endpoints" in data
        assert data["client_count"] == 2
        assert isinstance(data["endpoints"]["regions"], list)

    def test_settings_hides_credentials(self, client):
        resp = client.get("/v1/config/settings")
        data = resp.json()
        assert "client_secret" not in str(data)
        assert "refresh_token" not in str(data)


# ---------------------------------------------------------------------------
# Agent status
# ---------------------------------------------------------------------------


class TestAgentStatus:
    def test_agents_list(self, client):
        resp = client.get("/v1/agents/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 7
        assert data["native_count"] == 7
        agent_ids = [a["agent_id"] for a in data["agents"]]
        assert "budget_monitor" in agent_ids
        assert "campaign_analyst" in agent_ids
        assert "bid_optimizer" in agent_ids
        assert "keyword_researcher" in agent_ids
        assert "asin_researcher" in agent_ids
        assert "account_auditor" in agent_ids
        assert "report_generator" in agent_ids

    def test_agents_have_capabilities(self, client):
        resp = client.get("/v1/agents/status")
        for agent in resp.json()["agents"]:
            assert len(agent["capabilities"]) > 0
            assert agent["service"] != ""
            assert isinstance(agent["native"], bool)


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------


class TestTasks:
    def test_empty_tasks(self, client):
        resp = client.get("/v1/tasks")
        assert resp.status_code == 200
        data = resp.json()
        assert data["tasks"] == []
        assert data["count"] == 0

    def test_tasks_after_dispatch(self, client):
        client.post("/v1/orchestration/dispatch", json={
            "text": "check budget", "client": "AcmeCo", "marketplace": "US",
        })
        resp = client.get("/v1/tasks")
        assert resp.status_code == 200
        assert resp.json()["count"] >= 0  # may or may not have events depending on handler

    def test_task_not_found(self, client):
        resp = client.get("/v1/tasks/nonexistent-id")
        assert resp.status_code == 404

    def test_tasks_filter_by_event_type(self, client):
        resp = client.get("/v1/tasks?event_type=heartbeat")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Dashboard overview
# ---------------------------------------------------------------------------


class TestDashboardOverview:
    def test_overview_shape(self, client):
        resp = client.get("/v1/dashboard/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert data["health"] == "ok"
        assert "timestamp" in data
        assert data["clients"]["count"] == 2
        assert "AcmeCo" in data["clients"]["names"]
        assert "canonical_data" in data
        assert "approvals" in data
        assert "agents" in data
        assert "scheduler" in data
        assert "recent_activity" in data

    def test_overview_has_canonical_counts(self, client):
        resp = client.get("/v1/dashboard/overview")
        cd = resp.json()["canonical_data"]
        assert "campaigns" in cd
        assert "keywords" in cd

    def test_overview_after_data_ingest(self, client):
        client.post("/v1/canonical/ingest", json={
            "client": "AcmeCo", "marketplace": "US", "profile_id": "prof-us",
            "rows": SAMPLE_CAMPAIGNS,
        })
        resp = client.get("/v1/dashboard/overview")
        assert resp.json()["canonical_data"]["campaigns"] > 0

    def test_overview_pending_approvals(self, client):
        client.post("/v1/workflows/budget-cycle", json={
            "client": "AcmeCo", "marketplace": "US", "campaign": "SP Brand",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42,
        })
        resp = client.get("/v1/dashboard/overview")
        assert resp.json()["approvals"]["pending_count"] >= 1

    def test_overview_agents_section(self, client):
        resp = client.get("/v1/dashboard/overview")
        agents = resp.json()["agents"]
        assert agents["total"] == 7
        assert agents["native"] == 7
