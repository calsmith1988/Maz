"""
Tests for the interfaces formatting layer:
  - Slack block formatter
  - API response formatter
  - CSV export formatter
"""

import csv
import io

import pytest

from contracts.schemas.approvals import ApprovalRecord
from contracts.schemas.common import ContractEnvelope, TimeWindow
from contracts.schemas.decision_output import DecisionOutput, RiskFlag
from contracts.schemas.recommendations import Recommendation
from contracts.schemas.canonical import CanonicalCampaignRow, CanonicalKeywordRow

from apps.interfaces.slack_formatter import (
    format_decision_output,
    format_approval,
    format_envelope,
    format_health_summary,
)
from apps.interfaces.api_formatter import paginated_list, error_envelope, success_envelope
from apps.interfaces.csv_formatter import campaigns_to_csv, keywords_to_csv, recommendations_to_csv


# ---------------------------------------------------------------------------
# Slack formatter
# ---------------------------------------------------------------------------


class TestSlackDecisionOutput:
    def test_has_summary_block(self):
        output = DecisionOutput(summary="Test summary", recommendations=[])
        blocks = format_decision_output(output)
        assert any("Test summary" in str(b) for b in blocks)

    def test_includes_recommendations(self):
        rec = Recommendation(
            recommendation_id="r-1", recommendation_type="budget_increase_candidate",
            reason_codes=["test"], evidence={"spend": 50}, expected_impact="growth",
            uncertainty="low",
        )
        output = DecisionOutput(summary="S", recommendations=[rec])
        blocks = format_decision_output(output)
        assert any("budget_increase_candidate" in str(b) for b in blocks)

    def test_includes_risk_flags(self):
        flag = RiskFlag(flag_id="f-1", severity="high", reason="Test risk")
        output = DecisionOutput(risk_flags=[flag], summary="")
        blocks = format_decision_output(output)
        assert any("Test risk" in str(b) for b in blocks)

    def test_limits_to_five_recs(self):
        recs = [
            Recommendation(
                recommendation_id=f"r-{i}", recommendation_type="hold",
                reason_codes=["test"], evidence={}, expected_impact="", uncertainty="low",
            )
            for i in range(10)
        ]
        output = DecisionOutput(recommendations=recs, summary="S")
        blocks = format_decision_output(output)
        rec_blocks = [b for b in blocks if "hold" in str(b.get("text", {}).get("text", ""))]
        assert len(rec_blocks) <= 5

    def test_empty_output(self):
        blocks = format_decision_output(DecisionOutput())
        assert isinstance(blocks, list)


class TestSlackApproval:
    def test_pending_has_buttons(self):
        record = ApprovalRecord(
            approval_id="apr-1", status="pending", action_type="budget_increase",
            description="Increase budget for Brand",
        )
        blocks = format_approval(record)
        actions = [b for b in blocks if b.get("type") == "actions"]
        assert len(actions) == 1
        assert len(actions[0]["elements"]) == 2

    def test_approved_no_buttons(self):
        record = ApprovalRecord(
            approval_id="apr-1", status="approved", action_type="budget_increase",
            description="Increase budget",
        )
        blocks = format_approval(record)
        actions = [b for b in blocks if b.get("type") == "actions"]
        assert len(actions) == 0

    def test_includes_description(self):
        record = ApprovalRecord(
            approval_id="apr-1", status="pending", action_type="test",
            description="My description",
        )
        blocks = format_approval(record)
        assert any("My description" in str(b) for b in blocks)


class TestSlackEnvelope:
    def test_envelope_formatting(self):
        env = ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="2024-01-01", end="2024-01-07"),
            coverage_pct=95.0, row_limit_applied=False, uncertainty="low",
            payload={"total_spend": 500.0, "campaigns": 5},
        )
        blocks = format_envelope(env)
        assert any("95" in str(b) for b in blocks)
        assert any("total_spend" in str(b) for b in blocks)

    def test_empty_payload(self):
        env = ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="", end=""),
            coverage_pct=0, row_limit_applied=False, uncertainty="high",
        )
        blocks = format_envelope(env)
        assert isinstance(blocks, list)


class TestSlackHealthSummary:
    def test_formatting(self):
        overview = {
            "clients": {"count": 2},
            "agents": {"native": 7, "total": 7},
            "canonical_data": {"campaigns": 100, "keywords": 500},
            "approvals": {"pending_count": 1},
            "scheduler": {"job_count": 3},
        }
        blocks = format_health_summary(overview)
        assert any("Clients: 2" in str(b) for b in blocks)
        assert any("100 campaigns" in str(b) for b in blocks)


# ---------------------------------------------------------------------------
# API formatter
# ---------------------------------------------------------------------------


class TestPaginatedList:
    def test_basic_pagination(self):
        items = list(range(100))
        result = paginated_list(items, offset=0, limit=10)
        assert result["items"] == list(range(10))
        assert result["pagination"]["total"] == 100
        assert result["pagination"]["has_more"] is True
        assert result["pagination"]["count"] == 10

    def test_offset(self):
        items = list(range(20))
        result = paginated_list(items, offset=15, limit=10)
        assert result["items"] == [15, 16, 17, 18, 19]
        assert result["pagination"]["has_more"] is False

    def test_custom_resource_name(self):
        result = paginated_list([1, 2], resource="campaigns")
        assert "campaigns" in result

    def test_empty_list(self):
        result = paginated_list([])
        assert result["items"] == []
        assert result["pagination"]["total"] == 0
        assert result["pagination"]["has_more"] is False

    def test_custom_total(self):
        result = paginated_list([1, 2, 3], total=100)
        assert result["pagination"]["total"] == 100
        assert result["pagination"]["has_more"] is True


class TestErrorEnvelope:
    def test_basic_error(self):
        result = error_envelope(404, "Not found")
        assert result["error"]["status"] == 404
        assert result["error"]["message"] == "Not found"

    def test_with_code_and_details(self):
        result = error_envelope(400, "Bad request", code="INVALID", details={"field": "name"})
        assert result["error"]["code"] == "INVALID"
        assert result["error"]["details"]["field"] == "name"


class TestSuccessEnvelope:
    def test_basic_success(self):
        result = success_envelope({"id": 1})
        assert result["status"] == "ok"
        assert result["data"]["id"] == 1


# ---------------------------------------------------------------------------
# CSV formatter
# ---------------------------------------------------------------------------


class TestCsvCampaigns:
    def test_campaign_csv(self):
        campaigns = [
            CanonicalCampaignRow(
                date="2024-01-01", client="X", marketplace="US", profile_id="p-1",
                campaign_id="c-1", campaign_name="Brand", campaign_type="SP",
                impressions=5000, clicks=200, spend=100.0, sales=500.0,
            ),
        ]
        csv_str = campaigns_to_csv(campaigns)
        assert "campaign_id" in csv_str
        assert "c-1" in csv_str
        reader = csv.DictReader(io.StringIO(csv_str))
        rows = list(reader)
        assert len(rows) == 1
        assert rows[0]["campaign_name"] == "Brand"

    def test_empty_campaigns(self):
        assert campaigns_to_csv([]) == ""

    def test_dict_input(self):
        rows = [{"id": "1", "name": "test"}]
        csv_str = campaigns_to_csv(rows)
        assert "id" in csv_str
        assert "test" in csv_str


class TestCsvKeywords:
    def test_keyword_csv(self):
        keywords = [
            CanonicalKeywordRow(
                date="2024-01-01", client="X", marketplace="US", profile_id="p-1",
                campaign_id="c-1", keyword_id="k-1", keyword_text="shoes",
                match_type="EXACT", impressions=1000, clicks=50,
            ),
        ]
        csv_str = keywords_to_csv(keywords)
        assert "keyword_id" in csv_str
        assert "shoes" in csv_str

    def test_empty_keywords(self):
        assert keywords_to_csv([]) == ""


class TestCsvRecommendations:
    def test_recommendation_csv(self):
        recs = [
            Recommendation(
                recommendation_id="r-1", recommendation_type="bid_decrease",
                reason_codes=["test"], evidence={"keyword_id": "k-1", "suggested_bid": 0.75},
                expected_impact="reduce_waste", uncertainty="low",
            ),
        ]
        csv_str = recommendations_to_csv(recs)
        assert "recommendation_id" in csv_str
        assert "bid_decrease" in csv_str
        assert "k-1" in csv_str
        assert "0.75" in csv_str

    def test_empty_recommendations(self):
        assert recommendations_to_csv([]) == ""

    def test_multiple_evidence_keys(self):
        recs = [
            Recommendation(
                recommendation_id="r-1", recommendation_type="t1",
                reason_codes=[], evidence={"a": 1, "b": 2}, expected_impact="", uncertainty="low",
            ),
            Recommendation(
                recommendation_id="r-2", recommendation_type="t2",
                reason_codes=[], evidence={"b": 3, "c": 4}, expected_impact="", uncertainty="low",
            ),
        ]
        csv_str = recommendations_to_csv(recs)
        reader = csv.DictReader(io.StringIO(csv_str))
        rows = list(reader)
        assert len(rows) == 2
        assert "a" in reader.fieldnames
        assert "b" in reader.fieldnames
        assert "c" in reader.fieldnames
