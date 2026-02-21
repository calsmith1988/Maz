from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentTask:
    """Describes a unit of work to be dispatched to an agent."""

    agent_id: str
    task_type: str
    description: str = ""
    client: str = ""
    marketplace: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    correlation_id: str = ""


@dataclass
class AgentResult:
    """Outcome of an agent task execution."""

    agent_id: str
    task_type: str
    success: bool
    output: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    duration_ms: int = 0


__all__ = ["AgentTask", "AgentResult"]
