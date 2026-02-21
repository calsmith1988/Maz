# Platform Foundation

## Purpose

Shared runtime primitives: config, persistence, observability, and reliability controls.

## Owns

- Config loading/validation.
- State storage adapters (tasks, approvals, traces, thread context).
- Logging, metrics, trace instrumentation.
- Retry/fallback utility patterns for service calls.

## Keep From Current Codebase

- Config-driven behavior (models/providers/schedules/security).
- SQLite-backed operational state as a baseline.
- Fallback behavior for LLM provider/model failures.
- Structured error handling and graceful degradation where possible.
