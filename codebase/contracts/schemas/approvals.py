from dataclasses import dataclass, field
from typing import Any


@dataclass
class ApprovalRecord:
    approval_id: str
    status: str  # "pending" | "approved" | "rejected"
    action_type: str
    description: str
    details: dict[str, Any] = field(default_factory=dict)
    recommendation_id: str = ""
    created_at: str = ""
    resolved_at: str = ""
    resolved_by: str = ""
