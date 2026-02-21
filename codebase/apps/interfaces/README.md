# Interfaces Formatting Layer

## Purpose

Transport-specific output formatting for service results.
Business calculations stay in services; this layer only handles presentation.

## Formatters

| File | Purpose |
|---|---|
| `slack_formatter.py` | Slack block-kit formatting for DecisionOutput, ApprovalRecord, ContractEnvelope, health summaries. Includes approval action buttons. |
| `api_formatter.py` | Standard paginated list wrapper, error/success envelope helpers. |
| `csv_formatter.py` | CSV export for canonical campaigns, keywords, and recommendations with flattened evidence columns. |

## Rules

- No service imports — accept dataclass or dict inputs only.
- No business logic — formatting only.
- Keep formatters stateless.
