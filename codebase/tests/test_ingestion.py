"""
Tests for native ingestion_amazon_ads services.
Covers: region routing, header construction, retry config, contract shapes.
No network or legacy dependencies.
"""

from dataclasses import asdict

import pytest

from contracts.schemas.ingestion import IngestionResult, ReportRequest, ReportStatus
from platform_foundation.config.settings import (
    AdsApiCredentials,
    NativeSettings,
    configure,
    reset_settings,
)
from services.ingestion_amazon_ads.client import (
    REGION_ENDPOINTS,
    AmazonAdsIngestionClient,
    RetryConfig,
)


@pytest.fixture(autouse=True)
def _reset_config():
    configure(NativeSettings(
        ads_credentials=AdsApiCredentials(
            client_id="test-cid",
            client_secret="test-secret",
            refresh_token="test-token",
        ),
    ))
    yield
    reset_settings()


# ---------------------------------------------------------------------------
# Region Routing
# ---------------------------------------------------------------------------


class TestRegionRouting:
    def test_na_marketplaces(self):
        c = AmazonAdsIngestionClient(client_id="x", client_secret="x", refresh_token="x")
        for mkt in ("US", "CA", "MX", "BR"):
            assert c._resolve_endpoint(mkt) == "https://advertising-api.amazon.com"

    def test_eu_marketplaces(self):
        c = AmazonAdsIngestionClient(client_id="x", client_secret="x", refresh_token="x")
        for mkt in ("UK", "GB", "DE", "FR", "ES", "IT", "NL", "SE", "PL", "IN", "AE", "TR"):
            assert c._resolve_endpoint(mkt) == "https://advertising-api-eu.amazon.com"

    def test_fe_marketplaces(self):
        c = AmazonAdsIngestionClient(client_id="x", client_secret="x", refresh_token="x")
        for mkt in ("JP", "AU", "SG"):
            assert c._resolve_endpoint(mkt) == "https://advertising-api-fe.amazon.com"

    def test_unsupported_marketplace_raises(self):
        c = AmazonAdsIngestionClient(client_id="x", client_secret="x", refresh_token="x")
        with pytest.raises(ValueError, match="Unsupported marketplace"):
            c._resolve_endpoint("ZZ")

    def test_endpoint_override(self):
        c = AmazonAdsIngestionClient(
            client_id="x", client_secret="x", refresh_token="x",
            endpoint_overrides={"US": "https://mock.example.com"},
        )
        assert c._resolve_endpoint("US") == "https://mock.example.com"
        assert c._resolve_endpoint("DE") == "https://advertising-api-eu.amazon.com"

    def test_case_insensitive_marketplace(self):
        c = AmazonAdsIngestionClient(client_id="x", client_secret="x", refresh_token="x")
        assert c._resolve_endpoint("us") == "https://advertising-api.amazon.com"
        assert c._resolve_endpoint("de") == "https://advertising-api-eu.amazon.com"

    def test_all_required_regions_covered(self):
        required = {"US", "CA", "UK", "GB", "DE", "FR", "ES", "IT", "JP", "AU", "SG"}
        assert required.issubset(set(REGION_ENDPOINTS.keys()))


# ---------------------------------------------------------------------------
# Header Construction
# ---------------------------------------------------------------------------


class TestClientHeaders:
    def test_headers_include_client_id_and_auth(self):
        c = AmazonAdsIngestionClient(client_id="my-cid", client_secret="s", refresh_token="r")
        c._access_token = "tok-123"
        headers = c._build_headers("profile-456")
        assert headers["Amazon-Advertising-API-ClientId"] == "my-cid"
        assert headers["Authorization"] == "Bearer tok-123"
        assert headers["Amazon-Advertising-API-Scope"] == "profile-456"

    def test_headers_v3_content_type(self):
        c = AmazonAdsIngestionClient(client_id="c", client_secret="s", refresh_token="r")
        c._access_token = "t"
        assert c._build_headers("p")["Content-Type"] == "application/vnd.amazon.ads.v3+json"

    def test_headers_omit_scope_when_empty(self):
        c = AmazonAdsIngestionClient(client_id="c", client_secret="s", refresh_token="r")
        c._access_token = "t"
        headers = c._build_headers("")
        assert "Amazon-Advertising-API-Scope" not in headers

    def test_credentials_from_settings_when_not_provided(self):
        c = AmazonAdsIngestionClient()
        assert c._client_id == "test-cid"
        assert c._client_secret == "test-secret"
        assert c._refresh_token == "test-token"


# ---------------------------------------------------------------------------
# Retry Config
# ---------------------------------------------------------------------------


class TestRetryConfig:
    def test_defaults(self):
        rc = RetryConfig()
        assert rc.max_retries == 3
        assert rc.base_delay == 2.0
        assert 429 in rc.retry_statuses
        assert 500 in rc.retry_statuses
        assert 502 in rc.retry_statuses
        assert 503 in rc.retry_statuses

    def test_custom(self):
        rc = RetryConfig(max_retries=5, base_delay=0.5, max_delay=10.0)
        assert rc.max_retries == 5
        assert rc.max_delay == 10.0


# ---------------------------------------------------------------------------
# Contract Schemas
# ---------------------------------------------------------------------------


class TestIngestionContracts:
    def test_report_request_defaults(self):
        rr = ReportRequest(
            profile_id="p1", marketplace="US",
            report_type="spCampaigns", start_date="2024-01-01", end_date="2024-01-07",
        )
        assert rr.time_unit == "DAILY"
        d = asdict(rr)
        assert d["marketplace"] == "US"

    def test_report_status_fields(self):
        rs = ReportStatus(report_id="r1", status="COMPLETED", url="https://example.com/dl")
        assert rs.failure_reason == ""
        d = asdict(rs)
        assert d["status"] == "COMPLETED"

    def test_ingestion_result_success(self):
        ir = IngestionResult(
            success=True, report_id="r1", status="COMPLETED",
            metadata={"size_bytes": 1024},
        )
        d = asdict(ir)
        assert d["success"] is True
        assert d["metadata"]["size_bytes"] == 1024

    def test_ingestion_result_failure(self):
        ir = IngestionResult(success=False, status="FAILED", error="timeout")
        assert ir.error == "timeout"
        assert ir.report_id == ""


# ---------------------------------------------------------------------------
# Account Operator (payload builder)
# ---------------------------------------------------------------------------


class TestAccountOperatorPayloads:
    def test_budget_increase_payload(self):
        from services.policy_and_execution.account_operator_service import AccountOperatorService
        svc = AccountOperatorService()
        payload = svc.build_execution_payload(
            action_type="budget_increase",
            profile_id="prof-1",
            marketplace="US",
            parameters={"campaign": "SP Brand", "budget": 60.0, "previous_budget": 50.0},
        )
        assert payload["action_type"] == "budget_increase"
        assert payload["execution"]["method"] == "PUT"
        assert payload["execution"]["profile_id"] == "prof-1"
        assert payload["execution"]["body"]["budget"] == 60.0

    def test_bid_change_payload(self):
        from services.policy_and_execution.account_operator_service import AccountOperatorService
        svc = AccountOperatorService()
        payload = svc.build_execution_payload(
            action_type="bid_change",
            profile_id="prof-1",
            marketplace="DE",
            parameters={"targetId": "t-1", "bid": 1.5},
        )
        assert payload["execution"]["endpoint"] == "/v2/sp/targets"
        assert payload["execution"]["marketplace"] == "DE"

    def test_campaign_state_change_payload(self):
        from services.policy_and_execution.account_operator_service import AccountOperatorService
        svc = AccountOperatorService()
        payload = svc.build_execution_payload(
            action_type="campaign_state_change",
            profile_id="prof-1",
            marketplace="US",
            parameters={"campaignId": "c-1", "state": "paused"},
        )
        assert payload["action_type"] == "campaign_state_change"

    def test_unknown_action_type_uses_defaults(self):
        from services.policy_and_execution.account_operator_service import AccountOperatorService
        svc = AccountOperatorService()
        payload = svc.build_execution_payload(
            action_type="custom_action",
            profile_id="p", marketplace="US", parameters={"key": "val"},
        )
        assert payload["action_type"] == "custom_action"
        assert payload["execution"]["method"] == "POST"
