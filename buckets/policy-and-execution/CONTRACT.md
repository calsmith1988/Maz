# Contract

## Input

- Candidate recommendation/change objects.
- Policy config.
- Approval context (if required).

## Output

- Policy result (`allowed`, `blocked`, `needs_approval`, reason codes).
- Execution result (`success`, `failed`, details, before/after references).

## Enforcement

- No write executes without passing final pre-execution guardrails.
- All writes are idempotent.
- All writes emit auditable records.

## Revertability

When reversible actions are supported, execution must persist enough context to construct reverse operations.
