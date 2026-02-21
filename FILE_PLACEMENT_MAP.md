# File Placement Map (Current Project -> SaaS Buckets)

Use this as the source of truth for where existing files should move and what to do with them.

Legend:

- `KEEP` = carry over with minimal edits
- `REFactor` = carry over but split/clean
- `REBUILD` = rebuild in new bucket (copy logic selectively)
- `DROP` = do not carry unless later needed

| Current File/Area | New Bucket Target | Action | Why |
|---|---|---|---|
| `backend/integrations/amazon_ads.py` | `services/ingestion_amazon_ads` + `services/policy_and_execution` | REFactor | Contains both ingestion/report and generic request/write helpers; split by concern. |
| `backend/agents/report_puller.py` | `services/ingestion_amazon_ads` | KEEP | Core report request/poll/download workflow is proven. |
| `backend/config.py` | `platform_foundation/config` | KEEP | Centralized validated config model already useful. |
| `backend/core/task_queue.py` | `platform_foundation/state_store` | KEEP | Existing task/audit/thread/batch persistence is valuable baseline. |
| `backend/core/approval.py` | `services/policy_and_execution` + `platform_foundation/state_store` | REFactor | Keep workflow, split storage from policy semantics. |
| `backend/integrations/slack_bot.py` | `apps/slack_gateway` | KEEP | Adapter pattern is solid and production-shaped. |
| `backend/api/server.py` | `apps/api_gateway` | REFactor | Thin routes should remain; business logic should move into services. |
| `backend/core/scheduler.py` | `services/orchestration` | KEEP | Timezone-aware schedule logic is already correct and useful. |
| `backend/core/orchestrator.py` | `services/orchestration` + `services/advanced_intelligence` | REBUILD | Too many concerns in one file; split intent routing/runtime/heartbeat. |
| `backend/core/agent_base.py` | `services/orchestration` + `contracts` | REFactor | Keep abstractions, but enforce strict contract-based tool boundaries. |
| `backend/integrations/llm_provider.py` | `platform_foundation/llm_runtime` | KEEP | Fallback behavior and stats are already useful. |
| `backend/integrations/file_storage.py` | `platform_foundation/storage` | KEEP | Path safety and scoped IO are proven. |
| `backend/main.py` | `apps/api_gateway` + `apps/slack_gateway` bootstrap | REBUILD | Split runtime process startup (API/Slack/scheduler workers). |
| `backend/agents/account_operator.py` | `services/policy_and_execution` | KEEP | Approval-ready execution payload logic is valuable. |
| `backend/agents/budget_monitor.py` | `services/insights_and_decisions` | KEEP | Deterministic decision logic is high-value. |
| `backend/agents/campaign_analyst.py` | `services/read_models` + `services/insights_and_decisions` | REFactor | Mixed deterministic analytics + LLM prompting should be separated. |
| `backend/agents/bid_optimizer.py` | `services/insights_and_decisions` | REFactor | Keep business rules, remove direct prompt coupling where possible. |
| `backend/agents/keyword_researcher.py` | `services/insights_and_decisions` | REFactor | Keep domain logic; stabilize contracts around outputs. |
| `backend/agents/asin_researcher.py` | `services/insights_and_decisions` | REFactor | Same as above. |
| `backend/agents/report_generator.py` | `services/read_models` + `apps/interfaces` formatting layer | REFactor | Split data aggregation vs output formatting transport. |
| `backend/agents/strategy_manager.py` | `services/advanced_intelligence/memory_service` + `services/insights_and_decisions` | REBUILD | Mostly orchestration/meta-agent behavior; better as services. |
| `backend/agents/account_auditor.py` | `services/insights_and_decisions` + `services/advanced_intelligence/evaluation_service` | REFactor | Keep audit logic, align with deterministic feature inputs. |
| `frontend/src/*` | `apps/web` | KEEP | Existing UI pages map well to API/read model architecture. |
| `config.yaml` | `platform_foundation/config` | KEEP | Good base; convert to tenant-aware config model over time. |
| `schedules.yaml` | `services/orchestration` + admin API | KEEP | Retain schedule behavior and templates from this format. |
| `agent_instructions/*` | `services/orchestration` prompt assets | REFactor | Keep high-value instructions, remove obsolete or duplicated prompt text. |
| `fetch_profiles.py` | `services/ingestion_amazon_ads` tooling | KEEP | Useful utility for onboarding/discovery. |
| `ARCHITECTURE.md` | `docs/` | REFactor | Keep concepts, rewrite to match new bucketed architecture. |
| `TODO.md` | `docs/roadmap` | REFactor | Convert into phased migration checklist. |

## High-Priority "Do Not Lose" Behaviors

1. Amazon Ads report flow:
   - request -> poll -> download + retries/backoff.
2. Marketplace endpoint routing:
   - NA/EU/FE support.
3. LLM containment:
   - summary/read models to prevent prompt overload crashes.
4. Approval and revert:
   - operational safety with human-in-the-loop.
5. Scheduler + heartbeat:
   - keep capability even if heartbeat disabled initially.
6. Traceability:
   - keep trace/audit surfaces for debugging and trust.

## Placement Execution Status (Done For You)

The following have already been wired into `saas_rebuild_scaffold/codebase` as practical adapters/starter implementations:

- `services/ingestion_amazon_ads/client.py` -> adapter over current Amazon Ads client.
- `platform_foundation/config/settings.py` -> loader from current config model.
- `platform_foundation/state_store/repository.py` -> legacy task queue repository adapter.
- `platform_foundation/llm_runtime/provider.py` -> legacy LLM provider adapter with fallback stats mapping.
- `services/policy_and_execution/policy_engine.py` -> baseline policy checks tied to current security config.
- `services/policy_and_execution/execution_engine.py` -> execution via Amazon Ads request adapter.
- `services/orchestration/runtime.py` -> compatibility event handler for message/schedule/heartbeat flows.
- `services/orchestration/router.py` -> baseline intent router.
- `apps/slack_gateway/worker.py` -> Slack bot adapter wrapper.
- `apps/api_gateway/app.py` -> runnable API gateway baseline.
- `apps/scheduler_worker/worker.py` -> scheduler worker bootstrap.

## Placement Execution Status (Now Completed Across Map)

All rows in the map now have a concrete scaffold target in `saas_rebuild_scaffold/codebase` and/or `saas_rebuild_scaffold/docs`.

Additional mappings completed in scaffold code:

- `backend/integrations/file_storage.py` -> `platform_foundation/storage/file_storage.py`
- `backend/agents/report_puller.py` -> `services/ingestion_amazon_ads/report_puller_service.py`
- `backend/core/approval.py` -> `services/policy_and_execution/approval_service.py`
- `backend/agents/account_operator.py` -> `services/policy_and_execution/account_operator_service.py`
- `backend/agents/{budget_monitor,campaign_analyst,bid_optimizer,keyword_researcher,asin_researcher,account_auditor}.py`
  -> `services/insights_and_decisions/legacy_agents.py`
- `backend/agents/report_generator.py` -> `services/read_models/report_generator_service.py`
- `backend/agents/strategy_manager.py` -> `services/advanced_intelligence/strategy_service.py`
- `backend/core/scheduler.py` -> `services/orchestration/scheduler_service.py`
- `backend/core/agent_base.py` -> `services/orchestration/agent_contracts.py`
- `agent_instructions/*` -> `services/orchestration/prompt_assets/README.md` (target asset location)
- `backend/main.py` split target -> `apps/runtime/bootstrap.py`
- `fetch_profiles.py` -> `services/ingestion_amazon_ads/profile_discovery.py`
- `ARCHITECTURE.md` target -> `docs/architecture/README.md`
- `TODO.md` target -> `docs/roadmap/README.md`

Notes:

- Some rows are represented as transitional wrappers/adapters, which is expected for phase-1 compatibility.
- Full internal decoupling (especially orchestrator decomposition) remains a phase-2 refactor task.
