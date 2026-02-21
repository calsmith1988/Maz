# Runnable Status

## What is runnable now

- `codebase/apps/api_gateway/run.py`
  - starts a FastAPI app on port `8010`
  - **tenant-aware**: all `/v1/*` endpoints accept `X-Tenant-Key` header
  - `MAZ_AUTH_REQUIRED=true` enforces key on all business endpoints
  - `MAZ_AUTH_REQUIRED=false` (default) allows anonymous dev access
  - includes:
    - `GET /health` — liveness check (unauthenticated)
    - `GET /ready` — deep readiness check including tenant count (unauthenticated)
    - `GET /v1/tenants` — list registered tenants
    - `GET /v1/tenants/me` — current tenant info for the calling key
    - `GET /v1/config/clients` — list configured clients (scoped to tenant)
    - `GET /v1/config/clients/{name}` — client detail (tenant ownership enforced)
    - `GET /v1/config/settings` — runtime settings (no secrets)
    - `GET /v1/agents/status` — all 7 agents with capabilities and native status
    - `GET /v1/tasks` — unified task event log (filterable by correlation_id, event_type)
    - `GET /v1/tasks/{id}` — task detail with related traces
    - `GET /v1/dashboard/overview` — aggregated operational metrics + tenant context
    - `POST /v1/canonical/ingest` — ingest raw report rows (tenant ownership enforced)
    - `GET /v1/canonical/stats` — canonical store row counts
    - `POST /v1/read/account-snapshot` — config + canonical metrics (tenant ownership enforced)
    - `POST /v1/read/campaign-snapshot` — campaign-level snapshot
    - `POST /v1/read/campaign-list` — campaign list with summary aggregation
    - `POST /v1/read/report-summary` — bounded summary for UI/assistant
    - `POST /v1/decisions/budget` — returns full `DecisionOutput` (tenant ownership enforced)
    - `POST /v1/insights/campaign-analysis` — campaign health categorization
    - `POST /v1/insights/bid-optimization` — keyword bid adjustment recommendations
    - `POST /v1/insights/keyword-opportunities` — keyword promotion + negative suggestions
    - `POST /v1/insights/account-audit` — account health score + risk flags
    - `POST /v1/workflows/budget-cycle` — full pipeline path (tenant_id stored in approval details)
    - `GET /v1/approvals` — list pending
    - `GET /v1/approvals/history` — full approval history, filterable by status
    - `GET /v1/approvals/audit-trail` — approval lifecycle events
    - `GET /v1/approvals/{id}` — get details
    - `POST /v1/approvals/{id}/resolve` — approve/reject with idempotent execution dispatch
    - `POST /v1/approvals/{id}/revert` — revert approved action with reverse payload construction
    - `GET /v1/execution/audit` — execution audit log with before/after state
    - `GET /v1/execution/{id}` — single execution detail
    - `GET /v1/orchestration/status` — runtime health + heartbeat + job list
    - `POST /v1/orchestration/heartbeat` — trigger heartbeat check
    - `GET /v1/orchestration/traces` — query trace events
    - `GET /v1/orchestration/events` — query task events
    - `GET /v1/orchestration/jobs` — list scheduled jobs
    - `POST /v1/orchestration/jobs` — register a new scheduled job
    - `DELETE /v1/orchestration/jobs/{id}` — unregister a job
    - `POST /v1/orchestration/dispatch` — route and dispatch a message (tenant ownership enforced on client)
    - `GET /dashboard/` — operations dashboard (HTML, unauthenticated)

- `codebase/apps/scheduler_worker/run.py` — standalone scheduler worker process
- `codebase/apps/slack_gateway/run.py` — standalone Slack gateway worker process

- `python -m pytest tests/ -v`
  - **488 tests passing** across 19 test files

## Process Architecture

| Process | Entrypoint | Can run independently |
|---|---|---|
| API Gateway | `python -m apps.api_gateway.run` | Yes |
| Scheduler Worker | `python -m apps.scheduler_worker.run` | Yes |
| Slack Gateway | `python -m apps.slack_gateway.run` | Yes |

## Tenant Safety

| Feature | Implementation | Enforcement |
|---|---|---|
| API key auth | `X-Tenant-Key` header, SHA-256 hashed lookup | Middleware on all `/v1/*` |
| Dev/production modes | `MAZ_AUTH_REQUIRED` env var | False = anonymous OK, True = 401 without key |
| Client isolation | `assert_tenant_owns_client()` | All data endpoints check ownership |
| Tenant context | `TenantContext` threaded through handlers | Available to all endpoint logic |
| Key rotation | `TenantRegistry.rotate_api_key()` | Old key immediately invalidated |

## Web Dashboard

Accessible at `http://localhost:8010/dashboard/` when the API gateway is running.

Sections:
- **System Health** — status, client count, agent count
- **Canonical Data** — campaign and keyword row counts
- **Pending Approvals** — approval list with action types and descriptions
- **Scheduler** — job list with enabled/interval status
- **Clients** — table of clients with marketplaces, ACoS/TACoS targets, budget alert thresholds
- **Agent Status** — table of all 7 agents with service name, native status, capabilities, input type
- **Recent Traces** — latest trace events timeline

Auto-refreshes every 30 seconds. No external dependencies (self-contained HTML/CSS/JS).

## Interfaces Formatting Layer

| Formatter | File | Purpose |
|---|---|---|
| Slack | `apps/interfaces/slack_formatter.py` | Block-kit formatting for DecisionOutput, ApprovalRecord, ContractEnvelope, health summary |
| API | `apps/interfaces/api_formatter.py` | Paginated list wrapper, error/success envelopes |
| CSV | `apps/interfaces/csv_formatter.py` | Export canonical campaigns, keywords, recommendations to CSV |

## Operational Safety

| Feature | Implementation | Coverage |
|---|---|---|
| Execution idempotency | Unique `execution_id` per dispatch; idempotency keys prevent duplicate writes | `test_operational_safety.py` |
| Execution retry | Transient errors retried up to 2× with exponential backoff | `test_operational_safety.py` |
| Execution audit | Every execution recorded with before/after state, timestamp | `test_operational_safety.py` |
| Approval revert | `approved` → `reverted` transition; reverse payload construction | `test_operational_safety.py` |
| Approval history | Full history and audit trail (create/resolve/revert lifecycle events) | `test_operational_safety.py` |
| Revert payloads | `build_revert_payload()` for budget/bid/state changes | `test_operational_safety.py` |
| Scheduler faults | Callback failures recorded; `health()` reports failure rate | `test_operational_safety.py` |
| Readiness check | `GET /ready` verifies config, stores, scheduler, engine, tenants | `test_operational_safety.py` |
| Tenant isolation | API key auth, client ownership enforcement, cross-tenant 403 | `test_tenant_safety.py` |

## Native vs wrapper status

### Fully native (no `backend.*` imports)

| Service | Files | Notes |
|---|---|---|
| `services/ingestion_amazon_ads/client.py` | Native aiohttp client | Region routing, OAuth, retry/backoff, v3 reporting, 425/429 |
| `services/ingestion_amazon_ads/report_puller_service.py` | Native workflow | request -> poll -> download returning IngestionResult |
| `services/ingestion_amazon_ads/profile_discovery.py` | Native discovery | Uses Profiles API via native client |
| `services/canonical_model/metrics.py` | Native metric computation | acos, cpc, ctr, cvr per CONTRACT.md definitions |
| `services/canonical_model/transform.py` | Native transforms | Raw-to-canonical rows with field mapping, quality metadata, anomaly detection |
| `services/canonical_model/store.py` | Native canonical store | In-memory queryable store with filtered queries and aggregation |
| `services/read_models/query_service.py` | Native query service | Config + canonical data via protocol DI |
| `services/read_models/report_generator_service.py` | Native summary builder | Returns ContractEnvelope with real metrics |
| `services/insights_and_decisions/decision_engine.py` | Native engine | Budget monitoring with coverage/significance gating |
| `services/insights_and_decisions/campaign_analysis.py` | Native service | Campaign health categorization |
| `services/insights_and_decisions/bid_optimization.py` | Native service | Keyword bid adjustments with ±30% clamping |
| `services/insights_and_decisions/keyword_opportunity.py` | Native service | Keyword promotion, negative suggestions, duplicate detection |
| `services/insights_and_decisions/account_audit.py` | Native service | Account health score, risk flags |
| `services/policy_and_execution/policy_engine.py` | Native engine | Two-stage guardrails |
| `services/policy_and_execution/approval_service.py` | Native service | Approval lifecycle with revert + audit trail |
| `services/policy_and_execution/execution_engine.py` | Native engine | Idempotency, retry, audit |
| `services/policy_and_execution/account_operator_service.py` | Native payload builder | Execution + revert payloads |
| `services/orchestration/runtime.py` | Native runtime | Event dispatch, handler protocol, trace recording |
| `services/orchestration/router.py` | Native router | Intent routing (7 agent types) |
| `services/orchestration/scheduler_service.py` | Native scheduler | Job lifecycle, fault recording, health |
| `services/orchestration/agent_contracts.py` | Native contracts | AgentTask/AgentResult |
| `platform_foundation/auth/tenant_registry.py` | Native auth | Tenant CRUD, API key lookup, ownership checks |
| `platform_foundation/auth/middleware.py` | Native middleware | FastAPI dependency for tenant context |
| `apps/api_gateway/app.py` | Native gateway | 41 API endpoints + tenant auth + dashboard |
| `apps/web/*` | Native dashboard | Self-contained HTML operations dashboard |
| `apps/interfaces/*` | Native formatters | Slack, API, CSV |
| `apps/slack_gateway/worker.py` | Native worker | Event normalizer |
| `apps/scheduler_worker/worker.py` | Native worker | Bridges scheduler to runtime |
| `platform_foundation/config/settings.py` | Native config | NativeSettings, env-var loading |
| `platform_foundation/llm_runtime/provider.py` | Native LLM runtime | OpenAI-compatible HTTP client with graceful degradation |
| `platform_foundation/storage/file_storage.py` | Native file storage | Local-filesystem adapter with path-safety enforcement |
| `platform_foundation/observability/tracing.py` | Native tracing | build_trace_event |
| `platform_foundation/state_store/repository.py` | Native state store | InMemoryStateRepository |
| `contracts/schemas/*` | All contract types | Full typed contract layer including tenant contracts |

### Remaining wrappers

**None.** All legacy wrappers have been replaced with native implementations. Zero `backend.*` imports remain.

## Architecture compliance

- **No service imports another service** — uses protocols and parameter passing
- **Zero `backend.*` imports in entire `codebase/`** — verified via ripgrep
- **Insights bucket has no execution logic** — recommends only, never executes
- **API gateway is thin** — validates input, calls services, returns contract-shaped output
- **Tenant isolation enforced at API layer** — middleware + ownership checks
- **Business logic stays in services** — dashboard and interfaces only format data
- **`platform_foundation` imports only from `contracts`** — verified clean
- **`contracts` has internal imports only** — verified clean

## Test coverage

| File | Tests | What it covers |
|---|---|---|
| `test_budget_cycle.py` | 37 | Decision engine, policy engine, approval service, E2E workflow |
| `test_pipeline_http.py` | 18 | HTTP integration: health, read model, decision, workflow, approvals |
| `test_orchestration.py` | 56 | Router, state store, runtime, scheduler, agent contracts |
| `test_orchestration_http.py` | 16 | HTTP: status, heartbeat, traces, jobs CRUD, dispatch, events |
| `test_canonical_model.py` | 38 | Transforms, store, metrics, contract shapes |
| `test_canonical_http.py` | 15 | HTTP: canonical ingest, stats, campaign snapshot/list |
| `test_contracts_validation.py` | 27 | Envelope contract fields, metric definitions, canonical rows |
| `test_ingestion.py` | 19 | Region routing, headers, retry config, contracts |
| `test_ingestion_reliability.py` | 17 | Pull workflow success/timeout/failure, lifecycle |
| `test_read_models.py` | 29 | Account snapshots, campaign snapshots/lists, report generator |
| `test_execution_engine.py` | 7 | Success/failure execution, DI, audit refs |
| `test_insights_services.py` | 62 | Campaign analysis, bid optimization, keyword opportunity, account audit |
| `test_insights_http.py` | 16 | HTTP: all insight endpoints |
| `test_dashboard_api.py` | 20 | Config, agents, tasks, dashboard overview |
| `test_interfaces.py` | 24 | Slack/API/CSV formatters |
| `test_web_dashboard.py` | 6 | Dashboard HTML serving, standalone app |
| `test_operational_safety.py` | 47 | Idempotency, retry, revert, fault injection, readiness |
| `test_tenant_safety.py` | 37 | Tenant registry, auth enforcement, data isolation, process separation |
| `smoke/test_bucket_imports.py` | 1 | Basic import smoke |
| **Total** | **488** | |

## Next best implementation steps

1. Wire handler registrations connecting orchestration runtime to native insight services.
2. Persistent stores (tenant registry, canonical store, state store) — database adapters.
3. Build advanced intelligence services (strategy, memory, evaluation) on top of native insights.
4. Admin API for tenant CRUD operations.
5. CSV export API endpoints (using `apps/interfaces/csv_formatter`).
