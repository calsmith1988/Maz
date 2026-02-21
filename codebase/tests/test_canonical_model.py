"""
Tests for the canonical model layer:
  - Metric computations (acos, cpc, ctr, cvr)
  - Campaign and keyword transforms
  - Quality metadata
  - Canonical store (ingest, query, aggregate)
  - Dataset assembly
"""

from dataclasses import asdict

import pytest

from contracts.schemas.canonical import (
    CanonicalCampaignRow,
    CanonicalDataset,
    CanonicalKeywordRow,
    QualityMetadata,
)
from services.canonical_model.metrics import (
    attach_derived_metrics,
    compute_acos,
    compute_cpc,
    compute_ctr,
    compute_cvr,
)
from services.canonical_model.store import CanonicalStore
from services.canonical_model.transform import (
    build_canonical_campaign_rows,
    build_canonical_keyword_rows,
    build_quality_metadata,
    transform_campaign_report,
)


# ---------------------------------------------------------------------------
# Metric Computations
# ---------------------------------------------------------------------------


class TestMetricComputations:
    def test_acos_normal(self):
        assert compute_acos(25.0, 100.0) == 25.0

    def test_acos_zero_sales(self):
        assert compute_acos(10.0, 0.0) is None

    def test_acos_zero_spend(self):
        assert compute_acos(0.0, 100.0) == 0.0

    def test_cpc_normal(self):
        assert compute_cpc(10.0, 100) == 0.1

    def test_cpc_zero_clicks(self):
        assert compute_cpc(10.0, 0) is None

    def test_ctr_normal(self):
        assert compute_ctr(50, 1000) == 5.0

    def test_ctr_zero_impressions(self):
        assert compute_ctr(50, 0) is None

    def test_cvr_normal(self):
        assert compute_cvr(10, 100) == 10.0

    def test_cvr_zero_clicks(self):
        assert compute_cvr(5, 0) is None

    def test_attach_derived_metrics(self):
        row = CanonicalCampaignRow(
            date="2024-01-01", client="A", marketplace="US",
            profile_id="p1", campaign_id="c1", campaign_name="SP",
            campaign_type="SP", impressions=1000, clicks=50,
            spend=25.0, sales=100.0, orders=10,
        )
        attach_derived_metrics(row)
        assert row.acos == 25.0
        assert row.cpc == 0.5
        assert row.ctr == 5.0
        assert row.cvr == 20.0


# ---------------------------------------------------------------------------
# Campaign Transform
# ---------------------------------------------------------------------------


RAW_CAMPAIGN_ROWS = [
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


class TestCampaignTransform:
    def test_basic_transform(self):
        rows = build_canonical_campaign_rows(
            RAW_CAMPAIGN_ROWS, client="TestCo", marketplace="US", profile_id="p-1",
        )
        assert len(rows) == 2
        assert rows[0].campaign_id == "c-100"
        assert rows[0].client == "TestCo"
        assert rows[0].marketplace == "US"
        assert rows[0].impressions == 5000

    def test_derived_metrics_attached(self):
        rows = build_canonical_campaign_rows(
            RAW_CAMPAIGN_ROWS, client="TestCo", marketplace="US", profile_id="p-1",
        )
        assert rows[0].acos == 20.0  # 100/500 * 100
        assert rows[0].cpc is not None
        assert rows[0].ctr is not None

    def test_empty_input(self):
        rows = build_canonical_campaign_rows(
            [], client="A", marketplace="US", profile_id="p",
        )
        assert rows == []

    def test_alternative_field_names(self):
        raw = [{"reportDate": "2024-01-01", "campaign_id": "c-1", "campaign_name": "Test",
                "cost": 50.0, "attributedSales14d": 200.0}]
        rows = build_canonical_campaign_rows(
            raw, client="A", marketplace="US", profile_id="p",
        )
        assert rows[0].date == "2024-01-01"
        assert rows[0].campaign_id == "c-1"
        assert rows[0].spend == 50.0
        assert rows[0].sales == 200.0

    def test_invalid_numeric_handled(self):
        raw = [{"date": "2024-01-01", "campaignId": "c-1", "clicks": "not_a_number"}]
        rows = build_canonical_campaign_rows(
            raw, client="A", marketplace="US", profile_id="p",
        )
        assert rows[0].clicks == 0


# ---------------------------------------------------------------------------
# Keyword Transform
# ---------------------------------------------------------------------------


class TestKeywordTransform:
    def test_basic_keyword_transform(self):
        raw = [{
            "date": "2024-01-01", "campaignId": "c-1", "keywordId": "k-1",
            "keywordText": "running shoes", "matchType": "EXACT",
            "impressions": 1000, "clicks": 50, "spend": 25.0, "sales": 100.0,
            "orders": 5, "bid": 1.5, "state": "enabled",
        }]
        rows = build_canonical_keyword_rows(
            raw, client="A", marketplace="US", profile_id="p",
        )
        assert len(rows) == 1
        assert rows[0].keyword_text == "running shoes"
        assert rows[0].match_type == "EXACT"
        assert rows[0].acos == 25.0

    def test_target_expression_field(self):
        raw = [{"date": "2024-01-01", "campaignId": "c-1", "targetId": "t-1",
                "targetingExpression": "asin=B01234"}]
        rows = build_canonical_keyword_rows(
            raw, client="A", marketplace="US", profile_id="p",
        )
        assert rows[0].keyword_id == "t-1"
        assert rows[0].keyword_text == "asin=B01234"


# ---------------------------------------------------------------------------
# Quality Metadata
# ---------------------------------------------------------------------------


class TestQualityMetadata:
    def test_full_coverage(self):
        rows = build_canonical_campaign_rows(
            RAW_CAMPAIGN_ROWS, client="A", marketplace="US", profile_id="p",
        )
        qm = build_quality_metadata(
            rows, expected_dates=["2024-01-01", "2024-01-02"],
        )
        assert qm.coverage_pct == 100.0
        assert qm.row_count == 2
        assert qm.missing_dates == []

    def test_partial_coverage(self):
        rows = build_canonical_campaign_rows(
            RAW_CAMPAIGN_ROWS[:1], client="A", marketplace="US", profile_id="p",
        )
        qm = build_quality_metadata(
            rows, expected_dates=["2024-01-01", "2024-01-02", "2024-01-03"],
        )
        assert qm.coverage_pct == pytest.approx(33.3, abs=0.1)
        assert "2024-01-02" in qm.missing_dates

    def test_empty_rows(self):
        qm = build_quality_metadata([])
        assert qm.coverage_pct == 0.0
        assert qm.row_count == 0

    def test_negative_spend_anomaly(self):
        row = CanonicalCampaignRow(
            date="2024-01-01", client="A", marketplace="US",
            profile_id="p", campaign_id="c-1", campaign_name="Bad",
            campaign_type="SP", spend=-5.0,
        )
        qm = build_quality_metadata([row])
        assert any("negative_spend" in a for a in qm.anomalies)

    def test_provenance(self):
        qm = build_quality_metadata([], provenance=["ingestion", "profile:123"])
        assert qm.provenance == ["ingestion", "profile:123"]


# ---------------------------------------------------------------------------
# Full Transform Pipeline
# ---------------------------------------------------------------------------


class TestTransformPipeline:
    def test_transform_campaign_report(self):
        ds = transform_campaign_report(
            RAW_CAMPAIGN_ROWS,
            client="TestCo", marketplace="US", profile_id="p-1",
            expected_dates=["2024-01-01", "2024-01-02"],
        )
        assert isinstance(ds, CanonicalDataset)
        assert len(ds.campaigns) == 2
        assert ds.quality.coverage_pct == 100.0
        assert ds.quality.row_count == 2
        assert ds.schema_version == "1.0.0"

    def test_transform_with_missing_dates(self):
        ds = transform_campaign_report(
            RAW_CAMPAIGN_ROWS,
            client="TestCo", marketplace="US", profile_id="p-1",
            expected_dates=["2024-01-01", "2024-01-02", "2024-01-03"],
        )
        assert ds.quality.coverage_pct == pytest.approx(66.7, abs=0.1)
        assert "2024-01-03" in ds.quality.missing_dates


# ---------------------------------------------------------------------------
# Canonical Store
# ---------------------------------------------------------------------------


class TestCanonicalStore:
    def _make_rows(self):
        return build_canonical_campaign_rows(
            RAW_CAMPAIGN_ROWS, client="TestCo", marketplace="US", profile_id="p-1",
        )

    def test_ingest_and_query(self):
        store = CanonicalStore()
        rows = self._make_rows()
        store.ingest_campaigns(rows)
        assert store.campaign_count == 2
        result = store.query_campaigns(client="TestCo")
        assert len(result) == 2

    def test_filter_by_marketplace(self):
        store = CanonicalStore()
        store.ingest_campaigns(self._make_rows())
        store.ingest_campaigns(build_canonical_campaign_rows(
            [{"date": "2024-01-01", "campaignId": "c-2", "campaignName": "DE Campaign"}],
            client="TestCo", marketplace="DE", profile_id="p-2",
        ))
        us = store.query_campaigns(marketplace="US")
        de = store.query_campaigns(marketplace="DE")
        assert len(us) == 2
        assert len(de) == 1

    def test_filter_by_date(self):
        store = CanonicalStore()
        store.ingest_campaigns(self._make_rows())
        result = store.query_campaigns(date_start="2024-01-02")
        assert len(result) == 1
        assert result[0].date == "2024-01-02"

    def test_aggregate_campaigns(self):
        store = CanonicalStore()
        store.ingest_campaigns(self._make_rows())
        agg = store.aggregate_campaigns(client="TestCo", marketplace="US")
        assert agg["found"] is True
        assert agg["campaign_count"] == 1  # same campaign_id
        assert agg["impressions"] == 9500
        assert agg["clicks"] == 380
        assert agg["spend"] == 190.0
        assert agg["sales"] == 950.0
        assert agg["acos"] == 20.0

    def test_aggregate_empty(self):
        store = CanonicalStore()
        agg = store.aggregate_campaigns(client="Nobody", marketplace="US")
        assert agg["found"] is False

    def test_aggregate_campaign_detail(self):
        store = CanonicalStore()
        store.ingest_campaigns(self._make_rows())
        detail = store.aggregate_campaign_detail(
            client="TestCo", marketplace="US", campaign_id="c-100",
        )
        assert detail["found"] is True
        assert detail["campaign_name"] == "SP Brand Exact"
        assert detail["days"] == 2
        assert detail["spend"] == 190.0
        assert detail["acos"] == 20.0

    def test_ingest_dataset(self):
        ds = transform_campaign_report(
            RAW_CAMPAIGN_ROWS, client="TestCo", marketplace="US", profile_id="p-1",
        )
        store = CanonicalStore()
        added = store.ingest(ds)
        assert added == 2
        assert store.campaign_count == 2

    def test_clear(self):
        store = CanonicalStore()
        store.ingest_campaigns(self._make_rows())
        store.clear()
        assert store.campaign_count == 0

    def test_limit(self):
        store = CanonicalStore()
        store.ingest_campaigns(self._make_rows())
        result = store.query_campaigns(limit=1)
        assert len(result) == 1


# ---------------------------------------------------------------------------
# Contract Shapes
# ---------------------------------------------------------------------------


class TestCanonicalContracts:
    def test_campaign_row_serializes(self):
        row = CanonicalCampaignRow(
            date="2024-01-01", client="A", marketplace="US",
            profile_id="p", campaign_id="c", campaign_name="Test",
            campaign_type="SP",
        )
        d = asdict(row)
        assert d["date"] == "2024-01-01"
        assert d["acos"] is None  # not yet computed

    def test_keyword_row_serializes(self):
        row = CanonicalKeywordRow(
            date="2024-01-01", client="A", marketplace="US",
            profile_id="p", campaign_id="c", keyword_id="k",
            keyword_text="test", match_type="EXACT",
        )
        d = asdict(row)
        assert d["match_type"] == "EXACT"

    def test_quality_metadata_serializes(self):
        qm = QualityMetadata(coverage_pct=85.5, row_count=42)
        d = asdict(qm)
        assert d["coverage_pct"] == 85.5
        assert d["missing_dates"] == []

    def test_dataset_serializes(self):
        ds = CanonicalDataset()
        d = asdict(ds)
        assert d["schema_version"] == "1.0.0"
        assert d["campaigns"] == []
