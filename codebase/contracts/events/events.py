from dataclasses import dataclass, field
from typing import Any


@dataclass
class DomainEvent:
    event_type: str
    correlation_id: str
    timestamp: str
    details: dict[str, Any] = field(default_factory=dict)
