"""
Native bid optimization service (replaces legacy bid_optimizer agent).
Deterministic bid adjustment recommendations based on keyword/target performance (D-401).
Accepts canonical keyword rows as input — no cross-service imports.
"""

from __future__ import annotations

from contracts.schemas.canonical import CanonicalKeywordRow
from contracts.schemas.decision_output import DecisionOutput, RiskFlag
from contracts.schemas.recommendations import Recommendation

MINIMUM_CLICKS = 8
MINIMUM_IMPRESSIONS = 100
BID_FLOOR = 0.02
BID_CEILING = 100.0
MAX_BID_CHANGE_PCT = 0.30


class BidOptimizationService:
    """
    Deterministic bid optimization logic.
    Calculates suggested bid adjustments using target ACoS:
      suggested_bid = current_cpc * (target_acos / actual_acos)
    Clamped to prevent extreme changes (max ±30% per cycle).
    """

    async def analyze(
        self,
        keywords: list[CanonicalKeywordRow],
        *,
        acos_target: float = 25.0,
        coverage_pct: float = 100.0,
    ) -> DecisionOutput:
        if not keywords:
            return DecisionOutput(
                summary="No keyword data provided for bid optimization.",
                coverage_pct=coverage_pct,
                uncertainty="high",
            )

        recs: list[Recommendation] = []
        change_candidates: list[Recommendation] = []
        risk_flags: list[RiskFlag] = []

        increase_count = 0
        decrease_count = 0
        hold_count = 0
        low_volume_count = 0

        for kw in keywords:
            agg = _keyword_metrics(kw)

            if agg["clicks"] < MINIMUM_CLICKS:
                low_volume_count += 1
                rec = _low_volume_rec(kw, agg, acos_target)
                recs.append(rec)
                if agg["spend"] > 0 and agg["sales"] == 0 and agg["clicks"] >= 3:
                    risk_flags.append(RiskFlag(
                        flag_id=f"{kw.keyword_id}:spend_no_conversion",
                        severity="medium",
                        reason=f"Keyword spent ${agg['spend']:.2f} with no conversions",
                        evidence={"keyword_id": kw.keyword_id, "spend": agg["spend"], "clicks": agg["clicks"]},
                    ))
                continue

            actual_acos = agg["acos"]
            current_cpc = agg["cpc"]
            current_bid = kw.bid if kw.bid > 0 else current_cpc

            if actual_acos is None or current_cpc is None or current_cpc <= 0:
                hold_count += 1
                recs.append(_hold_rec(kw, agg, acos_target, "insufficient_metrics"))
                continue

            suggested_bid = _calculate_suggested_bid(current_bid, current_cpc, actual_acos, acos_target)

            if suggested_bid > current_bid * 1.01:
                rec = _bid_rec(kw, agg, acos_target, "bid_increase", current_bid, suggested_bid)
                recs.append(rec)
                change_candidates.append(rec)
                increase_count += 1
            elif suggested_bid < current_bid * 0.99:
                rec = _bid_rec(kw, agg, acos_target, "bid_decrease", current_bid, suggested_bid)
                recs.append(rec)
                change_candidates.append(rec)
                decrease_count += 1
            else:
                hold_count += 1
                recs.append(_hold_rec(kw, agg, acos_target, "bid_within_range"))

        if coverage_pct < 50.0:
            risk_flags.append(RiskFlag(
                flag_id="bid_opt:low_coverage",
                severity="high",
                reason="Data coverage below minimum threshold",
                evidence={"coverage_pct": coverage_pct},
            ))

        summary_parts = [
            f"Analyzed {len(keywords)} keywords/targets:",
            f"{increase_count} bid increases,",
            f"{decrease_count} bid decreases,",
            f"{hold_count} holds,",
            f"{low_volume_count} low-volume.",
        ]

        return DecisionOutput(
            recommendations=recs,
            change_candidates=change_candidates,
            risk_flags=risk_flags,
            summary=" ".join(summary_parts),
            coverage_pct=coverage_pct,
            uncertainty="low" if low_volume_count < len(keywords) * 0.5 else "medium",
        )


def _keyword_metrics(kw: CanonicalKeywordRow) -> dict:
    acos = round((kw.spend / kw.sales) * 100, 2) if kw.sales > 0 else None
    cpc = round(kw.spend / kw.clicks, 4) if kw.clicks > 0 else None
    ctr = round((kw.clicks / kw.impressions) * 100, 4) if kw.impressions > 0 else None
    cvr = round((kw.orders / kw.clicks) * 100, 4) if kw.clicks > 0 else None
    return {
        "impressions": kw.impressions, "clicks": kw.clicks,
        "spend": kw.spend, "sales": kw.sales, "orders": kw.orders,
        "acos": acos, "cpc": cpc, "ctr": ctr, "cvr": cvr,
        "bid": kw.bid,
    }


def _calculate_suggested_bid(
    current_bid: float, current_cpc: float, actual_acos: float, target_acos: float,
) -> float:
    if actual_acos <= 0:
        return current_bid

    ratio = target_acos / actual_acos
    raw_suggested = current_cpc * ratio

    max_increase = current_bid * (1 + MAX_BID_CHANGE_PCT)
    min_decrease = current_bid * (1 - MAX_BID_CHANGE_PCT)

    clamped = max(min(raw_suggested, max_increase), min_decrease)
    clamped = max(min(clamped, BID_CEILING), BID_FLOOR)
    return round(clamped, 4)


def _bid_rec(
    kw: CanonicalKeywordRow, agg: dict, acos_target: float,
    rec_type: str, current_bid: float, suggested_bid: float,
) -> Recommendation:
    return Recommendation(
        recommendation_id=f"{kw.client}:{kw.marketplace}:{kw.keyword_id}:bid",
        recommendation_type=rec_type,
        reason_codes=[
            "acos_below_target_with_volume" if rec_type == "bid_increase" else "acos_above_target",
        ],
        evidence={
            "keyword_id": kw.keyword_id,
            "keyword_text": kw.keyword_text,
            "match_type": kw.match_type,
            "campaign_id": kw.campaign_id,
            "marketplace": kw.marketplace,
            "current_bid": current_bid,
            "suggested_bid": suggested_bid,
            "bid_delta": round(suggested_bid - current_bid, 4),
            **agg,
        },
        expected_impact="capture_additional_volume" if rec_type == "bid_increase" else "reduce_wasteful_spend",
        uncertainty="low",
        metadata={"schema_version": "1.0.0", "analysis_type": "bid_optimization"},
    )


def _hold_rec(
    kw: CanonicalKeywordRow, agg: dict, acos_target: float, reason: str,
) -> Recommendation:
    return Recommendation(
        recommendation_id=f"{kw.client}:{kw.marketplace}:{kw.keyword_id}:bid",
        recommendation_type="hold",
        reason_codes=[reason],
        evidence={
            "keyword_id": kw.keyword_id,
            "keyword_text": kw.keyword_text,
            "match_type": kw.match_type,
            "campaign_id": kw.campaign_id,
            "marketplace": kw.marketplace,
            **agg,
        },
        expected_impact="stability",
        uncertainty="medium",
        metadata={"schema_version": "1.0.0", "analysis_type": "bid_optimization"},
    )


def _low_volume_rec(
    kw: CanonicalKeywordRow, agg: dict, acos_target: float,
) -> Recommendation:
    return Recommendation(
        recommendation_id=f"{kw.client}:{kw.marketplace}:{kw.keyword_id}:bid",
        recommendation_type="hold",
        reason_codes=["insufficient_click_volume"],
        evidence={
            "keyword_id": kw.keyword_id,
            "keyword_text": kw.keyword_text,
            "match_type": kw.match_type,
            "campaign_id": kw.campaign_id,
            "marketplace": kw.marketplace,
            **agg,
        },
        expected_impact="monitor",
        uncertainty="high",
        metadata={"schema_version": "1.0.0", "analysis_type": "bid_optimization"},
    )
