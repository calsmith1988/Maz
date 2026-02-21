from dataclasses import dataclass, field
from typing import Any


@dataclass
class CanonicalCampaignRow:
    """
    Daily grain campaign fact row (D-201, D-202).
    All downstream consumers use this instead of raw report columns.
    """

    date: str
    client: str
    marketplace: str
    profile_id: str
    campaign_id: str
    campaign_name: str
    campaign_type: str  # "SP" | "SB" | "SD"
    impressions: int = 0
    clicks: int = 0
    spend: float = 0.0
    sales: float = 0.0
    orders: int = 0
    budget: float = 0.0
    state: str = "enabled"

    # Derived metrics (computed by canonical_model.metrics)
    acos: float | None = None
    cpc: float | None = None
    ctr: float | None = None
    cvr: float | None = None


@dataclass
class CanonicalKeywordRow:
    """Daily grain keyword/target fact row."""

    date: str
    client: str
    marketplace: str
    profile_id: str
    campaign_id: str
    keyword_id: str
    keyword_text: str
    match_type: str  # "EXACT" | "PHRASE" | "BROAD"
    impressions: int = 0
    clicks: int = 0
    spend: float = 0.0
    sales: float = 0.0
    orders: int = 0
    bid: float = 0.0
    state: str = "enabled"

    acos: float | None = None
    cpc: float | None = None
    ctr: float | None = None
    cvr: float | None = None


@dataclass
class QualityMetadata:
    """
    Data quality annotations for a canonical result set (D-203).
    Attached to every canonical output so downstream can assess confidence.
    """

    coverage_pct: float
    row_count: int
    date_range_start: str = ""
    date_range_end: str = ""
    missing_dates: list[str] = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)
    provenance: list[str] = field(default_factory=list)


@dataclass
class CanonicalDataset:
    """A bundle of canonical rows with quality metadata."""

    campaigns: list[CanonicalCampaignRow] = field(default_factory=list)
    keywords: list[CanonicalKeywordRow] = field(default_factory=list)
    quality: QualityMetadata = field(default_factory=lambda: QualityMetadata(coverage_pct=0.0, row_count=0))
    schema_version: str = "1.0.0"
