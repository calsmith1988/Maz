from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from contracts.schemas.common import ContractEnvelope, TimeWindow


@runtime_checkable
class CampaignAggregator(Protocol):
    def aggregate_campaigns(
        self, *, client: str, marketplace: str,
        date_start: str | None = ..., date_end: str | None = ...,
    ) -> dict[str, Any]: ...


class ReportGeneratorService:
    """
    Native read-model summary builder (D-301, D-503).
    Produces bounded, token-safe report payloads for UI and assistant consumption.
    When canonical data is available, includes real metrics.
    """

    def __init__(self, *, canonical: CampaignAggregator | None = None) -> None:
        self._canonical = canonical

    async def generate_summary(
        self,
        *,
        client: str,
        marketplace: str,
        report_type: str = "account_overview",
        data: dict[str, Any] | None = None,
    ) -> ContractEnvelope:
        """Build a bounded summary envelope from available data."""
        payload: dict[str, Any] = {
            "client": client,
            "marketplace": marketplace,
            "report_type": report_type,
        }

        if self._canonical:
            agg = self._canonical.aggregate_campaigns(
                client=client, marketplace=marketplace,
            )
            if agg.get("found"):
                payload["available"] = True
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
                }
                payload["summary"] = _build_text_summary(client, marketplace, agg)
                if data:
                    payload["data"] = data
                return ContractEnvelope(
                    schema_version="1.0.0",
                    time_window=TimeWindow(
                        start=agg.get("date_range_start", ""),
                        end=agg.get("date_range_end", ""),
                        timezone="UTC",
                    ),
                    coverage_pct=100.0,
                    row_limit_applied=False,
                    uncertainty="low",
                    provenance=["read_models.report_generator", "canonical_model"],
                    payload=payload,
                )

        payload["available"] = False
        payload["message"] = "Summary generation pending canonical model population"
        if data:
            payload["data"] = data

        return ContractEnvelope(
            schema_version="1.0.0",
            time_window=TimeWindow(start="", end="", timezone="UTC"),
            coverage_pct=0.0,
            row_limit_applied=False,
            uncertainty="high",
            provenance=["read_models.report_generator"],
            payload=payload,
        )


def _build_text_summary(client: str, marketplace: str, agg: dict) -> str:
    parts = [f"{client} ({marketplace}):"]
    parts.append(f"{agg['campaign_count']} campaigns,")
    parts.append(f"${agg['spend']:.2f} spend, ${agg['sales']:.2f} sales,")
    if agg.get("acos") is not None:
        parts.append(f"ACoS {agg['acos']:.1f}%.")
    else:
        parts.append("ACoS N/A (no sales).")
    return " ".join(parts)
