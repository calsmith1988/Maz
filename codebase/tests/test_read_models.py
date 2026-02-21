"""
Tests for native read_models services.
Verifies: config-driven account snapshots, canonical-data-driven campaign
snapshots, contract envelope shape, token-safe summary pattern.
"""

import asyncio
from dataclasses import asdict

import pytest

from contracts.schemas.canonical import CanonicalCampaignRow
from contracts.schemas.client_config import ClientConfig
from contracts.schemas.common import ContractEnvelope
from platform_foundation.config.settings import NativeSettings, configure, reset_settings
from services.canonical_model.metrics import attach_derived_metrics
from services.canonical_model.store import CanonicalStore
from services.read_models.query_service import ReadModelQueryService
from services.read_models.report_generator_service import ReportGeneratorService


TEST_CLIENTS = [
    ClientConfig(
        name="Acme",
        marketplaces=["US", "DE", "UK"],
        profile_ids={"US": "prof-us-100", "DE": "prof-de-200", "UK": "prof-uk-300"},
        acos_target=22.0,
        tacos_target=12.0,
        daily_budget_alert_threshold=800.0,
    ),
    ClientConfig(
        name="BrandX",
        marketplaces=["US"],
        profile_ids={"US": "prof-bx-1"},
        acos_target=30.0,
    ),
]


def _make_canonical_store() -> CanonicalStore:
    store = CanonicalStore()
    rows = []
    for date in ("2024-01-01", "2024-01-02"):
        row = CanonicalCampaignRow(
            date=date, client="Acme", marketplace="US",
            profile_id="prof-us-100", campaign_id="c-100",
            campaign_name="SP Brand", campaign_type="SP",
            impressions=5000, clicks=200, spend=100.0,
            sales=500.0, orders=25, budget=50.0,
        )
        attach_derived_metrics(row)
        rows.append(row)
    store.ingest_campaigns(rows)
    return store


@pytest.fixture(autouse=True)
def _setup_config():
    configure(NativeSettings(clients=TEST_CLIENTS))
    yield
    reset_settings()


# ---------------------------------------------------------------------------
# Account Snapshot (config-only, no canonical)
# ---------------------------------------------------------------------------


class TestAccountSnapshot:
    def test_known_client_known_marketplace(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("Acme", "US"))
        assert isinstance(env, ContractEnvelope)
        assert env.coverage_pct == 100.0
        assert env.uncertainty == "low"
        assert env.payload["profile_id"] == "prof-us-100"
        assert env.payload["acos_target"] == 22.0
        assert env.payload["marketplace_configured"] is True

    def test_known_client_unconfigured_marketplace(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("Acme", "JP"))
        assert env.coverage_pct == 60.0
        assert env.uncertainty == "medium"
        assert env.payload["marketplace_configured"] is False

    def test_unknown_client(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("NoSuchClient", "US"))
        assert env.coverage_pct == 0.0
        assert env.uncertainty == "high"
        assert env.payload["found"] is False

    def test_eu_marketplace_snapshot(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("Acme", "DE"))
        assert env.payload["profile_id"] == "prof-de-200"

    def test_second_client(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("BrandX", "US"))
        assert env.payload["acos_target"] == 30.0


# ---------------------------------------------------------------------------
# Account Snapshot with Canonical Data
# ---------------------------------------------------------------------------


class TestAccountSnapshotWithCanonical:
    def test_includes_metrics_when_canonical_present(self):
        store = _make_canonical_store()
        svc = ReadModelQueryService(canonical=store)
        env = asyncio.run(svc.get_account_snapshot("Acme", "US"))
        assert "metrics" in env.payload
        assert env.payload["metrics"]["campaign_count"] == 1
        assert env.payload["metrics"]["spend"] == 200.0
        assert env.payload["metrics"]["acos"] == 20.0
        assert "canonical_model" in env.provenance

    def test_no_metrics_when_no_canonical_data(self):
        store = CanonicalStore()
        svc = ReadModelQueryService(canonical=store)
        env = asyncio.run(svc.get_account_snapshot("Acme", "DE"))
        assert "metrics" not in env.payload


# ---------------------------------------------------------------------------
# Campaign Snapshot
# ---------------------------------------------------------------------------


class TestCampaignSnapshot:
    def test_returns_unavailable_without_canonical(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_campaign_snapshot("Acme", "US", "c-100"))
        assert isinstance(env, ContractEnvelope)
        assert env.payload["available"] is False
        assert env.uncertainty == "high"

    def test_returns_real_data_with_canonical(self):
        store = _make_canonical_store()
        svc = ReadModelQueryService(canonical=store)
        env = asyncio.run(svc.get_campaign_snapshot("Acme", "US", "c-100"))
        assert env.payload["available"] is True
        assert env.payload["campaign_name"] == "SP Brand"
        assert env.payload["spend"] == 200.0
        assert env.payload["acos"] == 20.0
        assert env.coverage_pct == 100.0
        assert env.uncertainty == "low"
        assert "canonical_model" in env.provenance

    def test_unknown_campaign_returns_unavailable(self):
        store = _make_canonical_store()
        svc = ReadModelQueryService(canonical=store)
        env = asyncio.run(svc.get_campaign_snapshot("Acme", "US", "c-unknown"))
        assert env.payload["available"] is False
        assert env.uncertainty == "high"


# ---------------------------------------------------------------------------
# Campaign List
# ---------------------------------------------------------------------------


class TestCampaignList:
    def test_returns_list_with_canonical(self):
        store = _make_canonical_store()
        svc = ReadModelQueryService(canonical=store)
        env = asyncio.run(svc.get_campaign_list("Acme", "US"))
        assert env.payload["available"] is True
        assert "summary" in env.payload

    def test_returns_unavailable_without_canonical(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_campaign_list("Acme", "US"))
        assert env.payload["available"] is False


# ---------------------------------------------------------------------------
# Envelope Contract Shape
# ---------------------------------------------------------------------------


class TestEnvelopeContract:
    def test_has_required_fields(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("Acme", "US"))
        d = asdict(env)
        for field in ("schema_version", "time_window", "coverage_pct",
                       "row_limit_applied", "uncertainty", "provenance"):
            assert field in d

    def test_provenance_is_native(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("Acme", "US"))
        assert any("platform_foundation" in p for p in env.provenance)

    def test_schema_version(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("Acme", "US"))
        assert env.schema_version == "1.0.0"

    def test_row_limit_not_applied(self):
        svc = ReadModelQueryService()
        env = asyncio.run(svc.get_account_snapshot("Acme", "US"))
        assert env.row_limit_applied is False


# ---------------------------------------------------------------------------
# Report Generator
# ---------------------------------------------------------------------------


class TestReportGenerator:
    def test_summary_returns_envelope(self):
        svc = ReportGeneratorService()
        env = asyncio.run(svc.generate_summary(client="Acme", marketplace="US"))
        assert isinstance(env, ContractEnvelope)
        assert env.schema_version == "1.0.0"
        assert env.payload["report_type"] == "account_overview"

    def test_summary_accepts_data(self):
        svc = ReportGeneratorService()
        env = asyncio.run(svc.generate_summary(
            client="Acme", marketplace="US",
            report_type="campaign_detail",
            data={"campaigns": 5},
        ))
        assert env.payload["report_type"] == "campaign_detail"
        assert env.payload["data"]["campaigns"] == 5

    def test_summary_provenance(self):
        svc = ReportGeneratorService()
        env = asyncio.run(svc.generate_summary(client="Acme", marketplace="US"))
        assert "read_models.report_generator" in env.provenance


class TestReportGeneratorWithCanonical:
    def test_summary_includes_real_metrics(self):
        store = _make_canonical_store()
        svc = ReportGeneratorService(canonical=store)
        env = asyncio.run(svc.generate_summary(client="Acme", marketplace="US"))
        assert env.payload["available"] is True
        assert env.payload["metrics"]["spend"] == 200.0
        assert env.payload["metrics"]["acos"] == 20.0
        assert env.coverage_pct == 100.0
        assert "canonical_model" in env.provenance

    def test_summary_text_generated(self):
        store = _make_canonical_store()
        svc = ReportGeneratorService(canonical=store)
        env = asyncio.run(svc.generate_summary(client="Acme", marketplace="US"))
        assert "summary" in env.payload
        assert "Acme" in env.payload["summary"]
        assert "ACoS" in env.payload["summary"]

    def test_summary_without_data_shows_unavailable(self):
        store = CanonicalStore()
        svc = ReportGeneratorService(canonical=store)
        env = asyncio.run(svc.generate_summary(client="Acme", marketplace="US"))
        assert env.payload["available"] is False
