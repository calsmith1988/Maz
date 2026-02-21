# Decisions

## D-601: Keep heartbeat as first-class capability

Heartbeat remains in architecture even when disabled operationally.

## D-602: Keep scheduler as product-ready

Retain scheduling with configurable templates and per-account overrides.

## D-603: Separate assistant routing from runtime execution

Intent/routing and workflow execution are distinct concerns to reduce coupling.

## D-604: Preserve operational traces

Keep structured trace events for debugging and UI timeline views.

## D-605: Handler protocol for business logic dispatch

The OrchestrationRuntime dispatches to registered handlers via a `TaskHandlerCallable` protocol.
This keeps orchestration separate from business logic buckets per DEPENDENCY_BOUNDARIES.md.
The app layer registers concrete handlers that bridge to business services.

## D-606: InMemoryStateRepository as default store

Native in-memory state store for task events, trace events, and thread context.
Sufficient for single-process deployments. Interface (`StateRepository`) supports
future SQL/Redis adapters without changing the runtime.

## D-607: Event normalization pattern for gateways

SlackWorker normalizes Slack-specific events into generic orchestration events.
This decouples the orchestration runtime from any specific transport (Slack, API, CLI).

## D-608: SchedulerWorker bridges scheduler to runtime

When a scheduled job fires, SchedulerWorker converts it to a `scheduled_task` event
and dispatches through the OrchestrationRuntime, ensuring all scheduled work gets
the same trace recording and handler dispatch as user-initiated requests.
