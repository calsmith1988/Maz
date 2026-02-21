# Migration Notes From Current Codebase

This file identifies what to port first so you keep known-good behavior while refactoring structure.

## Port First (high confidence)

- Amazon Ads integration patterns:
  - OAuth refresh
  - report request/poll/download
  - region routing and endpoint mapping
  - duplicate/rate-limit handling
- Approval workflow patterns:
  - create approval
  - resolve approval
  - optional revert
- Thread context persistence and status replies
- Scheduler loading/timezone behavior

## Port With Refactor

- Monolithic orchestrator logic:
  - split intent routing from runtime workflow execution
- Agent classes that mix deterministic logic with prompt-heavy logic
- API server endpoints that currently combine transport + business logic

## Keep As Baseline Until Replaced

- SQLite state model for tasks/approvals/audit/traces
- Existing fallback strategy for LLM provider/model
- Existing reporting defaults and date-offset behavior

## Known Pitfalls Already Solved (do not regress)

1. Wrong Amazon API assumptions:
   - Preserve tested `/adsApi/v1/*` usage where it currently works.
2. US-only endpoint assumptions:
   - Keep NA/EU/FE routing.
3. LLM context overload:
   - Keep summary/read-model strategy; do not feed raw large datasets.
4. Weak error observability:
   - Keep structured trace/audit events.
