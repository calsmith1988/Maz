"""
Tests for the web dashboard HTML serving and sub-app mount.
"""

import pytest
from fastapi.testclient import TestClient

from contracts.schemas.client_config import ClientConfig
from platform_foundation.config.settings import NativeSettings, configure, reset_settings


@pytest.fixture(autouse=True)
def _setup_config():
    configure(NativeSettings(
        clients=[
            ClientConfig(name="TestCo", marketplaces=["US"]),
        ],
    ))
    yield
    reset_settings()


@pytest.fixture()
def client():
    from apps.api_gateway.app import create_api_app
    app = create_api_app()
    return TestClient(app)


class TestDashboardServing:
    def test_dashboard_serves_html(self, client):
        resp = client.get("/dashboard/")
        assert resp.status_code == 200
        assert "text/html" in resp.headers.get("content-type", "")
        assert "Maz Operations" in resp.text

    def test_dashboard_has_sections(self, client):
        resp = client.get("/dashboard/")
        html = resp.text
        assert "System Health" in html
        assert "Canonical Data" in html
        assert "Pending Approvals" in html
        assert "Scheduler" in html
        assert "Clients" in html
        assert "Agent Status" in html
        assert "Recent Traces" in html

    def test_dashboard_references_api(self, client):
        resp = client.get("/dashboard/")
        html = resp.text
        assert "/v1/dashboard/overview" in html
        assert "/v1/config/clients" in html
        assert "/v1/agents/status" in html
        assert "/v1/orchestration/traces" in html

    def test_dashboard_auto_refresh(self, client):
        resp = client.get("/dashboard/")
        assert "setInterval" in resp.text

    def test_api_still_works_alongside_dashboard(self, client):
        assert client.get("/health").status_code == 200
        assert client.get("/v1/dashboard/overview").status_code == 200
        assert client.get("/dashboard/").status_code == 200


class TestDashboardApp:
    def test_standalone_dashboard_app(self):
        from apps.web.dashboard import create_dashboard_app
        app = create_dashboard_app()
        tc = TestClient(app)
        resp = tc.get("/")
        assert resp.status_code == 200
        assert "Maz Operations" in resp.text
