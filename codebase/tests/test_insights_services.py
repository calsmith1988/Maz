"""
Comprehensive tests for all native insights_and_decisions services:
  - CampaignAnalysisService
  - BidOptimizationService
  - KeywordOpportunityService
  - AccountAuditService
  - DecisionEngine (budget monitor — regression coverage)

All tests use canonical data types as input. No legacy dependencies.
"""

import asyncio
from dataclasses import asdict

import pytest

from contracts.schemas.canonical import CanonicalCampaignRow, CanonicalKeywordRow
from contracts.schemas.decision_output import DecisionOutput
from services.insights_and_decisions.campaign_analysis import CampaignAnalysisService
from services.insights_and_decisions.bid_optimization import BidOptimizationService
from services.insights_and_decisions.keyword_opportunity import KeywordOpportunityService
from services.insights_and_decisions.account_audit import AccountAuditService
from services.insights_and_decisions.decision_engine import DecisionEngine


# ---------------------------------------------------------------------------
# Shared test data builders
# ---------------------------------------------------------------------------


def _campaign(
    campaign_id="c-1", campaign_name="SP Brand", campaign_type="SP",
    impressions=5000, clicks=200, spend=100.0, sales=500.0, orders=25,
    budget=50.0, state="enabled", date="2024-01-01",
    client="TestCo", marketplace="US", profile_id="p-1",
) -> CanonicalCampaignRow:
    return CanonicalCampaignRow(
        date=date, client=client, marketplace=marketplace, profile_id=profile_id,
        campaign_id=campaign_id, campaign_name=campaign_name, campaign_type=campaign_type,
        impressions=impressions, clicks=clicks, spend=spend, sales=sales,
        orders=orders, budget=budget, state=state,
    )


def _keyword(
    keyword_id="k-1", keyword_text="running shoes", match_type="EXACT",
    campaign_id="c-1", impressions=1000, clicks=50, spend=25.0,
    sales=100.0, orders=5, bid=1.5, state="enabled", date="2024-01-01",
    client="TestCo", marketplace="US", profile_id="p-1",
) -> CanonicalKeywordRow:
    return CanonicalKeywordRow(
        date=date, client=client, marketplace=marketplace, profile_id=profile_id,
        campaign_id=campaign_id, keyword_id=keyword_id, keyword_text=keyword_text,
        match_type=match_type, impressions=impressions, clicks=clicks, spend=spend,
        sales=sales, orders=orders, bid=bid, state=state,
    )


# ===========================================================================
# CampaignAnalysisService
# ===========================================================================


class TestCampaignAnalysisEmpty:
    def test_empty_returns_high_uncertainty(self):
        svc = CampaignAnalysisService()
        out = asyncio.run(svc.analyze([]))
        assert isinstance(out, DecisionOutput)
        assert out.uncertainty == "high"
        assert "No campaign data" in out.summary


class TestCampaignAnalysisCategories:
    def test_winning_campaign(self):
        """ACoS well below target (< 80% of target)."""
        svc = CampaignAnalysisService()
        campaigns = [_campaign(spend=10.0, sales=100.0, clicks=50)]
        out = asyncio.run(svc.analyze(campaigns, acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "campaign_scale_candidate"
        assert out.recommendations[0].evidence["category"] == "winning"

    def test_healthy_campaign(self):
        """ACoS within range of target."""
        svc = CampaignAnalysisService()
        campaigns = [_campaign(spend=22.0, sales=100.0, clicks=50)]
        out = asyncio.run(svc.analyze(campaigns, acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "hold"
        assert out.recommendations[0].evidence["category"] == "healthy"

    def test_struggling_campaign(self):
        """ACoS well above target (> 130% of target)."""
        svc = CampaignAnalysisService()
        campaigns = [_campaign(spend=40.0, sales=100.0, clicks=50)]
        out = asyncio.run(svc.analyze(campaigns, acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "campaign_efficiency_review"
        assert out.recommendations[0].evidence["category"] == "struggling"
        assert len(out.change_candidates) == 1

    def test_stale_campaign(self):
        """Very low impressions."""
        svc = CampaignAnalysisService()
        campaigns = [_campaign(impressions=20, clicks=1, spend=0.5, sales=0)]
        out = asyncio.run(svc.analyze(campaigns, acos_target=25.0))
        assert out.recommendations[0].evidence["category"] == "stale"
        assert any("stale" in f.flag_id for f in out.risk_flags)

    def test_wasteful_campaign(self):
        """Spend with zero sales and sufficient clicks."""
        svc = CampaignAnalysisService()
        campaigns = [_campaign(spend=50.0, sales=0.0, clicks=30, impressions=500)]
        out = asyncio.run(svc.analyze(campaigns, acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "campaign_pause_candidate"
        assert any("wasteful" in f.flag_id for f in out.risk_flags)
        assert len(out.change_candidates) == 1

    def test_multi_campaign_summary(self):
        svc = CampaignAnalysisService()
        campaigns = [
            _campaign(campaign_id="c-1", spend=10, sales=100, clicks=50),  # winning
            _campaign(campaign_id="c-2", spend=23, sales=100, clicks=50),  # healthy
            _campaign(campaign_id="c-3", spend=40, sales=100, clicks=50),  # struggling
        ]
        out = asyncio.run(svc.analyze(campaigns, acos_target=25.0))
        assert len(out.recommendations) == 3
        assert "3 campaigns" in out.summary
        assert "1 winning" in out.summary
        assert "1 healthy" in out.summary
        assert "1 struggling" in out.summary

    def test_low_coverage_risk_flag(self):
        svc = CampaignAnalysisService()
        campaigns = [_campaign()]
        out = asyncio.run(svc.analyze(campaigns, coverage_pct=30.0))
        assert any("low_coverage" in f.flag_id for f in out.risk_flags)

    def test_budget_capped_detection(self):
        """Campaign that spent >= 99% of daily budget."""
        svc = CampaignAnalysisService()
        campaigns = [_campaign(spend=50.0, budget=50.0, sales=200.0, clicks=100)]
        out = asyncio.run(svc.analyze(campaigns, acos_target=25.0))
        assert any("budget_capped" in f.flag_id for f in out.risk_flags)

    def test_contract_shape(self):
        svc = CampaignAnalysisService()
        out = asyncio.run(svc.analyze([_campaign()], acos_target=25.0))
        d = asdict(out)
        assert "recommendations" in d
        assert "change_candidates" in d
        assert "risk_flags" in d
        assert "summary" in d
        rec = d["recommendations"][0]
        assert "recommendation_id" in rec
        assert "reason_codes" in rec
        assert "evidence" in rec
        assert "expected_impact" in rec


# ===========================================================================
# BidOptimizationService
# ===========================================================================


class TestBidOptimizationEmpty:
    def test_empty_returns_high_uncertainty(self):
        svc = BidOptimizationService()
        out = asyncio.run(svc.analyze([]))
        assert out.uncertainty == "high"
        assert "No keyword data" in out.summary


class TestBidOptimizationLogic:
    def test_bid_decrease_high_acos(self):
        """ACoS above target -> suggest bid decrease."""
        svc = BidOptimizationService()
        kw = _keyword(spend=50.0, sales=100.0, clicks=50, bid=1.0)  # ACoS 50%
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        rec = out.recommendations[0]
        assert rec.recommendation_type == "bid_decrease"
        assert rec.evidence["suggested_bid"] < rec.evidence["current_bid"]
        assert len(out.change_candidates) == 1

    def test_bid_increase_low_acos(self):
        """ACoS below target -> suggest bid increase."""
        svc = BidOptimizationService()
        kw = _keyword(spend=5.0, sales=100.0, clicks=50, bid=0.10)  # ACoS 5%
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        rec = out.recommendations[0]
        assert rec.recommendation_type == "bid_increase"
        assert rec.evidence["suggested_bid"] > rec.evidence["current_bid"]

    def test_hold_within_range(self):
        """ACoS close to target -> hold."""
        svc = BidOptimizationService()
        kw = _keyword(spend=25.0, sales=100.0, clicks=50, bid=0.50)  # ACoS 25%
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "hold"

    def test_low_volume_hold(self):
        """Low click volume -> hold with high uncertainty."""
        svc = BidOptimizationService()
        kw = _keyword(clicks=3, spend=3.0, sales=10.0)
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "hold"
        assert "insufficient_click_volume" in out.recommendations[0].reason_codes

    def test_bid_clamping_max_change(self):
        """Suggested bid should not exceed ±30% of current."""
        svc = BidOptimizationService()
        kw = _keyword(spend=5.0, sales=500.0, clicks=50, bid=1.0)  # ACoS 1%
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        rec = out.recommendations[0]
        assert rec.evidence["suggested_bid"] <= 1.0 * 1.30 + 0.001

    def test_spend_no_conversion_flag(self):
        """Keywords spending with no conversions get flagged."""
        svc = BidOptimizationService()
        kw = _keyword(spend=15.0, sales=0.0, orders=0, clicks=5)
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        assert any("spend_no_conversion" in f.flag_id for f in out.risk_flags)

    def test_multi_keyword_summary(self):
        svc = BidOptimizationService()
        keywords = [
            _keyword(keyword_id="k-1", spend=50.0, sales=100.0, clicks=50, bid=1.0),  # decrease
            _keyword(keyword_id="k-2", spend=5.0, sales=100.0, clicks=50, bid=0.10),  # increase
            _keyword(keyword_id="k-3", spend=25.0, sales=100.0, clicks=50, bid=0.50),  # hold
        ]
        out = asyncio.run(svc.analyze(keywords, acos_target=25.0))
        assert len(out.recommendations) == 3
        assert "3 keywords" in out.summary

    def test_zero_sales_hold(self):
        """Keywords with zero sales but sufficient clicks get hold with insufficient_metrics."""
        svc = BidOptimizationService()
        kw = _keyword(spend=0.0, sales=0.0, clicks=20, bid=0.5)
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "hold"

    def test_contract_shape(self):
        svc = BidOptimizationService()
        out = asyncio.run(svc.analyze([_keyword()], acos_target=25.0))
        rec = out.recommendations[0]
        assert "keyword_id" in rec.evidence
        assert "keyword_text" in rec.evidence
        assert "schema_version" in rec.metadata


# ===========================================================================
# KeywordOpportunityService
# ===========================================================================


class TestKeywordOpportunityEmpty:
    def test_empty_returns_high_uncertainty(self):
        svc = KeywordOpportunityService()
        out = asyncio.run(svc.analyze([]))
        assert out.uncertainty == "high"
        assert "No keyword data" in out.summary


class TestKeywordOpportunityLogic:
    def test_promotion_candidate(self):
        """Broad match with ACoS well below target -> promote to exact."""
        svc = KeywordOpportunityService()
        kw = _keyword(match_type="BROAD", spend=10.0, sales=100.0, clicks=20)  # ACoS 10%
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        rec = out.change_candidates[0]
        assert rec.recommendation_type == "keyword_promotion"
        assert rec.evidence["current_match_type"] == "BROAD"
        assert rec.evidence["suggested_match_type"] == "EXACT"

    def test_exact_match_not_promoted(self):
        """Exact match keywords should never be promotion candidates."""
        svc = KeywordOpportunityService()
        kw = _keyword(match_type="EXACT", spend=10.0, sales=100.0, clicks=20)
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        assert all(r.recommendation_type != "keyword_promotion" for r in out.recommendations)

    def test_negative_keyword_candidate(self):
        """High spend, poor conversions -> negative keyword."""
        svc = KeywordOpportunityService()
        kw = _keyword(spend=50.0, sales=0.0, orders=0, clicks=20)
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        neg = [r for r in out.change_candidates if r.recommendation_type == "negative_keyword"]
        assert len(neg) == 1
        assert any("wasteful_keyword" in f.flag_id for f in out.risk_flags)

    def test_negative_high_acos(self):
        """ACoS > 2x target with sufficient spend -> negative."""
        svc = KeywordOpportunityService()
        kw = _keyword(spend=30.0, sales=20.0, clicks=15)  # ACoS 150%
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        neg = [r for r in out.change_candidates if r.recommendation_type == "negative_keyword"]
        assert len(neg) == 1

    def test_low_volume_hold(self):
        svc = KeywordOpportunityService()
        kw = _keyword(clicks=2)
        out = asyncio.run(svc.analyze([kw], acos_target=25.0))
        assert out.recommendations[0].recommendation_type == "hold"
        assert "insufficient_data" in out.recommendations[0].reason_codes

    def test_duplicate_detection(self):
        """Same keyword text in same campaign with different match types."""
        svc = KeywordOpportunityService()
        keywords = [
            _keyword(keyword_id="k-1", keyword_text="running shoes", match_type="EXACT",
                     clicks=20, spend=10, sales=40),
            _keyword(keyword_id="k-2", keyword_text="running shoes", match_type="BROAD",
                     clicks=20, spend=10, sales=40),
        ]
        out = asyncio.run(svc.analyze(keywords, acos_target=25.0))
        dup_flags = [f for f in out.risk_flags if "dup:" in f.flag_id]
        assert len(dup_flags) == 1
        assert "EXACT" in dup_flags[0].evidence["match_types"]
        assert "BROAD" in dup_flags[0].evidence["match_types"]

    def test_change_candidates_sorted_by_spend(self):
        """Change candidates should be sorted by spend descending."""
        svc = KeywordOpportunityService()
        keywords = [
            _keyword(keyword_id="k-1", spend=20.0, sales=0.0, clicks=15),  # negative
            _keyword(keyword_id="k-2", spend=50.0, sales=0.0, clicks=15),  # negative, higher spend
        ]
        out = asyncio.run(svc.analyze(keywords, acos_target=25.0))
        assert out.change_candidates[0].evidence["spend"] >= out.change_candidates[1].evidence["spend"]

    def test_contract_shape(self):
        svc = KeywordOpportunityService()
        out = asyncio.run(svc.analyze([_keyword(clicks=20, spend=10, sales=100, match_type="BROAD")]))
        rec = out.recommendations[0]
        assert "keyword_id" in rec.evidence
        assert "analysis_type" in rec.metadata


# ===========================================================================
# AccountAuditService
# ===========================================================================


class TestAccountAuditEmpty:
    def test_empty_returns_high_uncertainty(self):
        svc = AccountAuditService()
        out = asyncio.run(svc.audit([]))
        assert out.uncertainty == "high"
        assert "No campaign data" in out.summary


class TestAccountAuditLogic:
    def test_healthy_account(self):
        svc = AccountAuditService()
        campaigns = [
            _campaign(campaign_id="c-1", spend=20, sales=100, clicks=50, budget=30),
            _campaign(campaign_id="c-2", spend=15, sales=80, clicks=40, budget=25),
        ]
        out = asyncio.run(svc.audit(campaigns, acos_target=25.0))
        rec = out.recommendations[0]
        assert rec.recommendation_type == "account_audit_complete"
        assert rec.evidence["health_score"] >= 50

    def test_health_score_range(self):
        """Health score should be 0-100."""
        svc = AccountAuditService()
        out = asyncio.run(svc.audit([_campaign()], acos_target=25.0))
        score = out.recommendations[0].evidence["health_score"]
        assert 0 <= score <= 100

    def test_high_budget_utilization_flag(self):
        """Total spend near total budget -> flagged."""
        svc = AccountAuditService()
        campaigns = [_campaign(spend=49.5, budget=50.0, sales=200, clicks=100)]
        out = asyncio.run(svc.audit(campaigns, acos_target=25.0))
        util_flags = [f for f in out.risk_flags if "budget_utilization" in f.flag_id]
        assert any("high" in f.flag_id for f in util_flags)

    def test_spend_concentration_flag(self):
        """One campaign dominates spend -> concentration risk."""
        svc = AccountAuditService()
        campaigns = [
            _campaign(campaign_id="c-1", spend=90, sales=300, clicks=100, budget=100),
            _campaign(campaign_id="c-2", spend=10, sales=50, clicks=20, budget=20),
        ]
        out = asyncio.run(svc.audit(campaigns, acos_target=25.0))
        conc_flags = [f for f in out.risk_flags if "concentration" in f.flag_id]
        assert len(conc_flags) == 1
        assert conc_flags[0].severity == "high"

    def test_daily_spend_alert(self):
        svc = AccountAuditService()
        campaigns = [_campaign(spend=600, sales=2000, clicks=500, budget=700)]
        out = asyncio.run(svc.audit(campaigns, daily_budget_alert_threshold=500.0))
        alert_flags = [f for f in out.risk_flags if "daily_spend_alert" in f.flag_id]
        assert len(alert_flags) == 1

    def test_stale_campaign_flag(self):
        svc = AccountAuditService()
        campaigns = [
            _campaign(campaign_id="c-1", impressions=5000, clicks=200, spend=100, sales=500),
            _campaign(campaign_id="c-2", impressions=20, clicks=1, spend=0.5, sales=0),
        ]
        out = asyncio.run(svc.audit(campaigns, acos_target=25.0))
        stale_flags = [f for f in out.risk_flags if "stale" in f.flag_id]
        assert len(stale_flags) == 1

    def test_efficiency_breakdown(self):
        svc = AccountAuditService()
        campaigns = [_campaign(spend=20, sales=100, clicks=50)]  # ACoS 20%, below 25% target
        out = asyncio.run(svc.audit(campaigns, acos_target=25.0))
        ev = out.recommendations[0].evidence
        assert ev["efficient_spend_pct"] == 100.0  # all spend is efficient

    def test_wasteful_efficiency(self):
        svc = AccountAuditService()
        campaigns = [_campaign(spend=50, sales=0, clicks=30, impressions=500)]
        out = asyncio.run(svc.audit(campaigns, acos_target=25.0))
        ev = out.recommendations[0].evidence
        assert ev["wasteful_spend_pct"] == 100.0

    def test_audit_includes_states_summary(self):
        svc = AccountAuditService()
        campaigns = [
            _campaign(campaign_id="c-1", state="enabled"),
            _campaign(campaign_id="c-2", state="paused"),
        ]
        out = asyncio.run(svc.audit(campaigns))
        states = out.recommendations[0].evidence["states"]
        assert states["enabled"] == 1
        assert states["paused"] == 1

    def test_no_change_candidates(self):
        """Account audit should never produce change_candidates (informational only)."""
        svc = AccountAuditService()
        out = asyncio.run(svc.audit([_campaign()]))
        assert out.change_candidates == []

    def test_low_coverage_flag(self):
        svc = AccountAuditService()
        out = asyncio.run(svc.audit([_campaign()], coverage_pct=30.0))
        assert any("low_coverage" in f.flag_id for f in out.risk_flags)

    def test_contract_shape(self):
        svc = AccountAuditService()
        out = asyncio.run(svc.audit([_campaign()]))
        d = asdict(out)
        assert "summary" in d
        rec = d["recommendations"][0]
        assert "health_score" in rec["evidence"]
        assert "overall_acos" in rec["evidence"]
        assert "campaign_count" in rec["evidence"]


# ===========================================================================
# DecisionEngine (budget monitor) — regression coverage
# ===========================================================================


class TestDecisionEngineRegression:
    """
    Regression tests ensuring native DecisionEngine matches expected legacy
    budget_monitor outcomes for representative scenarios.
    """

    def test_profitable_exhausted_increase(self):
        engine = DecisionEngine()
        out = asyncio.run(engine.evaluate({
            "client": "Acme", "marketplace": "US", "campaign": "SP Brand",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42,
            "acos_target": 25,
        }))
        rec = out.recommendations[0]
        assert rec.recommendation_type == "budget_increase_candidate"
        assert rec.evidence["suggested_budget"] > 50
        assert "budget_exhausted" in rec.reason_codes

    def test_high_acos_hold_or_reduce(self):
        engine = DecisionEngine()
        out = asyncio.run(engine.evaluate({
            "client": "Acme", "marketplace": "US", "campaign": "SP Generic",
            "current_budget": 100, "spend": 80, "sales": 100, "clicks": 50,
            "acos_target": 25,
        }))
        assert out.recommendations[0].recommendation_type == "budget_hold_or_reduce_candidate"

    def test_low_volume_hold(self):
        engine = DecisionEngine()
        out = asyncio.run(engine.evaluate({
            "client": "Acme", "marketplace": "DE", "campaign": "SP EU",
            "current_budget": 20, "spend": 5, "sales": 10, "clicks": 3,
        }))
        assert out.recommendations[0].uncertainty == "high"
        assert "insufficient_click_volume" in out.recommendations[0].reason_codes

    def test_healthy_hold(self):
        engine = DecisionEngine()
        out = asyncio.run(engine.evaluate({
            "client": "Acme", "marketplace": "US", "campaign": "SP Core",
            "current_budget": 100, "spend": 60, "sales": 300, "clicks": 80,
        }))
        assert out.recommendations[0].recommendation_type == "hold"
        assert "within_expected_range" in out.recommendations[0].reason_codes

    def test_coverage_gating(self):
        engine = DecisionEngine()
        out = asyncio.run(engine.evaluate(
            {"client": "X", "marketplace": "US", "campaign": "C",
             "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42},
            coverage_pct=20.0,
        ))
        assert out.recommendations[0].recommendation_type == "hold"
        assert any(f.severity == "high" for f in out.risk_flags)

    def test_output_shape(self):
        engine = DecisionEngine()
        out = asyncio.run(engine.evaluate({
            "client": "A", "marketplace": "US", "campaign": "C",
            "current_budget": 50, "spend": 50, "sales": 300, "clicks": 42,
        }))
        assert isinstance(out, DecisionOutput)
        assert len(out.recommendations) == 1
        assert isinstance(out.summary, str) and len(out.summary) > 0
        rec = out.recommendations[0]
        assert rec.recommendation_id != ""
        assert isinstance(rec.reason_codes, list)
        assert isinstance(rec.evidence, dict)
        assert "schema_version" in rec.metadata


# ===========================================================================
# Cross-service: all insight types share contract shape
# ===========================================================================


class TestInsightsContractConsistency:
    """Every insight service returns DecisionOutput with the same structure."""

    ALL_SERVICES = [
        ("campaign_analysis", CampaignAnalysisService, "analyze",
         {"campaigns": [_campaign()], "acos_target": 25.0}),
        ("bid_optimization", BidOptimizationService, "analyze",
         {"keywords": [_keyword()], "acos_target": 25.0}),
        ("keyword_opportunity", KeywordOpportunityService, "analyze",
         {"keywords": [_keyword(clicks=20, spend=10, sales=100, match_type="BROAD")], "acos_target": 25.0}),
        ("account_audit", AccountAuditService, "audit",
         {"campaigns": [_campaign()], "acos_target": 25.0}),
    ]

    @pytest.mark.parametrize("name,svc_cls,method,kwargs", ALL_SERVICES)
    def test_returns_decision_output(self, name, svc_cls, method, kwargs):
        svc = svc_cls()
        out = asyncio.run(getattr(svc, method)(**kwargs))
        assert isinstance(out, DecisionOutput), f"{name} should return DecisionOutput"

    @pytest.mark.parametrize("name,svc_cls,method,kwargs", ALL_SERVICES)
    def test_has_recommendations(self, name, svc_cls, method, kwargs):
        svc = svc_cls()
        out = asyncio.run(getattr(svc, method)(**kwargs))
        assert isinstance(out.recommendations, list), f"{name} recommendations should be list"
        assert len(out.recommendations) > 0, f"{name} should produce at least one recommendation"

    @pytest.mark.parametrize("name,svc_cls,method,kwargs", ALL_SERVICES)
    def test_has_summary(self, name, svc_cls, method, kwargs):
        svc = svc_cls()
        out = asyncio.run(getattr(svc, method)(**kwargs))
        assert isinstance(out.summary, str) and len(out.summary) > 0, f"{name} should have summary"

    @pytest.mark.parametrize("name,svc_cls,method,kwargs", ALL_SERVICES)
    def test_recommendation_has_required_fields(self, name, svc_cls, method, kwargs):
        svc = svc_cls()
        out = asyncio.run(getattr(svc, method)(**kwargs))
        for rec in out.recommendations:
            assert rec.recommendation_id != ""
            assert rec.recommendation_type != ""
            assert isinstance(rec.reason_codes, list) and len(rec.reason_codes) > 0
            assert isinstance(rec.evidence, dict)
            assert rec.expected_impact != ""
