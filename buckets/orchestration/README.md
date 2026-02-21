# Orchestration

## Purpose

Coordinate request routing, background workflows, schedules, thread context, heartbeat checks, and operational status.

## Owns

- Assistant routing layer (intent -> tool/workflow).
- Runtime workflow layer (state transitions, chaining, retries).
- Scheduled job dispatch.
- Heartbeat routines.
- Thread/context continuity.
- Trace event timeline for observability.

## Keep From Current Codebase

- Background execution with thread status updates.
- Report-pull chaining before analysis when data is stale.
- Scheduler support with timezone awareness.
- Heartbeat capability (can be disabled by config, but feature retained).
