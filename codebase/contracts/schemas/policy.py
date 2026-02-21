from dataclasses import dataclass, field


@dataclass
class PolicyResult:
    allowed: bool
    blocked: bool
    needs_approval: bool = False
    reason_codes: list[str] = field(default_factory=list)
