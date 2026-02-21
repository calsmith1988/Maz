from dataclasses import dataclass, field
from typing import Any

from contracts.schemas.recommendations import Recommendation


@dataclass
class RiskFlag:
    """A data-quality or performance warning surfaced during evaluation."""

    flag_id: str
    severity: str  # "low" | "medium" | "high"
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class DecisionOutput:
    """
    Full output of the decision engine, matching insights-and-decisions/CONTRACT.md:
      recommendations[], change_candidates[], risk_flags[], summary
    """

    recommendations: list[Recommendation] = field(default_factory=list)
    change_candidates: list[Recommendation] = field(default_factory=list)
    risk_flags: list[RiskFlag] = field(default_factory=list)
    summary: str = ""
    coverage_pct: float = 0.0
    uncertainty: str = "medium"
    schema_version: str = "1.0.0"
