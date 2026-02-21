"""
Native execution and revert payload builder.
Converts approved action parameters into structured API call payloads
for the execution engine to dispatch.

Revert payloads reverse an executed action using the before_state
captured during execution — CONTRACT.md: "persist enough context
to construct reverse operations".
"""

from typing import Any


class AccountOperatorService:

    def build_execution_payload(
        self,
        *,
        action_type: str,
        profile_id: str,
        marketplace: str,
        parameters: dict[str, Any],
    ) -> dict[str, Any]:
        if action_type == "budget_increase":
            return {
                "action_type": "budget_increase",
                "execution": {
                    "method": "PUT",
                    "endpoint": "/v2/sp/campaigns",
                    "profile_id": profile_id,
                    "marketplace": marketplace,
                    "body": {
                        "campaign": parameters.get("campaign", ""),
                        "budget": parameters.get("budget"),
                        "previous_budget": parameters.get("previous_budget"),
                    },
                },
            }

        if action_type == "bid_change":
            return {
                "action_type": "bid_change",
                "execution": {
                    "method": "PUT",
                    "endpoint": "/v2/sp/targets",
                    "profile_id": profile_id,
                    "marketplace": marketplace,
                    "body": parameters,
                },
            }

        if action_type == "campaign_state_change":
            return {
                "action_type": "campaign_state_change",
                "execution": {
                    "method": "PUT",
                    "endpoint": "/v2/sp/campaigns",
                    "profile_id": profile_id,
                    "marketplace": marketplace,
                    "body": parameters,
                },
            }

        return {
            "action_type": action_type,
            "execution": {
                "method": "POST",
                "endpoint": "/v2/sp/campaigns",
                "profile_id": profile_id,
                "marketplace": marketplace,
                "body": parameters,
            },
        }

    def build_revert_payload(
        self,
        *,
        original_action_type: str,
        profile_id: str,
        marketplace: str,
        before_state: Any,
        execution_record: dict[str, Any],
    ) -> dict[str, Any] | None:
        """
        Construct a reverse-operation payload from the execution audit record.
        Returns None if the action type is not reversible.
        """
        if original_action_type == "budget_increase":
            if before_state is None:
                return None
            requested = execution_record.get("requested_state", {}) or {}
            return {
                "action_type": "budget_revert",
                "execution": {
                    "method": "PUT",
                    "endpoint": "/v2/sp/campaigns",
                    "profile_id": profile_id,
                    "marketplace": marketplace,
                    "body": {
                        "campaign": requested.get("campaign", ""),
                        "budget": before_state,
                        "previous_budget": requested.get("budget"),
                        "revert_of": execution_record.get("execution_id", ""),
                    },
                },
            }

        if original_action_type == "bid_change":
            if not isinstance(before_state, dict):
                return None
            return {
                "action_type": "bid_revert",
                "execution": {
                    "method": "PUT",
                    "endpoint": "/v2/sp/targets",
                    "profile_id": profile_id,
                    "marketplace": marketplace,
                    "body": {
                        **before_state,
                        "revert_of": execution_record.get("execution_id", ""),
                    },
                },
            }

        if original_action_type == "campaign_state_change":
            if not isinstance(before_state, dict):
                return None
            return {
                "action_type": "campaign_state_revert",
                "execution": {
                    "method": "PUT",
                    "endpoint": "/v2/sp/campaigns",
                    "profile_id": profile_id,
                    "marketplace": marketplace,
                    "body": {
                        **before_state,
                        "revert_of": execution_record.get("execution_id", ""),
                    },
                },
            }

        return None

    def is_reversible(self, action_type: str) -> bool:
        return action_type in ("budget_increase", "bid_change", "campaign_state_change")
