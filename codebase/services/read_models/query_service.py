from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from contracts.schemas.common import ContractEnvelope, TimeWindow
from platform_foundation.config.settings import get_settings


@runtime_checkable
class CampaignAggregator(Protocol):
    """Protocol for querying canonical campaign data. Satisfied by CanonicalStore."""

    def aggregate_campaigns(
        self, *, client: str, marketplace: str,
        date_start: str | None = ..., date_end: str | None = ...,
    ) -> dict[str, Any]: ...

    def aggregate_campaign_detail(
        self, *, client: str, marketplace: str, campaign_id: str,
    ) -> dict[str, Any]: ...


class ReadModelQueryService:
    """
    Return bounded, token-safe summaries for UI and assistant responses.
    No raw report parsing at query time (D-301).
    Reads client config from platform_foundation, canonical data from injected aggregator.
    """

    def __init__(self, *, canonical: CampaignAggregator | None = None) -> None:
        self._canonical = canonical

    async def get_account_snapshot(
        self, client: str, marketplace: str
    ) -> ContractEnvelope:
        settings = get_settings()
        client_cfg = settings.get_client(client)

        if not client_cfg:
            return ContractEnvelope(
                schema_version="1.0.0",
                time_window=TimeWindow(start="", end="", timezone="UTC"),
                coverage_pct=0.0,
                row_limit_applied=False,
                uncertainty="high",
                provenance=["platform_foundation.config"],
                payload={
                    "client": client,
                    "marketplace": marketplace,
                    "found": False,
                    "message": "Client not found in config",
                },
            )

        profile_id = client_cfg.profile_ids.get(marketplace, "")
        found_marketplace = marketplace in set(client_cfg.marketplaces)

        payload: dict[str, Any] = {
            "client": client_cfg.name,
            "marketplace": marketplace,
            "marketplace_configured": found_marketplace,
            "profile_id": profile_id,
            "acos_target": client_cfg.acos_target,
            "tacos_target": client_cfg.tacos_target,
            "daily_budget_alert_threshold": client_cfg.daily_budget_alert_threshold,
            "marketplaces": list(client_cfg.marketplaces),
        }

        coverage = 100.0 if found_marketplace else 60.0
        uncertainty = "low" if found_marketplace else "medium"
        provenance = ["platform_foundation.config"]

        if self._canonical and found_marketplace:
            agg = self._canonical.aggregate_campaigns(
                client=client, marketplace=marketplace,
            )
            if agg.get("found"):
                payload["metrics"] = {
                    "campaign_count": agg["campaign_count"],
                    "impressions": agg["impressions"],
                    "clicks": agg["clicks"],
                    "spend": agg["spend"],
                    "sales": agg["sales"],
                    "orders": agg["orders"],
                    "acos": agg["acos"],
                    "cpc": agg["cpc"],
                    "ctr": agg["ctr"],
                    "cvr": agg["cvr"],
                    "date_range_start": agg["date_range_start"],
                    "date_range_end": agg["date_range_end"],
                }
                provenance.append("canonical_model")

        return ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="", end="", timezone="UTC"),
            coverage_pct=coverage,
            row_limit_applied=False,
            uncertainty=uncertainty,
            provenance=provenance,
            payload=payload,
        )

    async def get_campaign_snapshot(
        self, client: str, marketplace: str, campaign: str
    ) -> ContractEnvelope:
        """
        Campaign-level snapshot.
        If canonical data is available, returns real metrics.
        """
        if self._canonical:
            detail = self._canonical.aggregate_campaign_detail(
                client=client, marketplace=marketplace, campaign_id=campaign,
            )
            if detail.get("found"):
                return ContractEnvelope(
                    schema_version="1.0.0",
                    time_window=TimeWindow(
                        start=detail.get("date_range_start", ""),
                        end=detail.get("date_range_end", ""),
                        timezone="UTC",
                    ),
                    coverage_pct=100.0,
                    row_limit_applied=False,
                    uncertainty="low",
                    provenance=["canonical_model"],
                    payload={
                        "client": client,
                        "marketplace": marketplace,
                        "campaign": campaign,
                        "available": True,
                        **{k: v for k, v in detail.items() if k != "found"},
                    },
                )

        return ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="", end="", timezone="UTC"),
            coverage_pct=0.0,
            row_limit_applied=False,
            uncertainty="high",
            provenance=["platform_foundation.config"],
            payload={
                "client": client,
                "marketplace": marketplace,
                "campaign": campaign,
                "available": False,
                "message": "No canonical data available for this campaign",
            },
        )

    async def get_campaign_list(
        self, client: str, marketplace: str, *, limit: int = 50
    ) -> ContractEnvelope:
        """List campaigns with summary metrics (bounded for UI/LLM safety)."""
        if not self._canonical:
            return ContractEnvelope(
                schema_version="1.0.0",
                time_window=TimeWindow(start="", end="", timezone="UTC"),
                coverage_pct=0.0,
                row_limit_applied=False,
                uncertainty="high",
                provenance=["platform_foundation.config"],
                payload={"client": client, "marketplace": marketplace, "campaigns": [], "available": False},
            )

        agg = self._canonical.aggregate_campaigns(client=client, marketplace=marketplace)
        if not agg.get("found"):
            return ContractEnvelope(
                schema_version="1.0.0",
                time_window=TimeWindow(start="", end="", timezone="UTC"),
                coverage_pct=0.0,
                row_limit_applied=False,
                uncertainty="high",
                provenance=["canonical_model"],
                payload={"client": client, "marketplace": marketplace, "campaigns": [], "available": False},
            )

        return ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(
                start=agg.get("date_range_start", ""),
                end=agg.get("date_range_end", ""),
                timezone="UTC",
            ),
            coverage_pct=100.0,
            row_limit_applied=agg["campaign_count"] > limit,
            uncertainty="low",
            provenance=["canonical_model"],
            payload={
                "client": client,
                "marketplace": marketplace,
                "available": True,
                "summary": agg,
            },
        )
