from contracts.schemas.decision_output import DecisionOutput, RiskFlag
from contracts.schemas.recommendations import Recommendation

MINIMUM_COVERAGE_PCT = 50.0
MINIMUM_CLICK_VOLUME = 10


class DecisionEngine:
    """
    Deterministic-first recommendation engine (D-401).
    Returns a full DecisionOutput matching insights-and-decisions/CONTRACT.md:
      recommendations[], change_candidates[], risk_flags[], summary.
    Applies significance gating (D-402) and explainability (D-403).
    """

    async def evaluate(
        self, feature_payload: dict, *, coverage_pct: float = 100.0
    ) -> DecisionOutput:
        client = str(feature_payload.get("client", "unknown"))
        marketplace = str(feature_payload.get("marketplace", "unknown"))
        campaign = str(feature_payload.get("campaign", "unknown"))

        current_budget = float(feature_payload.get("current_budget", 0.0) or 0.0)
        spend = float(feature_payload.get("spend", 0.0) or 0.0)
        sales = float(feature_payload.get("sales", 0.0) or 0.0)
        clicks = int(feature_payload.get("clicks", 0) or 0)
        acos_target = float(feature_payload.get("acos_target", 25.0) or 25.0)

        acos = ((spend / sales) * 100.0) if sales > 0 else 999.0
        budget_exhausted = current_budget > 0 and spend >= current_budget * 0.99

        risk_flags: list[RiskFlag] = []
        reason_codes: list[str] = []
        recommendation_type = "hold"
        expected_impact = "stability"
        uncertainty = "medium"
        suggested_budget = current_budget

        # ------------------------------------------------------------------
        # D-402: significance / coverage gating
        # ------------------------------------------------------------------
        if coverage_pct < MINIMUM_COVERAGE_PCT:
            risk_flags.append(RiskFlag(
                flag_id=f"{client}:{marketplace}:{campaign}:low_coverage",
                severity="high",
                reason="Data coverage below minimum threshold",
                evidence={"coverage_pct": coverage_pct, "threshold": MINIMUM_COVERAGE_PCT},
            ))
            reason_codes.append("insufficient_data_coverage")
            uncertainty = "high"
            return self._build_output(
                client, marketplace, campaign,
                recommendation_type="hold",
                reason_codes=reason_codes,
                expected_impact="stability",
                uncertainty=uncertainty,
                suggested_budget=suggested_budget,
                current_budget=current_budget,
                spend=spend, sales=sales, clicks=clicks,
                acos=acos, acos_target=acos_target,
                budget_exhausted=budget_exhausted,
                risk_flags=risk_flags,
                coverage_pct=coverage_pct,
            )

        if clicks < MINIMUM_CLICK_VOLUME:
            risk_flags.append(RiskFlag(
                flag_id=f"{client}:{marketplace}:{campaign}:low_volume",
                severity="medium",
                reason="Click volume below significance threshold",
                evidence={"clicks": clicks, "threshold": MINIMUM_CLICK_VOLUME},
            ))
            reason_codes.append("insufficient_click_volume")
            uncertainty = "high"
        else:
            if budget_exhausted and acos <= acos_target:
                recommendation_type = "budget_increase_candidate"
                expected_impact = "capture_additional_profitable_volume"
                reason_codes.extend(["budget_exhausted", "acos_at_or_below_target"])
                increment = 10.0 if acos <= max(acos_target - 10.0, 1.0) else 5.0
                suggested_budget = round(current_budget + increment, 2)
                uncertainty = "low"
            elif acos > acos_target * 1.2:
                recommendation_type = "budget_hold_or_reduce_candidate"
                expected_impact = "protect_spend_efficiency"
                reason_codes.extend(["acos_above_target"])
                uncertainty = "low" if sales > 0 else "medium"
            else:
                reason_codes.append("within_expected_range")
                uncertainty = "medium"

        return self._build_output(
            client, marketplace, campaign,
            recommendation_type=recommendation_type,
            reason_codes=reason_codes,
            expected_impact=expected_impact,
            uncertainty=uncertainty,
            suggested_budget=suggested_budget,
            current_budget=current_budget,
            spend=spend, sales=sales, clicks=clicks,
            acos=acos, acos_target=acos_target,
            budget_exhausted=budget_exhausted,
            risk_flags=risk_flags,
            coverage_pct=coverage_pct,
        )

    # ------------------------------------------------------------------

    @staticmethod
    def _build_output(
        client: str,
        marketplace: str,
        campaign: str,
        *,
        recommendation_type: str,
        reason_codes: list[str],
        expected_impact: str,
        uncertainty: str,
        suggested_budget: float,
        current_budget: float,
        spend: float,
        sales: float,
        clicks: int,
        acos: float,
        acos_target: float,
        budget_exhausted: bool,
        risk_flags: list[RiskFlag],
        coverage_pct: float,
    ) -> DecisionOutput:
        rec = Recommendation(
            recommendation_id=f"{client}:{marketplace}:{campaign}:budget",
            recommendation_type=recommendation_type,
            reason_codes=reason_codes,
            evidence={
                "client": client,
                "marketplace": marketplace,
                "campaign": campaign,
                "current_budget": current_budget,
                "spend": spend,
                "sales": sales,
                "clicks": clicks,
                "acos": round(acos, 2),
                "acos_target": acos_target,
                "budget_exhausted": budget_exhausted,
                "suggested_budget": suggested_budget,
            },
            expected_impact=expected_impact,
            uncertainty=uncertainty,
            metadata={"schema_version": "1.0.0"},
        )

        actionable = recommendation_type not in ("hold",)
        change_candidates = [rec] if actionable else []

        summary_parts = [f"{campaign} ({marketplace}):"]
        if recommendation_type == "budget_increase_candidate":
            summary_parts.append(
                f"Budget exhausted at ${spend:.0f}/{current_budget:.0f} "
                f"with ACoS {acos:.1f}% (target {acos_target:.0f}%). "
                f"Recommend increase to ${suggested_budget:.0f}."
            )
        elif recommendation_type == "budget_hold_or_reduce_candidate":
            summary_parts.append(
                f"ACoS {acos:.1f}% exceeds target {acos_target:.0f}% by >{20}%. "
                f"Recommend hold or reduce."
            )
        elif "insufficient_click_volume" in reason_codes:
            summary_parts.append(
                f"Only {clicks} clicks — below significance threshold. Monitor."
            )
        elif "insufficient_data_coverage" in reason_codes:
            summary_parts.append(
                f"Data coverage {coverage_pct:.0f}% below minimum. Monitor."
            )
        else:
            summary_parts.append(
                f"ACoS {acos:.1f}% within range of target {acos_target:.0f}%. Hold."
            )

        for flag in risk_flags:
            summary_parts.append(f"⚠ {flag.reason}")

        return DecisionOutput(
            recommendations=[rec],
            change_candidates=change_candidates,
            risk_flags=risk_flags,
            summary=" ".join(summary_parts),
            coverage_pct=coverage_pct,
            uncertainty=uncertainty,
        )
