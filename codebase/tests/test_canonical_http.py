"""
HTTP integration tests for canonical model and enriched read model endpoints.
Exercises the ingest -> query -> read model pipeline via the API.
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


SAMPLE_CAMPAIGN_ROWS = [
    {
        "date": "2024-01-01",
        "campaignId": "c-100",
        "campaignName": "SP Brand Exact",
        "campaignType": "SP",
        "impressions": 5000,
        "clicks": 200,
        "spend": 100.0,
        "sales": 500.0,
        "orders": 25,
        "budget": 50.0,
        "state": "enabled",
    },
    {
        "date": "2024-01-02",
        "campaignId": "c-100",
        "campaignName": "SP Brand Exact",
        "campaignType": "SP",
        "impressions": 4500,
        "clicks": 180,
        "spend": 90.0,
        "sales": 450.0,
        "orders": 20,
        "budget": 50.0,
        "state": "enabled",
    },
]


# ---------------------------------------------------------------------------
# Canonical Ingest
# ---------------------------------------------------------------------------


class TestCanonicalIngest:
    def test_ingest_campaign_rows(self, client):
        resp = client.post("/v1/canonical/ingest", json={
            "client": "TestCo",
            "marketplace": "US",
            "profile_id": "prof-us-1",
            "report_type": "campaign",
            "rows": SAMPLE_CAMPAIGN_ROWS,
            "expected_dates": ["2024-01-01", "2024-01-02"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["rows_ingested"] == 2
        assert data["quality"]["coverage_pct"] == 100.0
        assert data["quality"]["row_count"] == 2
        assert data["store_totals"]["campaigns"] == 2

    def test_ingest_keyword_rows(self, client):
        resp = client.post("/v1/canonical/ingest", json={
            "client": "TestCo",
            "marketplace": "US",
            "profile_id": "prof-us-1",
            "report_type": "keyword",
            "rows": [{"date": "2024-01-01", "campaignId": "c-1", "keywordId": "k-1",
                       "keywordText": "test", "matchType": "EXACT"}],
        })
        assert resp.status_code == 200
        assert resp.json()["rows_ingested"] == 1
        assert resp.json()["store_totals"]["keywords"] == 1

    def test_ingest_empty_rows(self, client):
        resp = client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "p",
            "rows": [],
        })
        assert resp.status_code == 200
        assert resp.json()["rows_ingested"] == 0

    def test_ingest_with_missing_dates(self, client):
        resp = client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "p",
            "rows": SAMPLE_CAMPAIGN_ROWS[:1],
            "expected_dates": ["2024-01-01", "2024-01-02", "2024-01-03"],
        })
        data = resp.json()
        assert data["quality"]["coverage_pct"] == pytest.approx(33.3, abs=0.1)
        assert "2024-01-02" in data["quality"]["missing_dates"]


class TestCanonicalStats:
    def test_stats_empty(self, client):
        resp = client.get("/v1/canonical/stats")
        assert resp.status_code == 200
        assert resp.json()["campaigns"] == 0

    def test_stats_after_ingest(self, client):
        client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "p",
            "rows": SAMPLE_CAMPAIGN_ROWS,
        })
        resp = client.get("/v1/canonical/stats")
        assert resp.json()["campaigns"] == 2


# ---------------------------------------------------------------------------
# Enriched Read Model Endpoints
# ---------------------------------------------------------------------------


class TestCampaignSnapshotEndpoint:
    def _ingest(self, client):
        client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "prof-us-1",
            "rows": SAMPLE_CAMPAIGN_ROWS,
        })

    def test_campaign_snapshot_with_data(self, client):
        self._ingest(client)
        resp = client.post("/v1/read/campaign-snapshot", json={
            "client": "TestCo", "marketplace": "US", "campaign": "c-100",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["payload"]["available"] is True
        assert data["payload"]["campaign_name"] == "SP Brand Exact"
        assert data["payload"]["spend"] == 190.0
        assert data["payload"]["acos"] == 20.0
        assert data["coverage_pct"] == 100.0
        assert data["uncertainty"] == "low"

    def test_campaign_snapshot_no_data(self, client):
        resp = client.post("/v1/read/campaign-snapshot", json={
            "client": "TestCo", "marketplace": "US", "campaign": "c-missing",
        })
        assert resp.status_code == 200
        assert resp.json()["payload"]["available"] is False

    def test_campaign_snapshot_unknown_campaign(self, client):
        self._ingest(client)
        resp = client.post("/v1/read/campaign-snapshot", json={
            "client": "TestCo", "marketplace": "US", "campaign": "c-404",
        })
        assert resp.json()["payload"]["available"] is False


class TestCampaignListEndpoint:
    def test_campaign_list_with_data(self, client):
        client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "prof-us-1",
            "rows": SAMPLE_CAMPAIGN_ROWS,
        })
        resp = client.post("/v1/read/campaign-list", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["payload"]["available"] is True
        assert "summary" in data["payload"]

    def test_campaign_list_empty(self, client):
        resp = client.post("/v1/read/campaign-list", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.json()["payload"]["available"] is False


class TestReportSummaryEndpoint:
    def test_summary_with_canonical_data(self, client):
        client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "prof-us-1",
            "rows": SAMPLE_CAMPAIGN_ROWS,
        })
        resp = client.post("/v1/read/report-summary", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["coverage_pct"] == 100.0
        assert "canonical_model" in data["provenance"]

    def test_summary_without_data(self, client):
        resp = client.post("/v1/read/report-summary", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        assert resp.json()["coverage_pct"] == 0.0
        assert resp.json()["uncertainty"] == "high"


# ---------------------------------------------------------------------------
# Account snapshot now includes canonical metrics
# ---------------------------------------------------------------------------


class TestAccountSnapshotWithCanonical:
    def test_includes_metrics_after_ingest(self, client):
        client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "prof-us-1",
            "rows": SAMPLE_CAMPAIGN_ROWS,
        })
        resp = client.post("/v1/read/account-snapshot", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "metrics" in data["payload"]
        assert data["payload"]["metrics"]["spend"] == 190.0
        assert data["payload"]["metrics"]["acos"] == 20.0
        assert "canonical_model" in data["provenance"]

    def test_no_metrics_without_ingest(self, client):
        resp = client.post("/v1/read/account-snapshot", json={
            "client": "TestCo", "marketplace": "US",
        })
        data = resp.json()
        assert "metrics" not in data["payload"]
