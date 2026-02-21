# Final Parity Report

**Date:** 2026-02-21
**Status:** Native parity declared. Zero `backend.*` imports remain.
**Tests:** 488 passing, 3 skipped, 0 failures.

---

## 1. Matched (behavior-equivalent with legacy project)

| Capability | Legacy source | Native replacement | Test coverage |
|---|---|---|---|
| **Amazon Ads v3 report flow** (request→poll→download) | `backend/integrations/amazon_ads.py` + `backend/agents/report_puller.py` | `services/ingestion_amazon_ads/client.py` + `report_puller_service.py` | `test_ingestion.py` (19), `test_ingestion_reliability.py` (17) |
| **Region endpoint routing** (NA/EU/FE) | `amazon_ads.py` endpoint map | `client.py` endpoint map (all 17 marketplaces) | `test_ingestion.py::TestRegionRouting` (7 tests), `test_ingestion_reliability.py::TestClientRegionSafety` |
| **OAuth2 token refresh** | `amazon_ads.py` auth header | `client.py` `_get_headers()` | `test_ingestion.py::TestClientHeaders` (4 tests) |
| **Retry/backoff on 425/429/5xx** | `amazon_ads.py` retry loop | `client.py` `RetryConfig` + `report_puller_service.py` | `test_ingestion_reliability.py::TestRetryConfiguration`, `test_operational_safety.py` (retry tests) |
| **Budget monitoring logic** | `backend/agents/budget_monitor.py` | `services/insights_and_decisions/decision_engine.py` | `test_budget_cycle.py::TestDecisionEngine` (11 tests), `test_insights_services.py::TestDecisionEngineRegression` (6 tests) |
| **Campaign analysis** | `backend/agents/campaign_analyst.py` | `services/insights_and_decisions/campaign_analysis.py` | `test_insights_services.py::TestCampaignAnalysis*` (10 tests), `test_insights_http.py` (3 tests) |
| **Bid optimization** | `backend/agents/bid_optimizer.py` | `services/insights_and_decisions/bid_optimization.py` | `test_insights_services.py::TestBidOptimization*` (10 tests), `test_insights_http.py` (3 tests) |
| **Keyword/ASIN research** | `backend/agents/keyword_researcher.py` + `asin_researcher.py` | `services/insights_and_decisions/keyword_opportunity.py` | `test_insights_services.py::TestKeywordOpportunity*` (9 tests), `test_insights_http.py` (3 tests) |
| **Account audit** | `backend/agents/account_auditor.py` | `services/insights_and_decisions/account_audit.py` | `test_insights_services.py::TestAccountAudit*` (13 tests), `test_insights_http.py` (5 tests) |
| **Policy engine** (two-stage guardrails) | `backend/core/approval.py` (inline checks) | `services/policy_and_execution/policy_engine.py` | `test_budget_cycle.py::TestPolicyEngine` (6 tests) |
| **Approval workflow** (create/resolve/list) | `backend/core/approval.py` | `services/policy_and_execution/approval_service.py` | `test_budget_cycle.py::TestApprovalService` (6 tests), `test_pipeline_http.py::TestApprovalEndpoints` (7 tests) |
| **Execution dispatch** | `backend/agents/account_operator.py` + `amazon_ads.py` | `services/policy_and_execution/execution_engine.py` + `account_operator_service.py` | `test_execution_engine.py` (7 tests), `test_pipeline_http.py::TestApprovalEndpoints::test_approve_triggers_execution` |
| **Scheduler + heartbeat** | `backend/core/scheduler.py` + `orchestrator.py` | `services/orchestration/scheduler_service.py` + `runtime.py` | `test_orchestration.py` (56 tests), `test_orchestration_http.py` (16 tests) |
| **Intent routing** | `backend/core/orchestrator.py` route logic | `services/orchestration/router.py` | `test_orchestration.py::TestRouter` |
| **Trace/audit recording** | `backend/core/task_queue.py` | `platform_foundation/state_store/repository.py` + `observability/tracing.py` | `test_orchestration.py::TestStateStore`, `test_pipeline_http.py::TestWorkflowEndpoint::test_workflow_includes_trace` |
| **Config loading** | `backend/config.py` + `config.yaml` | `platform_foundation/config/settings.py` + env vars | `test_pipeline_http.py` (all tests use `_setup_config`), `test_dashboard_api.py` |
| **Dashboard UI** | `frontend/src/*` | `apps/web/dashboard.py` + `static/index.html` | `test_web_dashboard.py` (6 tests) |
| **Slack event normalization** | `backend/integrations/slack_bot.py` | `apps/slack_gateway/worker.py` | `test_orchestration.py::TestSlackWorker` |
| **Report generation** (bounded summaries) | `backend/agents/report_generator.py` | `services/read_models/report_generator_service.py` | `test_read_models.py` (29 tests), `test_canonical_http.py::TestReportSummaryEndpoint` |
| **Profile discovery** | `fetch_profiles.py` | `services/ingestion_amazon_ads/profile_discovery.py` | `test_ingestion.py` |

## 2. Intentionally Changed (improved over legacy)

| Change | Legacy behavior | Native behavior | Reason |
|---|---|---|---|
| **Deterministic-first decisions** | LLM-prompted agent output (non-deterministic) | Rule-based `DecisionEngine` with coverage gating and significance checks | Reproducibility, testability, no LLM cost for core decisions |
| **Contract-shaped outputs** | Mixed dict/string agent returns | Typed `DecisionOutput`, `Recommendation`, `RiskFlag` dataclasses | Type safety, consistent API envelope format |
| **Canonical data layer** | Raw report parsing at query time | Structured `CanonicalStore` with pre-computed metrics | Separation of ingestion from query, enables aggregation |
| **Tenant isolation** | Single-tenant global config | Per-tenant API keys, client ownership enforcement, `TenantContext` threading | SaaS-readiness |
| **Process separation** | Single monolith process (`backend/main.py`) | Three independent entrypoints (API, scheduler, Slack) | Scalability, independent deployment, fault isolation |
| **Idempotent execution** | Fire-and-forget API calls | Unique `execution_id`, `idempotency_key` dedup, retry with backoff | Prevents duplicate budget changes on re-approval |
| **Approval revert** | No revert mechanism | `revert()` method + reverse payload construction | Operational safety for production budget management |
| **Execution audit** | No audit trail | Before/after state, correlation tracking, full audit log | Compliance, debugging, trust |
| **Scheduler fault recording** | Silent failures | Error logging, `health()` endpoint, failure rate tracking | Operational visibility |
| **Auth middleware** | No authentication | API key auth with dev/production modes | Security baseline for SaaS |
| **ASIN + keyword merged** | Two separate agents (`asin_researcher.py`, `keyword_researcher.py`) | Single `KeywordOpportunityService` handling both | Same canonical row type, reduces duplication |
| **Config from env vars** | YAML config file | Environment variables with `NativeSettings` | 12-factor app pattern, container-friendly |
| **LLM graceful degradation** | Crash if LLM provider unavailable | Returns `[LLM not configured]` stub when no API key set | All core paths work without LLM |
| **File storage path safety** | Legacy `FileStorage` class | Native `ScopedFileStorage` with directory sandboxing and traversal prevention | Security hardening |

## 3. Deferred (not yet built, non-blocking)

| Capability | Legacy source | Status | Impact | Plan |
|---|---|---|---|---|
| **Strategy review** (cross-agent alignment) | `backend/agents/strategy_manager.py` | Native stub (`NotImplementedError`) | None — this was an LLM meta-agent, not in daily operation | Build when orchestration→insight wiring is complete |
| **Memory service** (context persistence) | Part of `strategy_manager.py` | `NotImplementedError` stub | None — not used in current production flows | Build alongside strategy service |
| **Simulation/forecasting** | Not implemented in legacy | `NotImplementedError` stub | None — planned future capability | Build when evaluation framework exists |
| **Evaluation/replay** | Not implemented in legacy | `NotImplementedError` stub | None — planned future capability | Build when historical snapshot storage exists |
| **Prompt asset migration** | `agent_instructions/*` files | Target directory established | None — LLM not in decision path | Copy when LLM features activate |
| **Persistent canonical store** | In-memory (both legacy and native) | In-memory `CanonicalStore` | Data resets on restart | Replace with SQL/warehouse adapter |
| **Persistent state store** | SQLite in legacy | In-memory `InMemoryStateRepository` | Data resets on restart | Replace with Redis/SQLite adapter |
| **Persistent tenant registry** | N/A (single-tenant in legacy) | In-memory `TenantRegistry` | Tenants reset on restart | Replace with database-backed store |
| **Architecture docs** | `ARCHITECTURE.md` | Folder created, content pending | Documentation only | Write as maintenance task |

## Verification Summary

| Check | Result |
|---|---|
| `backend.*` imports in `codebase/` | **0** (verified via ripgrep) |
| Tests passing | **488** (0 failures, 3 skipped) |
| EU marketplace support | Matched — 9 EU codes in endpoint map, tested |
| Report flow (request→poll→download) | Matched — full lifecycle with retry/backoff |
| LLM containment (summaries, not raw data) | Matched — `ReadModelQueryService` and `ReportGeneratorService` produce bounded envelopes |
| Approval + pre-execution guardrails | Matched + improved — revert, audit trail, idempotency added |
| Scheduler + heartbeat | Matched + improved — fault recording, health endpoint |
| Traceability | Matched — trace events in pipeline, runtime, and state store |
| Dependency boundary compliance | Verified — no cross-service imports, protocols used for DI |
