"""
In-memory canonical data store.
Supports ingestion of canonical datasets and queries by client/marketplace/campaign/date.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from contracts.schemas.canonical import (
    CanonicalCampaignRow,
    CanonicalDataset,
    CanonicalKeywordRow,
    QualityMetadata,
)
from services.canonical_model.metrics import (
    compute_acos,
    compute_cpc,
    compute_ctr,
    compute_cvr,
)


class CanonicalStore:
    """
    In-memory canonical data store.
    Stores campaign and keyword rows and supports filtered queries + aggregation.
    Replace with SQL/warehouse adapter for production persistence.
    """

    def __init__(self) -> None:
        self._campaigns: list[CanonicalCampaignRow] = []
        self._keywords: list[CanonicalKeywordRow] = []

    # -- Ingest --

    def ingest(self, dataset: CanonicalDataset) -> int:
        """Add canonical rows to the store. Returns count of rows added."""
        added = 0
        self._campaigns.extend(dataset.campaigns)
        added += len(dataset.campaigns)
        self._keywords.extend(dataset.keywords)
        added += len(dataset.keywords)
        return added

    def ingest_campaigns(self, rows: list[CanonicalCampaignRow]) -> int:
        self._campaigns.extend(rows)
        return len(rows)

    def ingest_keywords(self, rows: list[CanonicalKeywordRow]) -> int:
        self._keywords.extend(rows)
        return len(rows)

    # -- Query campaigns --

    def query_campaigns(
        self,
        *,
        client: str | None = None,
        marketplace: str | None = None,
        campaign_id: str | None = None,
        date_start: str | None = None,
        date_end: str | None = None,
        limit: int = 1000,
    ) -> list[CanonicalCampaignRow]:
        results = self._campaigns
        if client:
            results = [r for r in results if r.client == client]
        if marketplace:
            results = [r for r in results if r.marketplace == marketplace]
        if campaign_id:
            results = [r for r in results if r.campaign_id == campaign_id]
        if date_start:
            results = [r for r in results if r.date >= date_start]
        if date_end:
            results = [r for r in results if r.date <= date_end]
        return results[:limit]

    def query_keywords(
        self,
        *,
        client: str | None = None,
        marketplace: str | None = None,
        campaign_id: str | None = None,
        limit: int = 1000,
    ) -> list[CanonicalKeywordRow]:
        results = self._keywords
        if client:
            results = [r for r in results if r.client == client]
        if marketplace:
            results = [r for r in results if r.marketplace == marketplace]
        if campaign_id:
            results = [r for r in results if r.campaign_id == campaign_id]
        return results[:limit]

    # -- Aggregation --

    def aggregate_campaigns(
        self,
        *,
        client: str,
        marketplace: str,
        date_start: str | None = None,
        date_end: str | None = None,
    ) -> dict[str, Any]:
        """Aggregate campaign metrics for a client+marketplace, suitable for read model consumption."""
        rows = self.query_campaigns(
            client=client, marketplace=marketplace,
            date_start=date_start, date_end=date_end,
            limit=100_000,
        )
        if not rows:
            return {"found": False, "campaign_count": 0}

        campaign_ids = set()
        total_impressions = 0
        total_clicks = 0
        total_spend = 0.0
        total_sales = 0.0
        total_orders = 0
        dates = set()

        for r in rows:
            campaign_ids.add(r.campaign_id)
            total_impressions += r.impressions
            total_clicks += r.clicks
            total_spend += r.spend
            total_sales += r.sales
            total_orders += r.orders
            if r.date:
                dates.add(r.date)

        return {
            "found": True,
            "campaign_count": len(campaign_ids),
            "row_count": len(rows),
            "date_range_start": min(dates) if dates else "",
            "date_range_end": max(dates) if dates else "",
            "impressions": total_impressions,
            "clicks": total_clicks,
            "spend": round(total_spend, 2),
            "sales": round(total_sales, 2),
            "orders": total_orders,
            "acos": compute_acos(total_spend, total_sales),
            "cpc": compute_cpc(total_spend, total_clicks),
            "ctr": compute_ctr(total_clicks, total_impressions),
            "cvr": compute_cvr(total_orders, total_clicks),
        }

    def aggregate_campaign_detail(
        self,
        *,
        client: str,
        marketplace: str,
        campaign_id: str,
    ) -> dict[str, Any]:
        """Aggregate one campaign's metrics across all dates."""
        rows = self.query_campaigns(
            client=client, marketplace=marketplace, campaign_id=campaign_id,
            limit=100_000,
        )
        if not rows:
            return {"found": False}

        total = {"impressions": 0, "clicks": 0, "spend": 0.0, "sales": 0.0, "orders": 0}
        dates = set()
        name = rows[0].campaign_name
        ctype = rows[0].campaign_type
        budget = rows[-1].budget
        state = rows[-1].state

        for r in rows:
            total["impressions"] += r.impressions
            total["clicks"] += r.clicks
            total["spend"] += r.spend
            total["sales"] += r.sales
            total["orders"] += r.orders
            if r.date:
                dates.add(r.date)

        return {
            "found": True,
            "campaign_id": campaign_id,
            "campaign_name": name,
            "campaign_type": ctype,
            "budget": budget,
            "state": state,
            "date_range_start": min(dates) if dates else "",
            "date_range_end": max(dates) if dates else "",
            "days": len(dates),
            **{k: round(v, 2) if isinstance(v, float) else v for k, v in total.items()},
            "acos": compute_acos(total["spend"], total["sales"]),
            "cpc": compute_cpc(total["spend"], total["clicks"]),
            "ctr": compute_ctr(total["clicks"], total["impressions"]),
            "cvr": compute_cvr(total["orders"], total["clicks"]),
        }

    # -- Utility --

    @property
    def campaign_count(self) -> int:
        return len(self._campaigns)

    @property
    def keyword_count(self) -> int:
        return len(self._keywords)

    def clear(self) -> None:
        self._campaigns.clear()
        self._keywords.clear()
