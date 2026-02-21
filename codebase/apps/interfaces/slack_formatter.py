"""
Slack block-kit formatter for contract-shaped outputs.
Business logic stays in services; this only handles presentation.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any


def format_decision_output(output: Any) -> list[dict]:
    """Format a DecisionOutput into Slack blocks."""
    blocks: list[dict] = []
    d = asdict(output) if hasattr(output, "__dataclass_fields__") else output

    summary = d.get("summary", "")
    if summary:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"*Summary*\n{summary}"}})

    recs = d.get("recommendations", [])
    if recs:
        blocks.append({"type": "divider"})
        for rec in recs[:5]:
            rec_type = rec.get("recommendation_type", "unknown")
            rec_id = rec.get("recommendation_id", "")
            impact = rec.get("expected_impact", "")
            uncertainty = rec.get("uncertainty", "")
            icon = _recommendation_icon(rec_type)
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": (
                    f"{icon} *{rec_type}*\n"
                    f"ID: `{rec_id}`\n"
                    f"Impact: {impact} | Uncertainty: {uncertainty}"
                )},
            })

    flags = d.get("risk_flags", [])
    if flags:
        blocks.append({"type": "divider"})
        flag_lines = [f"• *{f['severity']}* — {f['reason']}" for f in flags[:5]]
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*Risk Flags*\n" + "\n".join(flag_lines)},
        })

    return blocks


def format_approval(record: Any) -> list[dict]:
    """Format an ApprovalRecord for Slack."""
    d = asdict(record) if hasattr(record, "__dataclass_fields__") else record

    status = d.get("status", "unknown")
    icon = {"pending": ":hourglass:", "approved": ":white_check_mark:", "rejected": ":x:"}.get(status, ":grey_question:")

    blocks = [{
        "type": "section",
        "text": {"type": "mrkdwn", "text": (
            f"{icon} *Approval {d.get('approval_id', '')}*\n"
            f"Action: {d.get('action_type', '')}\n"
            f"Status: {status}\n"
            f"{d.get('description', '')}"
        )},
    }]

    if status == "pending":
        blocks.append({
            "type": "actions",
            "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": "Approve"},
                 "style": "primary", "action_id": f"approve_{d.get('approval_id', '')}"},
                {"type": "button", "text": {"type": "plain_text", "text": "Reject"},
                 "style": "danger", "action_id": f"reject_{d.get('approval_id', '')}"},
            ],
        })

    return blocks


def format_envelope(envelope: Any) -> list[dict]:
    """Format a ContractEnvelope for Slack."""
    d = asdict(envelope) if hasattr(envelope, "__dataclass_fields__") else envelope

    coverage = d.get("coverage_pct", 0)
    uncertainty = d.get("uncertainty", "unknown")
    payload = d.get("payload", {})

    text_parts = [f"Coverage: {coverage}% | Uncertainty: {uncertainty}"]
    for k, v in list(payload.items())[:8]:
        if isinstance(v, (int, float, str, bool)):
            text_parts.append(f"• *{k}*: {v}")

    return [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(text_parts)}}]


def format_health_summary(overview: dict) -> list[dict]:
    """Format the dashboard overview as a Slack summary."""
    blocks = [{
        "type": "section",
        "text": {"type": "mrkdwn", "text": (
            f":green_circle: *System Health*\n"
            f"Clients: {overview.get('clients', {}).get('count', 0)}\n"
            f"Agents: {overview.get('agents', {}).get('native', 0)} native\n"
            f"Canonical data: {overview.get('canonical_data', {}).get('campaigns', 0)} campaigns, "
            f"{overview.get('canonical_data', {}).get('keywords', 0)} keywords\n"
            f"Pending approvals: {overview.get('approvals', {}).get('pending_count', 0)}\n"
            f"Scheduled jobs: {overview.get('scheduler', {}).get('job_count', 0)}"
        )},
    }]
    return blocks


def _recommendation_icon(rec_type: str) -> str:
    icons = {
        "budget_increase_candidate": ":chart_with_upwards_trend:",
        "budget_hold_or_reduce_candidate": ":chart_with_downwards_trend:",
        "campaign_scale_candidate": ":rocket:",
        "campaign_efficiency_review": ":warning:",
        "campaign_pause_candidate": ":octagonal_sign:",
        "campaign_activation_review": ":mag:",
        "bid_increase": ":arrow_up:",
        "bid_decrease": ":arrow_down:",
        "keyword_promotion": ":star:",
        "negative_keyword": ":no_entry_sign:",
        "account_audit_complete": ":clipboard:",
        "hold": ":pause_button:",
    }
    return icons.get(rec_type, ":bulb:")
