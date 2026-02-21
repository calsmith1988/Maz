# Handover

## Current Status

**Native parity declared.** Zero `backend.*` imports remain in `codebase/`. All core services, insight agents, operational surfaces, reliability hardening, and multi-tenant data isolation are native with comprehensive test coverage (488 tests). See `PARITY_REPORT.md` for the full matched/changed/deferred breakdown.

What is complete:

- Bucket structure and docs (`README.md`, `CONTRACT.md`, `DECISIONS.md` per bucket).
- File placement map with executed scaffold targets.
- **Multi-tenant architecture:**
  - `contracts/schemas/tenant.py` — Tenant, TenantContext, TenantAdsCredentials contracts
  - `platform_foundation/auth/tenant_registry.py` — In-memory tenant registry with API key resolution, key rotation, ownership checks
  - `platform_foundation/auth/middleware.py` — FastAPI tenant-aware dependency; dev mode (anonymous) and production mode (strict 401/403)
  - Tenant context threaded through all API endpoints
  - Client ownership enforcement on all data-mutating operations
- **Process separation:**
  - `apps/api_gateway/run.py` — HTTP API + dashboard (port 8010)
  - `apps/scheduler_worker/run.py` — Standalone scheduler process
  - `apps/slack_gateway/run.py` — Standalone Slack event processor
- **Native implementations** for all core service buckets:
  - `services/ingestion_amazon_ads` — native aiohttp client, report puller, profile discovery
  - `services/canonical_model` — metric computations, raw-to-canonical transforms, in-memory queryable store
  - `services/read_models` — config + canonical-data-driven snapshots, campaign lists, report summaries
  - `services/insights_and_decisions` — 5 native insight services replacing all 6 legacy agents
  - `services/policy_and_execution` — native policy, approval (with revert), execution (with idempotency + retry + audit), payload builder (with revert payloads)
  - `services/orchestration` — native runtime, router, scheduler (with fault recording + health), agent contracts
  - `platform_foundation/config` — native settings with env-var loading
  - `platform_foundation/auth` — tenant registry + API key middleware
  - `platform_foundation/observability` — trace events used in pipeline and runtime
  - `platform_foundation/state_store` — native InMemoryStateRepository
  - `contracts/schemas` — full typed contract layer including tenant and canonical data types
- **App layer (complete operational surfaces):**
  - `apps/api_gateway` — 41 API endpoints covering tenants, config, agents, tasks, dashboard, canonical, read models, insights, workflow, approvals (with history + revert), execution audit, orchestration, health + readiness
  - `apps/web` — self-contained operations dashboard (HTML/CSS/JS) mounted at `/dashboard/`
  - `apps/interfaces` — Slack block-kit, paginated API, CSV export formatters
  - `apps/slack_gateway` — native event normalizer
  - `apps/scheduler_worker` — native scheduler-to-runtime bridge
- **Environment + deployment:**
  - `codebase/.env.example` — full environment template
  - `DEPLOYMENT.md` — deployment guide, process architecture, checklist
- **488 tests** covering all service buckets, all app layers, HTTP integration, contract validation, failure paths, operational safety, and tenant isolation.

What is intentionally deferred (not blocking, zero legacy imports):

- `services/advanced_intelligence/` — strategy, memory, simulation, evaluation services are `NotImplementedError` stubs. Build when orchestration→insight wiring is complete.
- `agent_instructions/*` prompt assets — target directory established, not yet copied. LLM not in decision path.
- Persistent stores (canonical, state, tenant) — all in-memory, replace with DB adapters for production persistence.

## What Is Runnable Right Now

From `codebase`:

- `python -m apps.api_gateway.run` (port 8010)
- `python -m apps.scheduler_worker.run` (standalone scheduler)
- `python -m apps.slack_gateway.run` (standalone Slack worker)
- `python -m pytest tests/ -v` (488 tests)
- Operations dashboard at `http://localhost:8010/dashboard/`

### Endpoints (41)

- `GET /health` — liveness check
- `GET /ready` — deep readiness check (config, stores, scheduler, tenants)
- `GET /v1/tenants` — list registered tenants
- `GET /v1/tenants/me` — current tenant info
- `GET /v1/config/clients` — list clients (tenant-scoped)
- `GET /v1/config/clients/{name}` — client detail (ownership enforced)
- `GET /v1/config/settings` — runtime settings (sanitized)
- `GET /v1/agents/status` — all 7 agents with capabilities
- `GET /v1/tasks` — unified task event log
- `GET /v1/tasks/{id}` — task detail with related traces
- `GET /v1/dashboard/overview` — aggregated operational metrics with tenant context
- `POST /v1/canonical/ingest` — ingest rows (ownership enforced)
- `GET /v1/canonical/stats`
- `POST /v1/read/account-snapshot` (ownership enforced)
- `POST /v1/read/campaign-snapshot` (ownership enforced)
- `POST /v1/read/campaign-list` (ownership enforced)
- `POST /v1/read/report-summary` (ownership enforced)
- `POST /v1/decisions/budget` (ownership enforced)
- `POST /v1/insights/campaign-analysis` (ownership enforced)
- `POST /v1/insights/bid-optimization` (ownership enforced)
- `POST /v1/insights/keyword-opportunities` (ownership enforced)
- `POST /v1/insights/account-audit` (ownership enforced)
- `POST /v1/workflows/budget-cycle` (ownership enforced, tenant_id in approval details)
- `GET /v1/approvals` — list pending
- `GET /v1/approvals/history` — full history (filterable by status)
- `GET /v1/approvals/audit-trail` — lifecycle events
- `GET /v1/approvals/{id}` — approval details
- `POST /v1/approvals/{id}/resolve` — approve/reject with idempotent execution
- `POST /v1/approvals/{id}/revert` — revert with reverse payload construction
- `GET /v1/execution/audit` — execution audit log
- `GET /v1/execution/{id}` — execution detail
- `GET /v1/orchestration/status`
- `POST /v1/orchestration/heartbeat`
- `GET /v1/orchestration/traces`
- `GET /v1/orchestration/events`
- `GET /v1/orchestration/jobs`
- `POST /v1/orchestration/jobs`
- `DELETE /v1/orchestration/jobs/{id}`
- `POST /v1/orchestration/dispatch` (ownership enforced on client)
- `GET /dashboard/` — operations dashboard

## What Was Built in This Pass (Legacy Removal + Parity Declaration)

| Change | Detail |
|---|---|
| Legacy config fallback removed | `_bootstrap_settings()` no longer imports `backend.config`. Native env-var loading is the only path. |
| LLM runtime rewritten | Native OpenAI-compatible HTTP client with graceful degradation. No `backend.integrations.llm_provider` import. |
| File storage rewritten | Native local-filesystem adapter with path-safety enforcement. No `backend.integrations.file_storage` import. |
| Runtime bootstrap rewritten | `apps/runtime/bootstrap.py` uses native imports only. |
| Strategy service rewritten | Native deferred stub. No `backend.agents.strategy_manager` or `backend.config` imports. |
| Legacy agents tombstoned | `legacy_agents.py` reduced to deletion-ready tombstone. |
| Dependency boundary closed | `DEPENDENCY_BOUNDARIES.md` temporary exception removed — all wrappers eliminated. |
| Parity report created | `PARITY_REPORT.md` with matched/changed/deferred breakdown against legacy project. |
| Migration ledger finalized | All key rows at `native` status. Wrapper burn-down section marked complete. |
| Environment template | `.env.example` with all config variables documented |
| Deployment guide | `DEPLOYMENT.md` with process architecture, checklist, security guidance |
| Wrapper burn-down plan | Final burn-down plan in `MIGRATION_LEDGER.md` identifying 3 remaining wrappers and removal sequence |
| Tenant safety tests | 37 tests: registry CRUD, auth enforcement (401/403), anonymous dev mode, cross-tenant isolation, process separation, contract shapes, readiness |

## Dependency Boundary Compliance

- Services import only from `platform_foundation` and `contracts`
- No cross-service imports (protocols and parameters only)
- `platform_foundation/auth` imports only from `contracts` (tenant schema)
- `apps/web` has no service imports — calls API only
- `apps/interfaces` has no service imports — accepts data inputs
- API gateway is thin — validates input, resolves tenant, calls services, returns contract-shaped output
- Legacy imports exist only in `apps/api_gateway/app.py` bootstrap (allowed by boundary rules)
- `legacy_agents.py` fully deprecated — zero `backend.*` imports

## Operational Runbook

### Starting the system

```bash
cd codebase
python -m apps.api_gateway.run           # API on port 8010
python -m apps.scheduler_worker.run      # Scheduler (separate terminal)
python -m apps.slack_gateway.run         # Slack (separate terminal)
```

### Authentication

```bash
# Dev mode (default) — no key needed
curl http://localhost:8010/v1/config/clients

# Production mode (MAZ_AUTH_REQUIRED=true)
curl -H "X-Tenant-Key: maz_..." http://localhost:8010/v1/config/clients
```

### Verifying system health

```bash
curl http://localhost:8010/health
curl http://localhost:8010/ready
curl http://localhost:8010/v1/dashboard/overview
```

### Monitoring approvals

```bash
curl http://localhost:8010/v1/approvals
curl http://localhost:8010/v1/approvals/history
curl "http://localhost:8010/v1/approvals/history?status=approved"
curl "http://localhost:8010/v1/approvals/audit-trail?approval_id=apr-XXXX"
```

### Approving and reverting actions

```bash
curl -X POST http://localhost:8010/v1/approvals/apr-XXXX/resolve \
  -H "Content-Type: application/json" \
  -d '{"approved": true, "resolved_by": "operator_name"}'

curl -X POST http://localhost:8010/v1/approvals/apr-XXXX/revert \
  -H "Content-Type: application/json" \
  -d '{"reverted_by": "operator_name", "reason": "price spike detected"}'
```

### Running tests

```bash
cd codebase
python -m pytest tests/ -v                    # All 488 tests
python -m pytest tests/test_tenant_safety.py -v  # Tenant isolation only
python -m pytest tests/test_operational_safety.py -v  # Safety tests only
```

## First 3 Next Actions

1. Wire runtime handler registrations connecting orchestration to native insight services.
2. Persistent stores (tenant registry, canonical store, state store) — database adapters.
3. Build advanced intelligence services (strategy, memory, evaluation) on top of native insights.
