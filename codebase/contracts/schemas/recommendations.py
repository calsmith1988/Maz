from dataclasses import dataclass, field
from typing import Any


@dataclass
class Recommendation:
    recommendation_id: str
    recommendation_type: str
    reason_codes: list[str]
    evidence: dict[str, Any]
    expected_impact: str
    uncertainty: str
    metadata: dict[str, Any] = field(default_factory=dict)
