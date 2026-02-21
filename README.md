# SaaS Rebuild Scaffold

This folder is a clean-start architecture scaffold for rebuilding Maz as a SaaS platform without losing hard-earned lessons from the current codebase.

## Purpose

- Enforce strict boundaries between buckets.
- Keep Cursor context focused by working one bucket at a time.
- Preserve known-good operational behavior (Amazon Ads integration, approvals, scheduling, guardrails).
- Avoid repeating earlier mistakes (wrong API assumptions, oversized LLM prompts, missing region endpoints).

## Buckets Included

- `buckets/contracts`
- `buckets/ingestion-amazon-ads`
- `buckets/canonical-model`
- `buckets/read-models`
- `buckets/insights-and-decisions`
- `buckets/policy-and-execution`
- `buckets/orchestration`
- `buckets/interfaces`
- `buckets/platform-foundation`

Each bucket contains:

- `README.md` - scope and responsibilities
- `CONTRACT.md` - strict interface guarantees
- `DECISIONS.md` - key architecture decisions and lessons learned

## Non-Negotiables From Current Project

1. Amazon Ads:
   - Reporting uses v3 async reports.
   - Most write/query operations are currently implemented against `/adsApi/v1/*`.
2. Marketplace routing:
   - EU endpoints must be supported from day one, not US-only.
3. LLM safety:
   - Never stream raw high-volume report data directly into prompts.
   - Use summaries/read models/decision features to keep token usage bounded.
4. Reliability:
   - Keep retries/backoff/duplicate handling for report requests.
   - Keep fallback model/provider behavior.
5. Human control:
   - Destructive actions require approval and a final pre-execution policy gate.

## Suggested Working Style

- Build or modify one bucket at a time.
- Always include `buckets/contracts` in context when editing any bucket.
- Do not break contracts without versioning and migration notes.
