from dataclasses import dataclass, field
from typing import Any


@dataclass
class RouteDecision:
    """Result of intent routing — which agent should handle this request."""

    agent: str
    client: str = ""
    marketplace: str = ""
    task_type: str = "user_request"


@dataclass
class TaskEvent:
    """
    Record of a dispatched task or event through the orchestration runtime.
    Covers messages, scheduled tasks, heartbeats, and background work.
    """

    event_id: str
    event_type: str  # "message" | "scheduled_task" | "heartbeat" | "background_task"
    status: str  # "pending" | "running" | "completed" | "failed"
    correlation_id: str
    agent: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    completed_at: str = ""
    error: str = ""


@dataclass
class ScheduledJob:
    """Definition of a recurring scheduled job."""

    job_id: str
    name: str
    schedule_minutes: int  # simple interval in minutes
    timezone: str = "UTC"
    enabled: bool = True
    agent: str = ""
    task_type: str = "scheduled_task"
    description: str = ""
    last_run: str = ""
    next_run: str = ""
    client: str = ""
    marketplace: str = ""


@dataclass
class HeartbeatResult:
    """Outcome of a heartbeat check cycle."""

    timestamp: str
    status: str  # "healthy" | "degraded" | "unhealthy"
    checks: dict[str, Any] = field(default_factory=dict)
    correlation_id: str = ""
