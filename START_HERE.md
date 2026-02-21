# Start Here

Use this order when building:

1. `buckets/contracts`
2. `buckets/platform-foundation`
3. `buckets/ingestion-amazon-ads`
4. `buckets/canonical-model`
5. `buckets/read-models`
6. `buckets/insights-and-decisions`
7. `buckets/policy-and-execution`
8. `buckets/orchestration`
9. `buckets/interfaces`
10. `buckets/advanced-intelligence`

## Cursor Working Pattern

- Give Cursor only the active bucket + `buckets/contracts`.
- Keep interfaces strict; avoid cross-bucket shortcuts.
- Update `DECISIONS.md` when you make architecture calls.
- If a contract changes, version it and note migration impact.

## Initial "must not regress" checks

- EU marketplace endpoint support exists.
- Reporting flow works (request, poll, download) with retries/backoff.
- LLM path uses summaries/read models instead of raw full report payloads.
- Approval + final pre-execution guardrails are enforced.
- Scheduler and heartbeat can run (even if heartbeat is currently disabled by config).
