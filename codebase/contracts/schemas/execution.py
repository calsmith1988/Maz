from dataclasses import dataclass, field
from typing import Any


@dataclass
class ExecutionResult:
    success: bool
    action_type: str
    details: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    audit_ref: str = ""
