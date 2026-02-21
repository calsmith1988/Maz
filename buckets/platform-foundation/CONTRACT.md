# Contract

## Config

- All buckets read validated config via platform API, not raw files.
- Environment secrets referenced by env var name, not hardcoded values.

## State Store

- Bucket services use state abstractions, not direct table coupling.
- Audit/event history is immutable append-first where feasible.

## Observability

- Every workflow emits traceable events with correlation IDs.
- Error paths include actionable metadata.

## Fallbacks

- Fallback strategy must be explicit and observable (attempted, succeeded, failed).
