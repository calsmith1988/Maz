"""
Tests for the complete budget-cycle workflow path:
  read model -> decision -> policy -> approval -> execution dispatch

These tests exercise native bucket code without legacy dependencies.
"""

import asyncio
from dataclasses import asdict

import pytest

from contracts.schemas.approvals import ApprovalRecord
from contracts.schemas.decision_output import DecisionOutput, RiskFlag
from contracts.schemas.execution import ExecutionResult
from contracts.schemas.policy import PolicyResult
from contracts.schemas.recommendations import Recommendation
from contracts.schemas.workflow import BudgetCycleResult, WorkflowStep
from services.insights_and_decisions.decision_engine import DecisionEngine
from services.policy_and_execution.approval_service import ApprovalService
from services.policy_and_execution.policy_engine import PolicyEngine


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

PROFITABLE_EXHAUSTED = {
    "client": "TestClient",
    "marketplace": "US",
    "campaign": "SP - Brand - Exact",
    "current_budget": 50.0,
    "spend": 50.0,
    "sales": 300.0,
    "clicks": 42,
    "acos_target": 25.0,
}

HIGH_ACOS = {
    "client": "TestClient",
    "marketplace": "US",
    "campaign": "SP - Generic - Broad",
    "current_budget": 100.0,
    "spend": 80.0,
    "sales": 100.0,
    "clicks": 50,
    "acos_target": 25.0,
}

LOW_VOLUME = {
    "client": "TestClient",
    "marketplace": "DE",
    "campaign": "SP - EU Launch",
    "current_budget": 20.0,
    "spend": 5.0,
    "sales": 10.0,
    "clicks": 3,
    "acos_target": 30.0,
}

HEALTHY_CAMPAIGN = {
    "client": "TestClient",
    "marketplace": "US",
    "campaign": "SP - Core",
    "current_budget": 100.0,
    "spend": 60.0,
    "sales": 300.0,
    "clicks": 80,
    "acos_target": 25.0,
}


# ---------------------------------------------------------------------------
# Decision Engine
# ---------------------------------------------------------------------------

class TestDecisionEngine:
    def test_profitable_exhausted_recommends_budget_increase(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(PROFITABLE_EXHAUSTED))
        assert isinstance(output, DecisionOutput)
        assert len(output.recommendations) == 1
        rec = output.recommendations[0]
        assert rec.recommendation_type == "budget_increase_candidate"
        assert "budget_exhausted" in rec.reason_codes
        assert "acos_at_or_below_target" in rec.reason_codes
        assert rec.evidence["suggested_budget"] > rec.evidence["current_budget"]
        assert rec.uncertainty == "low"

    def test_high_acos_recommends_hold_or_reduce(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(HIGH_ACOS))
        assert output.recommendations[0].recommendation_type == "budget_hold_or_reduce_candidate"
        assert "acos_above_target" in output.recommendations[0].reason_codes

    def test_low_volume_flags_high_uncertainty(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(LOW_VOLUME))
        assert output.recommendations[0].uncertainty == "high"
        assert "insufficient_click_volume" in output.recommendations[0].reason_codes

    def test_healthy_campaign_holds(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(HEALTHY_CAMPAIGN))
        assert output.recommendations[0].recommendation_type == "hold"
        assert "within_expected_range" in output.recommendations[0].reason_codes

    def test_recommendation_has_contract_fields(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(PROFITABLE_EXHAUSTED))
        rec = output.recommendations[0]
        assert rec.recommendation_id != ""
        assert rec.expected_impact != ""
        assert isinstance(rec.evidence, dict)
        assert "schema_version" in rec.metadata

    def test_output_has_change_candidates(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(PROFITABLE_EXHAUSTED))
        assert len(output.change_candidates) == 1
        assert output.change_candidates[0].recommendation_type == "budget_increase_candidate"

    def test_hold_has_no_change_candidates(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(HEALTHY_CAMPAIGN))
        assert output.change_candidates == []

    def test_output_has_summary(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(PROFITABLE_EXHAUSTED))
        assert len(output.summary) > 0
        assert "SP - Brand - Exact" in output.summary

    def test_low_volume_risk_flag(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(LOW_VOLUME))
        assert len(output.risk_flags) == 1
        assert output.risk_flags[0].severity == "medium"
        assert "volume" in output.risk_flags[0].reason.lower()

    def test_coverage_gating_holds_on_low_coverage(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(PROFITABLE_EXHAUSTED, coverage_pct=30.0))
        assert output.recommendations[0].recommendation_type == "hold"
        assert "insufficient_data_coverage" in output.recommendations[0].reason_codes
        assert output.uncertainty == "high"
        assert len(output.risk_flags) == 1
        assert output.risk_flags[0].severity == "high"

    def test_full_coverage_passes(self):
        engine = DecisionEngine()
        output = asyncio.run(engine.evaluate(PROFITABLE_EXHAUSTED, coverage_pct=100.0))
        assert output.recommendations[0].recommendation_type == "budget_increase_candidate"
        assert output.risk_flags == []


# ---------------------------------------------------------------------------
# Policy Engine
# ---------------------------------------------------------------------------

class TestPolicyEngine:
    def test_budget_increase_requires_approval(self):
        pe = PolicyEngine()
        result = pe.evaluate_recommendation({"recommendation_type": "budget_increase_candidate"})
        assert isinstance(result, PolicyResult)
        assert result.allowed is True
        assert result.needs_approval is True
        assert result.blocked is False

    def test_budget_reduce_requires_approval(self):
        pe = PolicyEngine()
        result = pe.evaluate_recommendation({"recommendation_type": "budget_hold_or_reduce_candidate"})
        assert result.needs_approval is True

    def test_hold_does_not_require_approval(self):
        pe = PolicyEngine()
        result = pe.evaluate_recommendation({"recommendation_type": "hold"})
        assert result.needs_approval is False
        assert result.allowed is True

    def test_pre_execution_blocks_missing_payload(self):
        pe = PolicyEngine()
        result = pe.evaluate_execution({"action_type": "budget_increase"})
        assert result.blocked is True
        assert "missing_execution_payload" in result.reason_codes

    def test_pre_execution_blocks_missing_action_type(self):
        pe = PolicyEngine()
        result = pe.evaluate_execution({"execution": {"method": "PUT"}})
        assert result.blocked is True
        assert "missing_action_type" in result.reason_codes

    def test_pre_execution_allows_valid_action(self):
        pe = PolicyEngine()
        result = pe.evaluate_execution({
            "action_type": "budget_increase",
            "execution": {"method": "PUT", "endpoint": "/v2/sp/campaigns"},
        })
        assert result.allowed is True
        assert result.blocked is False


# ---------------------------------------------------------------------------
# Approval Service
# ---------------------------------------------------------------------------

class TestApprovalService:
    def test_create_and_retrieve(self):
        svc = ApprovalService()
        record = svc.create(
            action_type="budget_increase_candidate",
            description="Test increase",
            details={"budget": 60},
            recommendation_id="test:US:Campaign:budget",
        )
        assert record.status == "pending"
        assert record.approval_id.startswith("apr-")
        assert svc.get(record.approval_id) is record

    def test_resolve_approved(self):
        svc = ApprovalService()
        record = svc.create(action_type="test", description="d", details={})
        resolved = svc.resolve(approval_id=record.approval_id, approved=True, resolved_by="tester")
        assert resolved.status == "approved"
        assert resolved.resolved_by == "tester"
        assert resolved.resolved_at != ""

    def test_resolve_rejected(self):
        svc = ApprovalService()
        record = svc.create(action_type="test", description="d", details={})
        resolved = svc.resolve(approval_id=record.approval_id, approved=False)
        assert resolved.status == "rejected"

    def test_double_resolve_raises(self):
        svc = ApprovalService()
        record = svc.create(action_type="test", description="d", details={})
        svc.resolve(approval_id=record.approval_id, approved=True)
        with pytest.raises(ValueError, match="already resolved"):
            svc.resolve(approval_id=record.approval_id, approved=False)

    def test_resolve_unknown_raises(self):
        svc = ApprovalService()
        with pytest.raises(KeyError, match="not found"):
            svc.resolve(approval_id="apr-nonexistent", approved=True)

    def test_list_pending(self):
        svc = ApprovalService()
        svc.create(action_type="a", description="1", details={})
        svc.create(action_type="b", description="2", details={})
        r3 = svc.create(action_type="c", description="3", details={})
        svc.resolve(approval_id=r3.approval_id, approved=True)
        pending = svc.list_pending()
        assert len(pending) == 2
        assert all(p.status == "pending" for p in pending)


# ---------------------------------------------------------------------------
# End-to-End Workflow (unit-level, no HTTP)
# ---------------------------------------------------------------------------

class TestBudgetCycleEndToEnd:
    def test_profitable_exhausted_creates_approval(self):
        decision_engine = DecisionEngine()
        policy_engine = PolicyEngine()
        approval_service = ApprovalService()

        output = asyncio.run(decision_engine.evaluate(PROFITABLE_EXHAUSTED))
        rec = output.recommendations[0]
        assert rec.recommendation_type == "budget_increase_candidate"

        policy = policy_engine.evaluate_recommendation(asdict(rec))
        assert policy.needs_approval is True

        approval = approval_service.create(
            action_type=rec.recommendation_type,
            description=f"Budget increase for {rec.evidence['campaign']}",
            details={"recommendation": asdict(rec), "profile_id": "123", "marketplace": "US"},
            recommendation_id=rec.recommendation_id,
        )
        assert approval.status == "pending"

    def test_hold_recommendation_skips_approval(self):
        decision_engine = DecisionEngine()
        policy_engine = PolicyEngine()

        output = asyncio.run(decision_engine.evaluate(HEALTHY_CAMPAIGN))
        rec = output.recommendations[0]
        assert rec.recommendation_type == "hold"

        policy = policy_engine.evaluate_recommendation(asdict(rec))
        assert policy.needs_approval is False
        assert policy.allowed is True

    def test_approval_resolve_builds_execution_action(self):
        from services.policy_and_execution.account_operator_service import AccountOperatorService

        approval_service = ApprovalService()
        policy_engine = PolicyEngine()
        operator_service = AccountOperatorService()

        rec_data = {
            "recommendation_id": "Test:US:Campaign:budget",
            "recommendation_type": "budget_increase_candidate",
            "reason_codes": ["budget_exhausted"],
            "evidence": {
                "campaign": "Test Campaign",
                "marketplace": "US",
                "current_budget": 50.0,
                "suggested_budget": 60.0,
            },
            "expected_impact": "capture_additional_profitable_volume",
            "uncertainty": "low",
            "metadata": {},
        }

        approval = approval_service.create(
            action_type="budget_increase_candidate",
            description="Test",
            details={"recommendation": rec_data, "profile_id": "prof-123", "marketplace": "US"},
        )
        resolved = approval_service.resolve(approval_id=approval.approval_id, approved=True)
        assert resolved.status == "approved"

        action = operator_service.build_execution_payload(
            action_type="budget_increase",
            profile_id="prof-123",
            marketplace="US",
            parameters={
                "campaign": "Test Campaign",
                "budget": 60.0,
                "previous_budget": 50.0,
            },
        )
        assert action["action_type"] == "budget_increase"
        assert action["execution"]["profile_id"] == "prof-123"
        assert action["execution"]["body"]["budget"] == 60.0
        assert action["execution"]["body"]["previous_budget"] == 50.0

        pre_exec = policy_engine.evaluate_execution(action)
        assert pre_exec.allowed is True

    def test_high_acos_creates_review_approval(self):
        decision_engine = DecisionEngine()
        policy_engine = PolicyEngine()
        approval_service = ApprovalService()

        output = asyncio.run(decision_engine.evaluate(HIGH_ACOS))
        rec = output.recommendations[0]
        assert rec.recommendation_type == "budget_hold_or_reduce_candidate"

        policy = policy_engine.evaluate_recommendation(asdict(rec))
        assert policy.needs_approval is True

        approval = approval_service.create(
            action_type=rec.recommendation_type,
            description=f"Review budget for {rec.evidence['campaign']}",
            details={"recommendation": asdict(rec)},
            recommendation_id=rec.recommendation_id,
        )
        assert approval.status == "pending"

    def test_coverage_gated_pipeline_holds(self):
        """Low coverage from read model gates the entire pipeline into hold."""
        decision_engine = DecisionEngine()
        output = asyncio.run(decision_engine.evaluate(PROFITABLE_EXHAUSTED, coverage_pct=20.0))
        rec = output.recommendations[0]
        assert rec.recommendation_type == "hold"
        assert output.change_candidates == []

    def test_rejection_flow(self):
        """Rejected approval does not proceed to execution."""
        approval_service = ApprovalService()
        approval = approval_service.create(
            action_type="budget_increase_candidate",
            description="Test", details={},
        )
        resolved = approval_service.resolve(approval_id=approval.approval_id, approved=False)
        assert resolved.status == "rejected"


# ---------------------------------------------------------------------------
# Contract shape tests
# ---------------------------------------------------------------------------

class TestContractShapes:
    def test_policy_result_serializes(self):
        pr = PolicyResult(allowed=True, blocked=False, needs_approval=True, reason_codes=["test"])
        d = asdict(pr)
        assert d["allowed"] is True
        assert d["reason_codes"] == ["test"]

    def test_approval_record_serializes(self):
        ar = ApprovalRecord(
            approval_id="apr-test", status="pending", action_type="budget_increase_candidate",
            description="test", details={"k": "v"},
        )
        d = asdict(ar)
        assert d["approval_id"] == "apr-test"
        assert d["details"] == {"k": "v"}

    def test_execution_result_serializes(self):
        er = ExecutionResult(success=True, action_type="budget_increase", details={"response": {}})
        d = asdict(er)
        assert d["success"] is True

    def test_workflow_step_serializes(self):
        ws = WorkflowStep(step="decision", status="completed", data={"count": 1})
        d = asdict(ws)
        assert d["step"] == "decision"

    def test_budget_cycle_result_serializes(self):
        bcr = BudgetCycleResult(outcome="hold")
        d = asdict(bcr)
        assert d["outcome"] == "hold"
        assert d["schema_version"] == "1.0.0"

    def test_decision_output_serializes(self):
        do = DecisionOutput(
            recommendations=[], change_candidates=[], risk_flags=[],
            summary="test", coverage_pct=100.0,
        )
        d = asdict(do)
        assert d["summary"] == "test"
        assert d["schema_version"] == "1.0.0"

    def test_risk_flag_serializes(self):
        rf = RiskFlag(flag_id="test:flag", severity="high", reason="test reason")
        d = asdict(rf)
        assert d["severity"] == "high"
