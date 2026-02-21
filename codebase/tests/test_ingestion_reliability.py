"""
Ingestion reliability tests: pull workflow branches, retry patterns,
duplicate handling, region-aware behavior.
Uses mock client to test ReportPullerService without network.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from contracts.schemas.ingestion import IngestionResult, ReportStatus
from platform_foundation.config.settings import (
    AdsApiCredentials,
    NativeSettings,
    configure,
    reset_settings,
)
from services.ingestion_amazon_ads.client import AmazonAdsIngestionClient, RetryConfig
from services.ingestion_amazon_ads.report_puller_service import ReportPullerService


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
# ReportPullerService Workflow Tests
# ---------------------------------------------------------------------------


class TestReportPullerSuccess:
    def test_pull_returns_completed_result(self):
        client = AsyncMock(spec=AmazonAdsIngestionClient)
        client.request_report = AsyncMock(return_value="rpt-001")
        client.poll_and_download_report = AsyncMock(return_value=b"report-data-bytes")

        svc = ReportPullerService(client=client)
        result = asyncio.run(svc.pull(
            profile_id="p-1", marketplace="US",
            report_type="spCampaigns",
            start_date="2024-01-01", end_date="2024-01-07",
        ))

        assert isinstance(result, IngestionResult)
        assert result.success is True
        assert result.report_id == "rpt-001"
        assert result.status == "COMPLETED"
        assert result.metadata["marketplace"] == "US"
        assert result.metadata["size_bytes"] == len(b"report-data-bytes")

    def test_pull_passes_all_params(self):
        client = AsyncMock(spec=AmazonAdsIngestionClient)
        client.request_report = AsyncMock(return_value="rpt-002")
        client.poll_and_download_report = AsyncMock(return_value=b"data")

        svc = ReportPullerService(client=client)
        asyncio.run(svc.pull(
            profile_id="p-eu", marketplace="DE",
            report_type="spTargets", start_date="2024-02-01",
            end_date="2024-02-14", time_unit="SUMMARY",
            poll_interval=5, max_attempts=3,
        ))

        client.request_report.assert_called_once_with(
            profile_id="p-eu", marketplace="DE",
            report_type="spTargets", start_date="2024-02-01",
            end_date="2024-02-14", time_unit="SUMMARY",
        )
        client.poll_and_download_report.assert_called_once_with(
            report_id="rpt-002", profile_id="p-eu", marketplace="DE",
            poll_interval=5, max_attempts=3,
        )


class TestReportPullerTimeout:
    def test_timeout_returns_failure(self):
        client = AsyncMock(spec=AmazonAdsIngestionClient)
        client.request_report = AsyncMock(return_value="rpt-003")
        client.poll_and_download_report = AsyncMock(
            side_effect=TimeoutError("Report did not complete")
        )

        svc = ReportPullerService(client=client)
        result = asyncio.run(svc.pull(
            profile_id="p-1", marketplace="US",
            report_type="spCampaigns",
            start_date="2024-01-01", end_date="2024-01-07",
        ))

        assert result.success is False
        assert result.status == "TIMEOUT"
        assert "did not complete" in result.error


class TestReportPullerFailure:
    def test_request_error_returns_failure(self):
        client = AsyncMock(spec=AmazonAdsIngestionClient)
        client.request_report = AsyncMock(
            side_effect=RuntimeError("Token refresh failed: {}")
        )

        svc = ReportPullerService(client=client)
        result = asyncio.run(svc.pull(
            profile_id="p-1", marketplace="US",
            report_type="spCampaigns",
            start_date="2024-01-01", end_date="2024-01-07",
        ))

        assert result.success is False
        assert result.status == "FAILED"
        assert "Token refresh" in result.error

    def test_download_error_returns_failure(self):
        client = AsyncMock(spec=AmazonAdsIngestionClient)
        client.request_report = AsyncMock(return_value="rpt-004")
        client.poll_and_download_report = AsyncMock(
            side_effect=RuntimeError("Report rpt-004 failed: Internal error")
        )

        svc = ReportPullerService(client=client)
        result = asyncio.run(svc.pull(
            profile_id="p-1", marketplace="US",
            report_type="spCampaigns",
            start_date="2024-01-01", end_date="2024-01-07",
        ))

        assert result.success is False
        assert result.status == "FAILED"
        assert "rpt-004" in result.error


class TestReportPullerLifecycle:
    def test_close_delegates_to_owned_client(self):
        client = AsyncMock(spec=AmazonAdsIngestionClient)
        svc = ReportPullerService(client=client)
        svc._owns_client = True
        asyncio.run(svc.close())
        client.close.assert_called_once()

    def test_close_skips_unowned_client(self):
        client = AsyncMock(spec=AmazonAdsIngestionClient)
        svc = ReportPullerService(client=client)
        svc._owns_client = False
        asyncio.run(svc.close())
        client.close.assert_not_called()


# ---------------------------------------------------------------------------
# Client Retry Configuration
# ---------------------------------------------------------------------------


class TestRetryConfiguration:
    def test_retry_statuses_contain_429(self):
        rc = RetryConfig()
        assert 429 in rc.retry_statuses

    def test_retry_statuses_contain_server_errors(self):
        rc = RetryConfig()
        assert 500 in rc.retry_statuses
        assert 502 in rc.retry_statuses
        assert 503 in rc.retry_statuses

    def test_custom_retry_config(self):
        rc = RetryConfig(max_retries=10, base_delay=0.1, max_delay=5.0)
        assert rc.max_retries == 10
        assert rc.base_delay == 0.1
        assert rc.max_delay == 5.0


# ---------------------------------------------------------------------------
# Client Region + Duplicate Handling
# ---------------------------------------------------------------------------


class TestClientRegionSafety:
    def test_all_na_eu_fe_covered(self):
        from services.ingestion_amazon_ads.client import REGION_ENDPOINTS
        na = {"US", "CA", "MX", "BR"}
        eu = {"UK", "GB", "DE", "FR", "ES", "IT", "NL", "SE", "PL", "IN", "AE", "TR"}
        fe = {"JP", "AU", "SG"}
        assert na.issubset(set(REGION_ENDPOINTS.keys()))
        assert eu.issubset(set(REGION_ENDPOINTS.keys()))
        assert fe.issubset(set(REGION_ENDPOINTS.keys()))

    def test_endpoint_resolution_deterministic(self):
        c = AmazonAdsIngestionClient(client_id="x", client_secret="x", refresh_token="x")
        e1 = c._resolve_endpoint("US")
        e2 = c._resolve_endpoint("US")
        assert e1 == e2


class TestDuplicateHandling:
    def test_425_documented_in_retry_strategy(self):
        """425 duplicate handling is in the client.request() method, not in retry_statuses."""
        rc = RetryConfig()
        assert 425 not in rc.retry_statuses  # 425 is handled separately as idempotent success
