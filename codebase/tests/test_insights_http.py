"""
HTTP integration tests for native insight service endpoints.
Exercises the canonical store -> insight service -> API response pipeline.
"""

import pytest
from fastapi.testclient import TestClient

from contracts.schemas.client_config import ClientConfig
from platform_foundation.config.settings import NativeSettings, configure, reset_settings


SAMPLE_CAMPAIGNS = [
    {
        "date": "2024-01-01", "campaignId": "c-100", "campaignName": "SP Brand Exact",
        "campaignType": "SP", "impressions": 5000, "clicks": 200,
        "spend": 100.0, "sales": 500.0, "orders": 25, "budget": 50.0, "state": "enabled",
    },
    {
        "date": "2024-01-01", "campaignId": "c-200", "campaignName": "SP Generic Broad",
        "campaignType": "SP", "impressions": 3000, "clicks": 100,
        "spend": 80.0, "sales": 100.0, "orders": 5, "budget": 100.0, "state": "enabled",
    },
    {
        "date": "2024-01-01", "campaignId": "c-300", "campaignName": "SP Low Volume",
        "campaignType": "SP", "impressions": 20, "clicks": 1,
        "spend": 0.5, "sales": 0.0, "orders": 0, "budget": 10.0, "state": "enabled",
    },
]

SAMPLE_KEYWORDS = [
    {
        "date": "2024-01-01", "campaignId": "c-100", "keywordId": "k-1",
        "keywordText": "running shoes", "matchType": "BROAD",
        "impressions": 2000, "clicks": 80, "spend": 20.0, "sales": 200.0,
        "orders": 10, "bid": 0.50, "state": "enabled",
    },
    {
        "date": "2024-01-01", "campaignId": "c-100", "keywordId": "k-2",
        "keywordText": "cheap shoes", "matchType": "BROAD",
        "impressions": 1500, "clicks": 60, "spend": 40.0, "sales": 0.0,
        "orders": 0, "bid": 0.80, "state": "enabled",
    },
]


@pytest.fixture(autouse=True)
def _setup_config():
    configure(NativeSettings(
        clients=[
            ClientConfig(
                name="TestCo",
                marketplaces=["US", "DE"],
                profile_ids={"US": "prof-us-1", "DE": "prof-de-2"},
                acos_target=25.0,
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


def _ingest_campaigns(client):
    client.post("/v1/canonical/ingest", json={
        "client": "TestCo", "marketplace": "US", "profile_id": "prof-us-1",
        "report_type": "campaign", "rows": SAMPLE_CAMPAIGNS,
    })


def _ingest_keywords(client):
    client.post("/v1/canonical/ingest", json={
        "client": "TestCo", "marketplace": "US", "profile_id": "prof-us-1",
        "report_type": "keyword", "rows": SAMPLE_KEYWORDS,
    })


# ---------------------------------------------------------------------------
# Campaign Analysis Endpoint
# ---------------------------------------------------------------------------


class TestCampaignAnalysisEndpoint:
    def test_with_data(self, client):
        _ingest_campaigns(client)
        resp = client.post("/v1/insights/campaign-analysis", json={
            "client": "TestCo", "marketplace": "US", "acos_target": 25.0,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["recommendations"]) == 3  # 3 campaigns
        assert isinstance(data["summary"], str)

    def test_without_data(self, client):
        resp = client.post("/v1/insights/campaign-analysis", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        assert "No campaign data" in resp.json()["summary"]

    def test_identifies_struggling_campaign(self, client):
        _ingest_campaigns(client)
        resp = client.post("/v1/insights/campaign-analysis", json={
            "client": "TestCo", "marketplace": "US", "acos_target": 25.0,
        })
        recs = resp.json()["recommendations"]
        struggling = [r for r in recs if r["evidence"]["category"] == "struggling"]
        assert len(struggling) == 1
        assert struggling[0]["evidence"]["campaign_name"] == "SP Generic Broad"


# ---------------------------------------------------------------------------
# Bid Optimization Endpoint
# ---------------------------------------------------------------------------


class TestBidOptimizationEndpoint:
    def test_with_data(self, client):
        _ingest_keywords(client)
        resp = client.post("/v1/insights/bid-optimization", json={
            "client": "TestCo", "marketplace": "US", "acos_target": 25.0,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["recommendations"]) == 2

    def test_without_data(self, client):
        resp = client.post("/v1/insights/bid-optimization", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        assert "No keyword data" in resp.json()["summary"]

    def test_identifies_change_candidates(self, client):
        _ingest_keywords(client)
        resp = client.post("/v1/insights/bid-optimization", json={
            "client": "TestCo", "marketplace": "US", "acos_target": 25.0,
        })
        assert len(resp.json()["change_candidates"]) > 0


# ---------------------------------------------------------------------------
# Keyword Opportunities Endpoint
# ---------------------------------------------------------------------------


class TestKeywordOpportunitiesEndpoint:
    def test_with_data(self, client):
        _ingest_keywords(client)
        resp = client.post("/v1/insights/keyword-opportunities", json={
            "client": "TestCo", "marketplace": "US", "acos_target": 25.0,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["recommendations"]) == 2

    def test_without_data(self, client):
        resp = client.post("/v1/insights/keyword-opportunities", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        assert "No keyword data" in resp.json()["summary"]

    def test_finds_promotion_candidate(self, client):
        _ingest_keywords(client)
        resp = client.post("/v1/insights/keyword-opportunities", json={
            "client": "TestCo", "marketplace": "US", "acos_target": 25.0,
        })
        recs = resp.json()["recommendations"]
        promotions = [r for r in recs if r["recommendation_type"] == "keyword_promotion"]
        assert len(promotions) == 1
        assert promotions[0]["evidence"]["keyword_text"] == "running shoes"


# ---------------------------------------------------------------------------
# Account Audit Endpoint
# ---------------------------------------------------------------------------


class TestAccountAuditEndpoint:
    def test_with_data(self, client):
        _ingest_campaigns(client)
        resp = client.post("/v1/insights/account-audit", json={
            "client": "TestCo", "marketplace": "US", "acos_target": 25.0,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["recommendations"]) == 1
        rec = data["recommendations"][0]
        assert rec["recommendation_type"] == "account_audit_complete"
        assert "health_score" in rec["evidence"]
        assert 0 <= rec["evidence"]["health_score"] <= 100

    def test_without_data(self, client):
        resp = client.post("/v1/insights/account-audit", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.status_code == 200
        assert "No campaign data" in resp.json()["summary"]

    def test_flags_concentration_risk(self, client):
        """Ingest data where one campaign dominates spend (>70% of total)."""
        client.post("/v1/canonical/ingest", json={
            "client": "TestCo", "marketplace": "US", "profile_id": "prof-us-1",
            "report_type": "campaign",
            "rows": [
                {"date": "2024-01-01", "campaignId": "c-big", "campaignName": "SP Big",
                 "impressions": 8000, "clicks": 300, "spend": 200.0, "sales": 600.0,
                 "orders": 30, "budget": 250.0, "state": "enabled"},
                {"date": "2024-01-01", "campaignId": "c-small", "campaignName": "SP Small",
                 "impressions": 500, "clicks": 20, "spend": 10.0, "sales": 30.0,
                 "orders": 2, "budget": 20.0, "state": "enabled"},
            ],
        })
        resp = client.post("/v1/insights/account-audit", json={
            "client": "TestCo", "marketplace": "US",
        })
        flags = resp.json()["risk_flags"]
        assert any("concentration" in f["flag_id"] for f in flags)

    def test_no_change_candidates(self, client):
        _ingest_campaigns(client)
        resp = client.post("/v1/insights/account-audit", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert resp.json()["change_candidates"] == []

    def test_audit_summary_includes_health_score(self, client):
        _ingest_campaigns(client)
        resp = client.post("/v1/insights/account-audit", json={
            "client": "TestCo", "marketplace": "US",
        })
        assert "Health score:" in resp.json()["summary"]
