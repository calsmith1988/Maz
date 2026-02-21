# Migration Ledger

**Status: Native parity declared.** Zero `backend.*` imports remain in `codebase/`.

## Migration Table

| Legacy area/file | New target | Status | Type | Notes |
|---|---|---|---|---|
| `backend/integrations/amazon_ads.py` | `services/ingestion_amazon_ads/client.py` | **native** | rewrite | Native aiohttp client with region routing (NA/EU/FE), OAuth, retry/backoff, 425/429 handling, v3 report flow. |
| `backend/agents/report_puller.py` | `services/ingestion_amazon_ads/report_puller_service.py` | **native** | rewrite | Native request→poll→download workflow. Returns typed IngestionResult. |
| `fetch_profiles.py` | `services/ingestion_amazon_ads/profile_discovery.py` | **native** | rewrite | Native profile discovery via Profiles API. |
| `backend/config.py` | `platform_foundation/config/settings.py` | **native** | rewrite | NativeSettings with env-var loading. Legacy config fallback removed. |
| `backend/core/task_queue.py` | `platform_foundation/state_store/repository.py` | **native** | rewrite | InMemoryStateRepository for task events, trace events, thread context. |
| `backend/core/approval.py` | `services/policy_and_execution/approval_service.py` | **native** | rewrite | In-memory approval lifecycle with revert + audit trail. |
| `backend/integrations/slack_bot.py` | `apps/slack_gateway/worker.py` | **native** | rewrite | Event normalizer pattern. Standalone `run.py` entrypoint. |
| `backend/api/server.py` | `apps/api_gateway/app.py` | **native** | rewrite | 41 tenant-aware API endpoints + auth middleware. Zero legacy imports. |
| `backend/core/scheduler.py` | `services/orchestration/scheduler_service.py` | **native** | rewrite | Job lifecycle, interval scheduling, fault recording, health reporting. |
| `backend/core/orchestrator.py` | `services/orchestration/runtime.py` | **native** | rewrite | Native event dispatch, handler protocol, trace recording. |
| `backend/core/agent_base.py` | `services/orchestration/agent_contracts.py` | **native** | rewrite | Native AgentTask/AgentResult dataclasses. |
| `backend/agents/budget_monitor.py` | `services/insights_and_decisions/decision_engine.py` | **native** | rewrite | Full DecisionOutput with coverage gating, significance checks. |
| `backend/agents/campaign_analyst.py` | `services/insights_and_decisions/campaign_analysis.py` | **native** | rewrite | Campaign health categorization (5 categories), risk flags. |
| `backend/agents/bid_optimizer.py` | `services/insights_and_decisions/bid_optimization.py` | **native** | rewrite | Keyword-level bid adjustments, ACoS-based calculation, ±30% clamping. |
| `backend/agents/keyword_researcher.py` | `services/insights_and_decisions/keyword_opportunity.py` | **native** | rewrite | Match type promotion, negative keyword suggestions, duplicate detection. |
| `backend/agents/asin_researcher.py` | `services/insights_and_decisions/keyword_opportunity.py` | **native** | rewrite | ASIN/target opportunity logic merged into keyword opportunity service. |
| `backend/agents/account_auditor.py` | `services/insights_and_decisions/account_audit.py` | **native** | rewrite | Budget utilization, ACoS efficiency, spend concentration, health score. |
| `backend/agents/*` (insights set) | `services/insights_and_decisions/legacy_agents.py` | **removed** | tombstone | Tombstone file. All 6 agents fully replaced. Can be deleted. |
| `backend/agents/account_operator.py` | `services/policy_and_execution/account_operator_service.py` | **native** | rewrite | Execution + revert payload builder for budget/bid/state changes. |
| `backend/agents/report_generator.py` | `services/read_models/report_generator_service.py` | **native** | rewrite | Summary builder returning ContractEnvelope with real metrics. |
| `backend/agents/strategy_manager.py` | `services/advanced_intelligence/strategy_service.py` | **native** | deferred-stub | Legacy imports removed. Raises NotImplementedError until advanced intelligence is built. |
| `backend/integrations/llm_provider.py` | `platform_foundation/llm_runtime/provider.py` | **native** | rewrite | Native OpenAI-compatible HTTP client with graceful degradation. Supports API key config and legacy provider DI. |
| `backend/integrations/file_storage.py` | `platform_foundation/storage/file_storage.py` | **native** | rewrite | Native local-filesystem adapter with path-safety enforcement and directory sandboxing. |
| `backend/main.py` | `apps/runtime/bootstrap.py` | **native** | rewrite | Unified dev bootstrap with native imports only. Production uses separate `run.py` entrypoints. |
| `frontend/src/*` | `apps/web/{dashboard.py,static/index.html}` | **native** | rewrite | Self-contained HTML operations dashboard. |
| (new) interfaces layer | `apps/interfaces/{slack,api,csv}_formatter.py` | **native** | new | Slack block-kit, paginated API, CSV export formatters. |
| (new) operational safety | `services/policy_and_execution/` | **native** | enhancement | Idempotency, retry, audit, revert, readiness. |
| (new) scheduler faults | `services/orchestration/scheduler_service.py` | **native** | enhancement | Callback failure recording, health metrics. |
| (new) tenant model | `contracts/schemas/tenant.py` | **native** | new | Tenant, TenantContext, TenantAdsCredentials. |
| (new) auth module | `platform_foundation/auth/{tenant_registry,middleware}.py` | **native** | new | Tenant registry, API key auth, client ownership enforcement. |
| (new) process separation | `apps/{api_gateway,scheduler_worker,slack_gateway}/run.py` | **native** | new | Three independent process entrypoints. |
| (new) deployment config | `.env.example` + `DEPLOYMENT.md` | **native** | new | Environment template, deployment guide, security checklist. |
| (new) canonical model | `services/canonical_model/{metrics,transform,store}.py` | **native** | new | Metric computations, transforms, in-memory queryable store. |
| (new) contract schemas | `contracts/schemas/*.py` | **native** | new | Full typed contract layer (11 schema modules). |
| (new) test suite | `tests/*.py` | **native** | new | 488 tests across 19 files. |
| `agent_instructions/*` | `services/orchestration/prompt_assets/` | planned | migrate | Target established; assets not copied yet. Non-blocking — LLM not in decision path. |
| `ARCHITECTURE.md` | `docs/architecture/README.md` | started | rewrite | Architecture docs folder created. |
| `TODO.md` | `docs/roadmap/README.md` | started | rewrite | Phased migration board. |
| `config.yaml` | `platform_foundation/config/` | **native** | absorbed | Config now loaded from env vars via NativeSettings. YAML format replaced. |
| `schedules.yaml` | `services/orchestration/scheduler_service.py` | **native** | absorbed | Schedules registered via API (`POST /v1/orchestration/jobs`). YAML format replaced. |

## Status Values

- **native** = rebuilt natively with zero legacy imports (target state)
- **removed** = tombstone file, can be deleted
- **planned** = target established, not yet built (non-blocking)
- **started** = partially built, non-critical doc work remaining

## Remaining Non-Native Items (2)

| Item | Why not native | Impact | Plan |
|---|---|---|---|
| `agent_instructions/*` → prompt assets | LLM-driven features not yet activated | None — all decision paths are deterministic | Copy when strategy service is built |
| Architecture/roadmap docs | Documentation completeness | None — code is fully functional | Update as maintenance task |

## Wrapper Burn-Down: Complete

All previously identified wrappers have been eliminated:

| Former wrapper | What was done |
|---|---|
| `_bootstrap_settings()` legacy config fallback | Removed. Native `NativeSettings` + env-var loading is the only path. |
| `platform_foundation/llm_runtime/provider.py` | Rewritten as native OpenAI-compatible HTTP client with graceful degradation. |
| `platform_foundation/storage/file_storage.py` | Rewritten as native local-filesystem adapter with path safety. |
| `apps/runtime/bootstrap.py` | Rewritten with native imports only. |
| `services/advanced_intelligence/strategy_service.py` | Rewritten as deferred stub with zero legacy imports. |
| `services/insights_and_decisions/legacy_agents.py` | All imports already removed; file reduced to tombstone. |

**Result: Zero `backend.*` imports in `codebase/`. The legacy project can be archived.**
