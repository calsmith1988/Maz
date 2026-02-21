"""
Canonical transform service (D-201, D-202, D-203).
Converts raw ingestion report data into canonical campaign/keyword rows
with derived metrics and quality annotations.
"""

from __future__ import annotations

from contracts.schemas.canonical import (
    CanonicalCampaignRow,
    CanonicalDataset,
    CanonicalKeywordRow,
    QualityMetadata,
)
from services.canonical_model.metrics import attach_derived_metrics


# ---------------------------------------------------------------------------
# Field mappings: raw report keys -> canonical fields
# ---------------------------------------------------------------------------

_CAMPAIGN_FIELD_MAP = {
    "date": ["date", "reportDate"],
    "campaign_id": ["campaignId", "campaign_id"],
    "campaign_name": ["campaignName", "campaign_name", "name"],
    "campaign_type": ["campaignType", "campaign_type", "type"],
    "impressions": ["impressions"],
    "clicks": ["clicks"],
    "spend": ["spend", "cost"],
    "sales": ["sales", "attributedSales14d", "sales14d"],
    "orders": ["orders", "attributedConversions14d", "unitsSold14d"],
    "budget": ["budget", "dailyBudget"],
    "state": ["state", "status"],
}

_KEYWORD_FIELD_MAP = {
    "date": ["date", "reportDate"],
    "campaign_id": ["campaignId", "campaign_id"],
    "keyword_id": ["keywordId", "keyword_id", "targetId", "target_id"],
    "keyword_text": ["keywordText", "keyword_text", "keyword", "targetingExpression"],
    "match_type": ["matchType", "match_type"],
    "impressions": ["impressions"],
    "clicks": ["clicks"],
    "spend": ["spend", "cost"],
    "sales": ["sales", "attributedSales14d", "sales14d"],
    "orders": ["orders", "attributedConversions14d", "unitsSold14d"],
    "bid": ["bid"],
    "state": ["state", "status"],
}


def _extract(raw: dict, candidates: list[str], default=""):
    for key in candidates:
        if key in raw:
            return raw[key]
    return default


def _safe_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _safe_float(val, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Transform functions
# ---------------------------------------------------------------------------


def build_canonical_campaign_rows(
    raw_rows: list[dict],
    *,
    client: str,
    marketplace: str,
    profile_id: str,
) -> list[CanonicalCampaignRow]:
    """Convert raw report rows into canonical campaign rows with derived metrics."""
    results: list[CanonicalCampaignRow] = []
    for raw in raw_rows:
        row = CanonicalCampaignRow(
            date=str(_extract(raw, _CAMPAIGN_FIELD_MAP["date"])),
            client=client,
            marketplace=marketplace,
            profile_id=profile_id,
            campaign_id=str(_extract(raw, _CAMPAIGN_FIELD_MAP["campaign_id"])),
            campaign_name=str(_extract(raw, _CAMPAIGN_FIELD_MAP["campaign_name"])),
            campaign_type=str(_extract(raw, _CAMPAIGN_FIELD_MAP["campaign_type"], "SP")),
            impressions=_safe_int(_extract(raw, _CAMPAIGN_FIELD_MAP["impressions"], 0)),
            clicks=_safe_int(_extract(raw, _CAMPAIGN_FIELD_MAP["clicks"], 0)),
            spend=_safe_float(_extract(raw, _CAMPAIGN_FIELD_MAP["spend"], 0.0)),
            sales=_safe_float(_extract(raw, _CAMPAIGN_FIELD_MAP["sales"], 0.0)),
            orders=_safe_int(_extract(raw, _CAMPAIGN_FIELD_MAP["orders"], 0)),
            budget=_safe_float(_extract(raw, _CAMPAIGN_FIELD_MAP["budget"], 0.0)),
            state=str(_extract(raw, _CAMPAIGN_FIELD_MAP["state"], "enabled")),
        )
        attach_derived_metrics(row)
        results.append(row)
    return results


def build_canonical_keyword_rows(
    raw_rows: list[dict],
    *,
    client: str,
    marketplace: str,
    profile_id: str,
) -> list[CanonicalKeywordRow]:
    """Convert raw report rows into canonical keyword rows with derived metrics."""
    results: list[CanonicalKeywordRow] = []
    for raw in raw_rows:
        row = CanonicalKeywordRow(
            date=str(_extract(raw, _KEYWORD_FIELD_MAP["date"])),
            client=client,
            marketplace=marketplace,
            profile_id=profile_id,
            campaign_id=str(_extract(raw, _KEYWORD_FIELD_MAP["campaign_id"])),
            keyword_id=str(_extract(raw, _KEYWORD_FIELD_MAP["keyword_id"])),
            keyword_text=str(_extract(raw, _KEYWORD_FIELD_MAP["keyword_text"])),
            match_type=str(_extract(raw, _KEYWORD_FIELD_MAP["match_type"], "BROAD")),
            impressions=_safe_int(_extract(raw, _KEYWORD_FIELD_MAP["impressions"], 0)),
            clicks=_safe_int(_extract(raw, _KEYWORD_FIELD_MAP["clicks"], 0)),
            spend=_safe_float(_extract(raw, _KEYWORD_FIELD_MAP["spend"], 0.0)),
            sales=_safe_float(_extract(raw, _KEYWORD_FIELD_MAP["sales"], 0.0)),
            orders=_safe_int(_extract(raw, _KEYWORD_FIELD_MAP["orders"], 0)),
            bid=_safe_float(_extract(raw, _KEYWORD_FIELD_MAP["bid"], 0.0)),
            state=str(_extract(raw, _KEYWORD_FIELD_MAP["state"], "enabled")),
        )
        attach_derived_metrics(row)
        results.append(row)
    return results


def build_quality_metadata(
    rows: list,
    *,
    expected_dates: list[str] | None = None,
    provenance: list[str] | None = None,
) -> QualityMetadata:
    """Build quality annotations for a canonical row set."""
    if not rows:
        return QualityMetadata(
            coverage_pct=0.0, row_count=0,
            provenance=provenance or [],
        )

    dates = sorted({r.date for r in rows if hasattr(r, "date") and r.date})
    missing: list[str] = []
    if expected_dates:
        present = set(dates)
        missing = [d for d in expected_dates if d not in present]

    coverage = 100.0
    if expected_dates and len(expected_dates) > 0:
        coverage = round((len(dates) / len(expected_dates)) * 100.0, 1)

    anomalies: list[str] = []
    for r in rows:
        if hasattr(r, "spend") and r.spend < 0:
            anomalies.append(f"negative_spend:{getattr(r, 'campaign_id', 'unknown')}")
        if hasattr(r, "clicks") and r.clicks < 0:
            anomalies.append(f"negative_clicks:{getattr(r, 'campaign_id', 'unknown')}")

    return QualityMetadata(
        coverage_pct=coverage,
        row_count=len(rows),
        date_range_start=dates[0] if dates else "",
        date_range_end=dates[-1] if dates else "",
        missing_dates=missing,
        anomalies=anomalies,
        provenance=provenance or [],
    )


def transform_campaign_report(
    raw_rows: list[dict],
    *,
    client: str,
    marketplace: str,
    profile_id: str,
    expected_dates: list[str] | None = None,
) -> CanonicalDataset:
    """Full pipeline: raw rows -> canonical rows + quality -> dataset."""
    campaigns = build_canonical_campaign_rows(
        raw_rows, client=client, marketplace=marketplace, profile_id=profile_id,
    )
    quality = build_quality_metadata(
        campaigns, expected_dates=expected_dates,
        provenance=["ingestion_amazon_ads", f"profile:{profile_id}"],
    )
    return CanonicalDataset(campaigns=campaigns, quality=quality)
