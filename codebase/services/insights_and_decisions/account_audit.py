"""
Native account audit service (replaces legacy account_auditor agent).
Deterministic account-level health assessment (D-401, D-403).
Accepts canonical campaign rows + client config as input — no cross-service imports.
"""

from __future__ import annotations

from contracts.schemas.canonical import CanonicalCampaignRow
from contracts.schemas.decision_output import DecisionOutput, RiskFlag
from contracts.schemas.recommendations import Recommendation

BUDGET_UTILIZATION_HIGH = 0.95
BUDGET_UTILIZATION_LOW = 0.30
CONCENTRATION_THRESHOLD = 0.70
STALE_IMPRESSION_THRESHOLD = 50


class AccountAuditService:
    """
    Deterministic account-level audit producing:
    - Budget utilization analysis
    - ACoS distribution and efficiency breakdown
    - Campaign state summary
    - Composite health score
    - Risk flags for concentration, waste, underspend
    """

    async def audit(
        self,
        campaigns: list[CanonicalCampaignRow],
        *,
        acos_target: float = 25.0,
        daily_budget_alert_threshold: float = 500.0,
        coverage_pct: float = 100.0,
    ) -> DecisionOutput:
        if not campaigns:
            return DecisionOutput(
                summary="No campaign data available for audit.",
                coverage_pct=coverage_pct,
                uncertainty="high",
            )

        recs: list[Recommendation] = []
        risk_flags: list[RiskFlag] = []
        aggregated = _aggregate_by_campaign(campaigns)

        total_spend = sum(a["spend"] for a in aggregated.values())
        total_sales = sum(a["sales"] for a in aggregated.values())
        total_budget = sum(a["budget"] for a in aggregated.values())
        overall_acos = round((total_spend / total_sales) * 100, 2) if total_sales > 0 else None

        # Campaign state summary
        states = {"enabled": 0, "paused": 0, "archived": 0, "other": 0}
        for a in aggregated.values():
            s = a["state"].lower()
            if s in states:
                states[s] += 1
            else:
                states["other"] += 1

        # Budget utilization
        budget_util = (total_spend / total_budget) if total_budget > 0 else 0.0
        if budget_util > BUDGET_UTILIZATION_HIGH:
            risk_flags.append(RiskFlag(
                flag_id="audit:high_budget_utilization",
                severity="medium",
                reason=f"Account budget utilization {budget_util:.0%} — campaigns may be capped",
                evidence={"utilization": round(budget_util, 3), "total_spend": total_spend,
                          "total_budget": total_budget},
            ))
        elif budget_util < BUDGET_UTILIZATION_LOW and total_budget > 0:
            risk_flags.append(RiskFlag(
                flag_id="audit:low_budget_utilization",
                severity="low",
                reason=f"Account budget utilization {budget_util:.0%} — budgets may be too high",
                evidence={"utilization": round(budget_util, 3), "total_spend": total_spend,
                          "total_budget": total_budget},
            ))

        # Spend concentration risk
        if total_spend > 0 and len(aggregated) > 1:
            max_spend_campaign = max(aggregated.values(), key=lambda a: a["spend"])
            concentration = max_spend_campaign["spend"] / total_spend
            if concentration > CONCENTRATION_THRESHOLD:
                risk_flags.append(RiskFlag(
                    flag_id="audit:spend_concentration",
                    severity="high",
                    reason=(
                        f"Campaign '{max_spend_campaign['campaign_name']}' accounts for "
                        f"{concentration:.0%} of total spend"
                    ),
                    evidence={
                        "campaign_id": max_spend_campaign["campaign_id"],
                        "campaign_name": max_spend_campaign["campaign_name"],
                        "campaign_spend": max_spend_campaign["spend"],
                        "total_spend": total_spend,
                        "concentration": round(concentration, 3),
                    },
                ))

        # Daily spend alert
        total_days = max((a["days"] for a in aggregated.values()), default=1)
        avg_daily_spend = total_spend / total_days if total_days > 0 else 0
        if avg_daily_spend > daily_budget_alert_threshold:
            risk_flags.append(RiskFlag(
                flag_id="audit:daily_spend_alert",
                severity="high",
                reason=f"Average daily spend ${avg_daily_spend:.2f} exceeds alert threshold ${daily_budget_alert_threshold:.2f}",
                evidence={"avg_daily_spend": round(avg_daily_spend, 2),
                          "threshold": daily_budget_alert_threshold, "total_days": total_days},
            ))

        # ACoS efficiency breakdown
        efficient_spend = sum(
            a["spend"] for a in aggregated.values()
            if a["sales"] > 0 and (a["spend"] / a["sales"]) * 100 <= acos_target
        )
        wasteful_spend = sum(
            a["spend"] for a in aggregated.values()
            if a["sales"] > 0 and (a["spend"] / a["sales"]) * 100 > acos_target * 1.5
        )
        zero_sales_spend = sum(
            a["spend"] for a in aggregated.values()
            if a["sales"] == 0 and a["spend"] > 0
        )

        efficiency_pct = round((efficient_spend / total_spend) * 100, 1) if total_spend > 0 else 0
        wasteful_pct = round(((wasteful_spend + zero_sales_spend) / total_spend) * 100, 1) if total_spend > 0 else 0

        # Stale campaigns
        stale_count = sum(
            1 for a in aggregated.values() if a["impressions"] < STALE_IMPRESSION_THRESHOLD
        )
        if stale_count > 0:
            risk_flags.append(RiskFlag(
                flag_id="audit:stale_campaigns",
                severity="low",
                reason=f"{stale_count} campaign(s) with fewer than {STALE_IMPRESSION_THRESHOLD} impressions",
                evidence={"stale_count": stale_count, "threshold": STALE_IMPRESSION_THRESHOLD},
            ))

        # Composite health score (0-100)
        health_score = _compute_health_score(
            overall_acos=overall_acos, acos_target=acos_target,
            budget_util=budget_util, efficiency_pct=efficiency_pct,
            wasteful_pct=wasteful_pct, stale_ratio=stale_count / max(len(aggregated), 1),
        )

        if coverage_pct < 50.0:
            risk_flags.append(RiskFlag(
                flag_id="audit:low_coverage",
                severity="high",
                reason="Data coverage below minimum threshold",
                evidence={"coverage_pct": coverage_pct},
            ))

        # Build audit recommendation
        audit_rec = Recommendation(
            recommendation_id=f"audit:{campaigns[0].client}:{campaigns[0].marketplace}",
            recommendation_type="account_audit_complete",
            reason_codes=_audit_reason_codes(health_score, risk_flags),
            evidence={
                "client": campaigns[0].client,
                "marketplace": campaigns[0].marketplace,
                "campaign_count": len(aggregated),
                "total_spend": round(total_spend, 2),
                "total_sales": round(total_sales, 2),
                "overall_acos": overall_acos,
                "acos_target": acos_target,
                "budget_utilization": round(budget_util, 3),
                "efficient_spend_pct": efficiency_pct,
                "wasteful_spend_pct": wasteful_pct,
                "health_score": health_score,
                "states": states,
                "stale_campaigns": stale_count,
                "avg_daily_spend": round(avg_daily_spend, 2),
            },
            expected_impact="account_health_visibility",
            uncertainty="low" if coverage_pct >= 50 else "high",
            metadata={"schema_version": "1.0.0", "analysis_type": "account_audit"},
        )
        recs.append(audit_rec)

        severity_counts = {}
        for f in risk_flags:
            severity_counts[f.severity] = severity_counts.get(f.severity, 0) + 1

        summary_parts = [
            f"Account audit: {len(aggregated)} campaigns,",
            f"${total_spend:.2f} spend, ${total_sales:.2f} sales.",
        ]
        if overall_acos is not None:
            summary_parts.append(f"ACoS {overall_acos}% (target {acos_target}%).")
        summary_parts.append(f"Health score: {health_score}/100.")
        summary_parts.append(f"Efficiency: {efficiency_pct}% of spend at/below target.")
        if risk_flags:
            summary_parts.append(f"Flags: {len(risk_flags)} ({severity_counts}).")

        return DecisionOutput(
            recommendations=recs,
            change_candidates=[],
            risk_flags=risk_flags,
            summary=" ".join(summary_parts),
            coverage_pct=coverage_pct,
            uncertainty="low" if coverage_pct >= 50 else "high",
        )


def _aggregate_by_campaign(rows: list[CanonicalCampaignRow]) -> dict[str, dict]:
    agg: dict[str, dict] = {}
    for r in rows:
        key = f"{r.client}:{r.marketplace}:{r.campaign_id}"
        if key not in agg:
            agg[key] = {
                "client": r.client, "marketplace": r.marketplace,
                "campaign_id": r.campaign_id, "campaign_name": r.campaign_name,
                "state": r.state, "budget": r.budget,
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


def _compute_health_score(
    *,
    overall_acos: float | None,
    acos_target: float,
    budget_util: float,
    efficiency_pct: float,
    wasteful_pct: float,
    stale_ratio: float,
) -> int:
    score = 50

    # ACoS component (±20)
    if overall_acos is not None and acos_target > 0:
        acos_ratio = overall_acos / acos_target
        if acos_ratio <= 0.8:
            score += 20
        elif acos_ratio <= 1.0:
            score += 10
        elif acos_ratio <= 1.3:
            score -= 5
        else:
            score -= 20

    # Efficiency component (±15)
    if efficiency_pct >= 70:
        score += 15
    elif efficiency_pct >= 50:
        score += 5
    elif efficiency_pct < 30:
        score -= 10

    # Waste component (±10)
    if wasteful_pct <= 10:
        score += 10
    elif wasteful_pct > 30:
        score -= 10

    # Budget utilization component (±5)
    if 0.5 <= budget_util <= 0.9:
        score += 5
    elif budget_util > 0.95 or budget_util < 0.2:
        score -= 5

    # Stale campaigns penalty
    if stale_ratio > 0.3:
        score -= 10
    elif stale_ratio > 0.1:
        score -= 5

    return max(0, min(100, score))


def _audit_reason_codes(health_score: int, risk_flags: list[RiskFlag]) -> list[str]:
    codes = []
    if health_score >= 75:
        codes.append("healthy_account")
    elif health_score >= 50:
        codes.append("moderate_health")
    else:
        codes.append("needs_attention")

    high_flags = sum(1 for f in risk_flags if f.severity == "high")
    if high_flags > 0:
        codes.append(f"{high_flags}_high_severity_flags")
    return codes
