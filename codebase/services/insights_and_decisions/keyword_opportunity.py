"""
Native keyword/ASIN opportunity service (replaces legacy keyword_researcher + asin_researcher).
Deterministic opportunity detection from keyword performance data (D-401).
Accepts canonical keyword rows as input — no cross-service imports.
"""

from __future__ import annotations

from contracts.schemas.canonical import CanonicalKeywordRow
from contracts.schemas.decision_output import DecisionOutput, RiskFlag
from contracts.schemas.recommendations import Recommendation

MINIMUM_CLICKS = 5
NEGATIVE_KEYWORD_SPEND_THRESHOLD = 10.0
NEGATIVE_KEYWORD_MIN_CLICKS = 10
PROMOTION_ACOS_RATIO = 0.7


class KeywordOpportunityService:
    """
    Deterministic keyword/ASIN opportunity analysis.
    - Identifies high-performers for match type promotion (broad -> exact)
    - Identifies wasteful keywords for negative keyword suggestions
    - Flags duplicate/overlapping keywords
    - Ranks opportunities by spend-weighted potential impact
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
                summary="No keyword data provided for opportunity analysis.",
                coverage_pct=coverage_pct,
                uncertainty="high",
            )

        recs: list[Recommendation] = []
        change_candidates: list[Recommendation] = []
        risk_flags: list[RiskFlag] = []

        promotions = 0
        negatives = 0
        holds = 0

        for kw in keywords:
            acos = (kw.spend / kw.sales) * 100 if kw.sales > 0 else None

            if kw.clicks < MINIMUM_CLICKS:
                holds += 1
                recs.append(_hold_rec(kw, acos, acos_target))
                continue

            if _is_promotion_candidate(kw, acos, acos_target):
                rec = _promotion_rec(kw, acos, acos_target)
                recs.append(rec)
                change_candidates.append(rec)
                promotions += 1
            elif _is_negative_candidate(kw, acos, acos_target):
                rec = _negative_rec(kw, acos, acos_target)
                recs.append(rec)
                change_candidates.append(rec)
                negatives += 1
                risk_flags.append(RiskFlag(
                    flag_id=f"{kw.keyword_id}:wasteful_keyword",
                    severity="medium",
                    reason=f"Keyword '{kw.keyword_text}' spent ${kw.spend:.2f} with poor returns",
                    evidence={"keyword_id": kw.keyword_id, "spend": kw.spend,
                              "sales": kw.sales, "acos": acos},
                ))
            else:
                holds += 1
                recs.append(_hold_rec(kw, acos, acos_target))

        # Detect duplicates (same keyword_text across different match types in same campaign)
        dupes = _find_duplicates(keywords)
        for dup_group in dupes:
            risk_flags.append(RiskFlag(
                flag_id=f"dup:{dup_group[0].campaign_id}:{dup_group[0].keyword_text}",
                severity="low",
                reason=f"Keyword '{dup_group[0].keyword_text}' exists in {len(dup_group)} match types",
                evidence={
                    "keyword_text": dup_group[0].keyword_text,
                    "match_types": [k.match_type for k in dup_group],
                    "campaign_id": dup_group[0].campaign_id,
                },
            ))

        if coverage_pct < 50.0:
            risk_flags.append(RiskFlag(
                flag_id="keyword_opp:low_coverage",
                severity="high",
                reason="Data coverage below minimum threshold",
                evidence={"coverage_pct": coverage_pct},
            ))

        # Sort change candidates by spend (highest potential impact first)
        change_candidates.sort(
            key=lambda r: r.evidence.get("spend", 0), reverse=True,
        )

        summary = (
            f"Analyzed {len(keywords)} keywords: "
            f"{promotions} promotion candidates, "
            f"{negatives} negative keyword candidates, "
            f"{holds} holds, "
            f"{len(dupes)} duplicate groups."
        )

        return DecisionOutput(
            recommendations=recs,
            change_candidates=change_candidates,
            risk_flags=risk_flags,
            summary=summary,
            coverage_pct=coverage_pct,
            uncertainty="low" if holds < len(keywords) * 0.8 else "medium",
        )


def _is_promotion_candidate(kw: CanonicalKeywordRow, acos: float | None, acos_target: float) -> bool:
    """Broad/phrase match with ACoS well below target -> promote to exact."""
    if kw.match_type == "EXACT":
        return False
    if acos is None:
        return False
    return acos <= acos_target * PROMOTION_ACOS_RATIO and kw.clicks >= MINIMUM_CLICKS


def _is_negative_candidate(kw: CanonicalKeywordRow, acos: float | None, acos_target: float) -> bool:
    """High spend with no/very poor conversions -> suggest negative."""
    if kw.spend < NEGATIVE_KEYWORD_SPEND_THRESHOLD:
        return False
    if kw.clicks < NEGATIVE_KEYWORD_MIN_CLICKS:
        return False
    if acos is None:
        return True  # spend with no sales
    return acos > acos_target * 2.0


def _promotion_rec(kw: CanonicalKeywordRow, acos: float | None, acos_target: float) -> Recommendation:
    return Recommendation(
        recommendation_id=f"{kw.client}:{kw.marketplace}:{kw.keyword_id}:promote",
        recommendation_type="keyword_promotion",
        reason_codes=["high_performance_broad_match", "acos_well_below_target"],
        evidence={
            "keyword_id": kw.keyword_id,
            "keyword_text": kw.keyword_text,
            "current_match_type": kw.match_type,
            "suggested_match_type": "EXACT",
            "campaign_id": kw.campaign_id,
            "marketplace": kw.marketplace,
            "impressions": kw.impressions,
            "clicks": kw.clicks,
            "spend": round(kw.spend, 2),
            "sales": round(kw.sales, 2),
            "orders": kw.orders,
            "acos": round(acos, 2) if acos is not None else None,
            "acos_target": acos_target,
        },
        expected_impact="capture_exact_match_efficiency",
        uncertainty="low",
        metadata={"schema_version": "1.0.0", "analysis_type": "keyword_opportunity"},
    )


def _negative_rec(kw: CanonicalKeywordRow, acos: float | None, acos_target: float) -> Recommendation:
    return Recommendation(
        recommendation_id=f"{kw.client}:{kw.marketplace}:{kw.keyword_id}:negative",
        recommendation_type="negative_keyword",
        reason_codes=["high_spend_poor_conversion"] if acos is not None else ["spend_without_sales"],
        evidence={
            "keyword_id": kw.keyword_id,
            "keyword_text": kw.keyword_text,
            "match_type": kw.match_type,
            "campaign_id": kw.campaign_id,
            "marketplace": kw.marketplace,
            "impressions": kw.impressions,
            "clicks": kw.clicks,
            "spend": round(kw.spend, 2),
            "sales": round(kw.sales, 2),
            "orders": kw.orders,
            "acos": round(acos, 2) if acos is not None else None,
            "acos_target": acos_target,
        },
        expected_impact="stop_wasteful_spend",
        uncertainty="low",
        metadata={"schema_version": "1.0.0", "analysis_type": "keyword_opportunity"},
    )


def _hold_rec(kw: CanonicalKeywordRow, acos: float | None, acos_target: float) -> Recommendation:
    return Recommendation(
        recommendation_id=f"{kw.client}:{kw.marketplace}:{kw.keyword_id}:opportunity",
        recommendation_type="hold",
        reason_codes=["within_expected_range" if kw.clicks >= MINIMUM_CLICKS else "insufficient_data"],
        evidence={
            "keyword_id": kw.keyword_id,
            "keyword_text": kw.keyword_text,
            "match_type": kw.match_type,
            "campaign_id": kw.campaign_id,
            "marketplace": kw.marketplace,
            "clicks": kw.clicks,
            "spend": round(kw.spend, 2),
            "acos": round(acos, 2) if acos is not None else None,
        },
        expected_impact="monitor",
        uncertainty="high" if kw.clicks < MINIMUM_CLICKS else "medium",
        metadata={"schema_version": "1.0.0", "analysis_type": "keyword_opportunity"},
    )


def _find_duplicates(keywords: list[CanonicalKeywordRow]) -> list[list[CanonicalKeywordRow]]:
    """Find keywords with the same text in the same campaign but different match types."""
    groups: dict[str, list[CanonicalKeywordRow]] = {}
    for kw in keywords:
        key = f"{kw.campaign_id}:{kw.keyword_text.lower()}"
        groups.setdefault(key, []).append(kw)
    return [g for g in groups.values() if len(g) > 1 and len({k.match_type for k in g}) > 1]
