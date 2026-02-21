# Contract

## Input

- User/system events (Slack/API/scheduler).
- Current state context.
- Routing metadata and config.

## Output

- Workflow dispatch decisions.
- Status updates/events.
- Trace records with stable event types.

## Required Runtime Features

- Scheduled tasks are deterministic and replayable.
- Heartbeat can run periodically and emit actionable events.
- Thread/context state is persisted and reloaded.

## Boundaries

- Orchestration does not own business metrics calculations.
- Orchestration does not bypass policy/execution gates.
