from dataclasses import dataclass, field
from typing import Any


@dataclass
class ReportRequest:
    profile_id: str
    marketplace: str
    report_type: str
    start_date: str
    end_date: str
    time_unit: str = "DAILY"


@dataclass
class ReportStatus:
    report_id: str
    status: str  # "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED"
    url: str = ""
    failure_reason: str = ""


@dataclass
class IngestionResult:
    success: bool
    report_id: str = ""
    status: str = ""
    artifact_path: str = ""
    error: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
