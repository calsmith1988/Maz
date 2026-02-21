# Decisions

## D-501: Two-stage guardrails

Use pre-recommendation and pre-execution checks. Final gate is always pre-execution.

## D-502: Approval remains central

Keep human approval workflow for high-risk changes (bid/budget/state).

## D-503: Execution summaries over raw dumps

Return concise human summaries instead of raw payload dumps in user-facing channels.

## D-504: Idempotent execution dispatch

Every execution receives a unique `execution_id`. When an `idempotency_key` is provided (e.g. `approval-{id}`), duplicate dispatches return the cached result without re-executing. This prevents double-writes when approval resolution is retried.

## D-505: Execution audit with before/after state

Every execution is recorded in an audit log with: execution_id, action_type, correlation_id, success/error, before_state, requested_state, and timestamp. This satisfies CONTRACT.md's requirement that "all writes emit auditable records".

## D-506: Transient retry for execution

Transient errors (timeout, connection, 502, 503, 429) are retried up to 2 times with exponential backoff. Permanent errors (validation, auth, business logic) fail immediately. This matches the ingestion client's retry behavior.

## D-507: Revert support for reversible actions

Approved actions for budget_increase, bid_change, and campaign_state_change can be reverted. The AccountOperatorService constructs reverse payloads using the `before_state` captured during execution. This satisfies CONTRACT.md's requirement that "execution must persist enough context to construct reverse operations".

## D-508: Approval lifecycle audit trail

Every approval lifecycle event (created, approved, rejected, reverted) is recorded with timestamps. The audit trail is queryable by approval_id for forensic review.
