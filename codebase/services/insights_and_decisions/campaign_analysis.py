"""
Native campaign analysis service (replaces legacy campaign_analyst agent).
Deterministic-first campaign health scoring and categorization (D-401, D-402).
Accepts canonical campaign rows as input — no cross-service imports.
"""

from __future__ import annotations

from contracts.schemas.canonical import CanonicalCampaignRow
from contracts.schemas.decision_output import DecisionOutput, RiskFlag
from contracts.schemas.recommendations import Recommendation

MINIMUM_IMPRESSIONS = 100
MINIMUM_CLICKS = 5
STALE_IMPRESSION_THRESHOLD = 50


def _campaign_id(client: str, marketplace: str, campaign_id: str) -> str:
    return f"{client}:{marketplace}:{campaign_id}"


class CampaignAnalysisService:
    """
    Deterministic campaign performance analysis.
    Categorises campaigns as winning/healthy/struggling/stale/wasteful
    and produces contract-shaped recommendations with evidence.
    """

    async def analyze(
        self,
        campaigns: list[CanonicalCampaignRow],
        *,
        acos_target: float = 25.0,
        coverage_pct: float = 100.0,
    ) -> DecisionOutput:
        if not campaigns:
            return DecisionOutput(
                summary="No campaign data provided for analysis.",
                coverage_pct=coverage_pct,
                uncertainty="high",
            )

        recs: list[Recommendation] = []
        risk_flags: list[RiskFlag] = []
        change_candidates: list[Recommendation] = []

        aggregated = _aggregate_by_campaign(campaigns)

        categories = {"winning": 0, "healthy": 0, "struggling": 0, "stale": 0, "wasteful": 0}

        for cid, agg in aggregated.items():
            cat = _categorize(agg, acos_target)
            categories[cat] += 1

            rec = _build_campaign_rec(cid, agg, cat, acos_target)
            recs.append(rec)
            if cat in ("struggling", "wasteful"):
                change_candidates.append(rec)

            flags = _build_risk_flags(cid, agg, cat)
            risk_flags.extend(flags)

        if coverage_pct < 50.0:
            risk_flags.append(RiskFlag(
                flag_id="analysis:low_coverage",
                severity="high",
                reason="Data coverage below minimum threshold",
                evidence={"coverage_pct": coverage_pct, "threshold": 50.0},
            ))

        total_spend = sum(a["spend"] for a in aggregated.values())
        total_sales = sum(a["sales"] for a in aggregated.values())
        overall_acos = round((total_spend / total_sales) * 100, 1) if total_sales > 0 else None

        summary_parts = [
            f"Analyzed {len(aggregated)} campaigns:",
            f"{categories['winning']} winning,",
            f"{categories['healthy']} healthy,",
            f"{categories['struggling']} struggling,",
            f"{categories['stale']} stale,",
            f"{categories['wasteful']} wasteful.",
        ]
        if overall_acos is not None:
            summary_parts.append(f"Overall ACoS: {overall_acos}% (target {acos_target}%).")
        else:
            summary_parts.append("Overall ACoS: N/A (no sales).")

        return DecisionOutput(
            recommendations=recs,
            change_candidates=change_candidates,
            risk_flags=risk_flags,
            summary=" ".join(summary_parts),
            coverage_pct=coverage_pct,
            uncertainty="low" if coverage_pct >= 50 and len(aggregated) > 0 else "high",
        )


def _aggregate_by_campaign(rows: list[CanonicalCampaignRow]) -> dict[str, dict]:
    agg: dict[str, dict] = {}
    for r in rows:
        key = _campaign_id(r.client, r.marketplace, r.campaign_id)
        if key not in agg:
            agg[key] = {
                "client": r.client, "marketplace": r.marketplace,
                "campaign_id": r.campaign_id, "campaign_name": r.campaign_name,
                "campaign_type": r.campaign_type, "state": r.state,
                "budget": r.budget,
                "impressions": 0, "clicks": 0, "spend": 0.0,
                "sales": 0.0, "orders": 0, "days": 0,
            }
        a = agg[key]
        a["impressions"] += r.impressions
        a["clicks"] += r.clicks
        a["spend"] += r.spend
        a["sales"] += r.sales
        a["orders"] += r.orders
        a["days"] += 1
        a["budget"] = r.budget
        a["state"] = r.state
    return agg


def _categorize(agg: dict, acos_target: float) -> str:
    impressions = agg["impressions"]
    clicks = agg["clicks"]
    spend = agg["spend"]
    sales = agg["sales"]

    if impressions < STALE_IMPRESSION_THRESHOLD:
        return "stale"
    if spend > 0 and sales == 0 and clicks >= MINIMUM_CLICKS:
        return "wasteful"

    acos = (spend / sales) * 100 if sales > 0 else 999.0
    if acos <= acos_target * 0.8:
        return "winning"
    if acos > acos_target * 1.3:
        return "struggling"
    return "healthy"


def _build_campaign_rec(
    cid: str, agg: dict, category: str, acos_target: float,
) -> Recommendation:
    acos = round((agg["spend"] / agg["sales"]) * 100, 2) if agg["sales"] > 0 else None

    type_map = {
        "winning": "campaign_scale_candidate",
        "healthy": "hold",
        "struggling": "campaign_efficiency_review",
        "stale": "campaign_activation_review",
        "wasteful": "campaign_pause_candidate",
    }
    impact_map = {
        "winning": "scale_profitable_volume",
        "healthy": "stability",
        "struggling": "protect_spend_efficiency",
        "stale": "investigate_low_activity",
        "wasteful": "stop_unprofitable_spend",
    }
    reason_map = {
        "winning": ["acos_well_below_target", "profitable"],
        "healthy": ["within_expected_range"],
        "struggling": ["acos_above_target"],
        "stale": ["low_impressions"],
        "wasteful": ["spend_without_sales"],
    }

    return Recommendation(
        recommendation_id=cid,
        recommendation_type=type_map[category],
        reason_codes=reason_map[category],
        evidence={
            "campaign_id": agg["campaign_id"],
            "campaign_name": agg["campaign_name"],
            "campaign_type": agg["campaign_type"],
            "marketplace": agg["marketplace"],
            "category": category,
            "impressions": agg["impressions"],
            "clicks": agg["clicks"],
            "spend": round(agg["spend"], 2),
            "sales": round(agg["sales"], 2),
            "orders": agg["orders"],
            "acos": acos,
            "acos_target": acos_target,
            "budget": agg["budget"],
            "days_analyzed": agg["days"],
        },
        expected_impact=impact_map[category],
        uncertainty="low" if agg["clicks"] >= MINIMUM_CLICKS else "high",
        metadata={"schema_version": "1.0.0", "analysis_type": "campaign"},
    )


def _build_risk_flags(cid: str, agg: dict, category: str) -> list[RiskFlag]:
    flags: list[RiskFlag] = []
    if category == "wasteful":
        flags.append(RiskFlag(
            flag_id=f"{cid}:wasteful_spend",
            severity="high",
            reason=f"Campaign spending ${agg['spend']:.2f} with zero sales",
            evidence={"spend": agg["spend"], "sales": 0, "clicks": agg["clicks"]},
        ))
    if category == "stale":
        flags.append(RiskFlag(
            flag_id=f"{cid}:stale_campaign",
            severity="medium",
            reason=f"Campaign has only {agg['impressions']} impressions",
            evidence={"impressions": agg["impressions"]},
        ))
    if agg["budget"] > 0 and agg["spend"] >= agg["budget"] * 0.99 * agg["days"]:
        flags.append(RiskFlag(
            flag_id=f"{cid}:budget_capped",
            severity="medium",
            reason="Campaign appears budget-capped across analyzed period",
            evidence={"spend": agg["spend"], "budget_per_day": agg["budget"], "days": agg["days"]},
        ))
    return flags
