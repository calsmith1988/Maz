from contracts.schemas.policy import PolicyResult


class PolicyEngine:
    """
    Two-stage guardrails (D-501):
    - pre-recommendation: decides if a recommendation needs approval or is auto-allowed
    - pre-execution: final hard gate before any write dispatches
    """

    ACTIONABLE_TYPES_REQUIRING_APPROVAL = frozenset({
        "budget_increase_candidate",
        "budget_hold_or_reduce_candidate",
        "bid_change",
        "bid_increase",
        "bid_decrease",
        "campaign_state_change",
        "campaign_pause_candidate",
        "negative_keyword",
        "keyword_promotion",
    })

    def evaluate_recommendation(self, rec: dict) -> PolicyResult:
        rec_type = str(rec.get("recommendation_type", rec.get("action_type", "")))

        if rec_type in self.ACTIONABLE_TYPES_REQUIRING_APPROVAL:
            return PolicyResult(
                allowed=True,
                blocked=False,
                needs_approval=True,
                reason_codes=["requires_human_approval"],
            )

        return PolicyResult(
            allowed=True,
            blocked=False,
            needs_approval=False,
            reason_codes=[],
        )

    def evaluate_execution(self, action: dict) -> PolicyResult:
        action_type = str(action.get("action_type", ""))
        has_execution = isinstance(action.get("execution"), dict)

        if not has_execution:
            return PolicyResult(
                allowed=False,
                blocked=True,
                reason_codes=["missing_execution_payload"],
            )
        if not action_type:
            return PolicyResult(
                allowed=False,
                blocked=True,
                reason_codes=["missing_action_type"],
            )
        return PolicyResult(
            allowed=True,
            blocked=False,
            reason_codes=[],
        )
