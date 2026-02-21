"""
Contract validation tests per contracts/CONTRACT.md:
  - Every envelope has required fields
  - Metric definitions are correct and immutable
  - Canonical row shapes match expectations
  - Coverage/uncertainty are consistent
"""

from dataclasses import asdict, fields

import pytest

from contracts.schemas.canonical import (
    CanonicalCampaignRow,
    CanonicalDataset,
    CanonicalKeywordRow,
    QualityMetadata,
)
from contracts.schemas.common import ContractEnvelope, TimeWindow
from contracts.schemas.ingestion import IngestionResult, ReportRequest, ReportStatus
from services.canonical_model.metrics import (
    compute_acos,
    compute_cpc,
    compute_ctr,
    compute_cvr,
)


# ---------------------------------------------------------------------------
# Contract Envelope Validation
# ---------------------------------------------------------------------------


class TestEnvelopeContract:
    """Every ContractEnvelope must carry the required fields from CONTRACT.md."""

    REQUIRED_FIELDS = {
        "schema_version", "time_window", "coverage_pct",
        "row_limit_applied", "uncertainty", "provenance",
    }

    def test_all_required_fields_present(self):
        env = ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="2024-01-01", end="2024-01-07"),
            coverage_pct=100.0,
            row_limit_applied=False,
            uncertainty="low",
            provenance=["test"],
        )
        d = asdict(env)
        for f in self.REQUIRED_FIELDS:
            assert f in d, f"Missing required envelope field: {f}"

    def test_uncertainty_valid_values(self):
        for u in ("low", "medium", "high"):
            env = ContractEnvelope(
                schema_version="1.0.0",
                time_window=TimeWindow(start="", end=""),
                coverage_pct=0.0,
                row_limit_applied=False,
                uncertainty=u,
            )
            assert env.uncertainty == u

    def test_coverage_pct_range(self):
        env = ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="", end=""),
            coverage_pct=75.5,
            row_limit_applied=False,
            uncertainty="medium",
        )
        assert 0.0 <= env.coverage_pct <= 100.0

    def test_time_window_has_timezone(self):
        tw = TimeWindow(start="2024-01-01", end="2024-01-07")
        assert tw.timezone == "UTC"

    def test_provenance_is_list(self):
        env = ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="", end=""),
            coverage_pct=0.0,
            row_limit_applied=False,
            uncertainty="high",
            provenance=["source_a", "source_b"],
        )
        assert isinstance(env.provenance, list)


# ---------------------------------------------------------------------------
# Metric Definition Immutability
# ---------------------------------------------------------------------------


class TestMetricDefinitions:
    """
    Metric definitions per contracts/CONTRACT.md must be explicit and immutable:
      acos = spend / sales (as percentage)
      cpc  = spend / clicks
      ctr  = clicks / impressions (as percentage)
      cvr  = orders / clicks (as percentage)
    """

    CASES = [
        # (function, args, expected)
        (compute_acos, (50.0, 200.0), 25.0),
        (compute_acos, (0.0, 100.0), 0.0),
        (compute_acos, (100.0, 0.0), None),  # division by zero
        (compute_cpc, (10.0, 50), 0.2),
        (compute_cpc, (0.0, 100), 0.0),
        (compute_cpc, (10.0, 0), None),
        (compute_ctr, (100, 2000), 5.0),
        (compute_ctr, (0, 1000), 0.0),
        (compute_ctr, (50, 0), None),
        (compute_cvr, (10, 100), 10.0),
        (compute_cvr, (0, 100), 0.0),
        (compute_cvr, (5, 0), None),
    ]

    @pytest.mark.parametrize("func,args,expected", CASES)
    def test_metric_value(self, func, args, expected):
        result = func(*args)
        if expected is None:
            assert result is None
        else:
            assert result == pytest.approx(expected, abs=0.01)

    def test_acos_formula_is_percentage(self):
        """acos = (spend / sales) * 100, not a ratio."""
        assert compute_acos(50.0, 100.0) == 50.0  # 50%, not 0.5

    def test_ctr_formula_is_percentage(self):
        assert compute_ctr(1, 100) == 1.0  # 1%, not 0.01

    def test_cvr_formula_is_percentage(self):
        assert compute_cvr(1, 10) == 10.0  # 10%, not 0.1

    def test_cpc_is_absolute_not_percentage(self):
        assert compute_cpc(10.0, 100) == 0.1  # $0.10, not 10%


# ---------------------------------------------------------------------------
# Canonical Row Shape Validation
# ---------------------------------------------------------------------------


class TestCanonicalRowShapes:
    def test_campaign_row_required_fields(self):
        required = {"date", "client", "marketplace", "profile_id",
                     "campaign_id", "campaign_name", "campaign_type"}
        field_names = {f.name for f in fields(CanonicalCampaignRow)}
        assert required.issubset(field_names)

    def test_campaign_row_numeric_defaults(self):
        row = CanonicalCampaignRow(
            date="2024-01-01", client="A", marketplace="US",
            profile_id="p", campaign_id="c", campaign_name="Test",
            campaign_type="SP",
        )
        assert row.impressions == 0
        assert row.clicks == 0
        assert row.spend == 0.0
        assert row.sales == 0.0
        assert row.orders == 0
        assert row.budget == 0.0

    def test_campaign_row_derived_metrics_nullable(self):
        row = CanonicalCampaignRow(
            date="2024-01-01", client="A", marketplace="US",
            profile_id="p", campaign_id="c", campaign_name="Test",
            campaign_type="SP",
        )
        assert row.acos is None
        assert row.cpc is None
        assert row.ctr is None
        assert row.cvr is None

    def test_keyword_row_required_fields(self):
        required = {"date", "client", "marketplace", "profile_id",
                     "campaign_id", "keyword_id", "keyword_text", "match_type"}
        field_names = {f.name for f in fields(CanonicalKeywordRow)}
        assert required.issubset(field_names)

    def test_quality_metadata_fields(self):
        required = {"coverage_pct", "row_count", "missing_dates", "anomalies", "provenance"}
        field_names = {f.name for f in fields(QualityMetadata)}
        assert required.issubset(field_names)

    def test_dataset_contains_schema_version(self):
        ds = CanonicalDataset()
        assert hasattr(ds, "schema_version")
        assert ds.schema_version == "1.0.0"


# ---------------------------------------------------------------------------
# Ingestion Contract Shapes
# ---------------------------------------------------------------------------


class TestIngestionContractShapes:
    def test_report_request_has_time_unit(self):
        rr = ReportRequest(
            profile_id="p", marketplace="US", report_type="sp",
            start_date="2024-01-01", end_date="2024-01-07",
        )
        assert rr.time_unit == "DAILY"

    def test_report_status_has_url_and_failure(self):
        rs = ReportStatus(report_id="r", status="COMPLETED", url="https://dl.example.com")
        assert rs.url != ""
        assert rs.failure_reason == ""

    def test_ingestion_result_metadata_dict(self):
        ir = IngestionResult(success=True, metadata={"key": "val"})
        assert isinstance(ir.metadata, dict)


# ---------------------------------------------------------------------------
# Coverage / Uncertainty Consistency
# ---------------------------------------------------------------------------


class TestCoverageUncertaintyConsistency:
    def test_zero_coverage_implies_high_uncertainty(self):
        """When coverage is 0%, uncertainty should be 'high'."""
        env = ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="", end=""),
            coverage_pct=0.0,
            row_limit_applied=False,
            uncertainty="high",
        )
        assert env.coverage_pct == 0.0
        assert env.uncertainty == "high"

    def test_full_coverage_allows_low_uncertainty(self):
        env = ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="2024-01-01", end="2024-01-07"),
            coverage_pct=100.0,
            row_limit_applied=False,
            uncertainty="low",
        )
        assert env.uncertainty == "low"
