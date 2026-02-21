from dataclasses import dataclass, field
from typing import Any

from contracts.schemas.approvals import ApprovalRecord
from contracts.schemas.execution import ExecutionResult
from contracts.schemas.policy import PolicyResult
from contracts.schemas.recommendations import Recommendation


@dataclass
class WorkflowStep:
    step: str
    status: str  # "completed" | "blocked" | "pending_approval" | "skipped"
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class BudgetCycleResult:
    """End-to-end result of the budget-cycle workflow path."""

    schema_version: str = "1.0.0"
    recommendation: Recommendation | None = None
    policy_result: PolicyResult | None = None
    approval: ApprovalRecord | None = None
    execution_result: ExecutionResult | None = None
    outcome: str = ""  # "executed" | "pending_approval" | "blocked" | "hold"
    steps: list[WorkflowStep] = field(default_factory=list)
