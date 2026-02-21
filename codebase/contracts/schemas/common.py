from dataclasses import dataclass, field
from typing import Any


@dataclass
class TimeWindow:
    start: str
    end: str
    timezone: str = "UTC"


@dataclass
class ContractEnvelope:
    schema_version: str
    time_window: TimeWindow
    coverage_pct: float
    row_limit_applied: bool
    uncertainty: str
    provenance: list[str] = field(default_factory=list)
    payload: dict[str, Any] = field(default_factory=dict)
