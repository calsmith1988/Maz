import os
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Optional


def _bootstrap_settings() -> None:
    """Ensure native settings are loaded from environment variables."""
    from platform_foundation.config.settings import get_settings
    get_settings()


def _bootstrap_tenants(tenant_registry, settings):
    """
    Create default tenants from existing client configs.
    In production, tenants would be loaded from a database.
    """
    from contracts.schemas.tenant import Tenant, TenantAdsCredentials

    if tenant_registry.list_tenants():
        return

    default_key = os.environ.get("MAZ_DEFAULT_TENANT_KEY", "")
    if settings.clients:
        tenant = Tenant(
            tenant_id="default",
            name="Default",
            api_key=default_key or f"maz_dev_{uuid.uuid4().hex[:16]}",
            clients=list(settings.clients),
            ads_credentials=TenantAdsCredentials(
                client_id=settings.ads_credentials.client_id,
                client_secret=settings.ads_credentials.client_secret,
                refresh_token=settings.ads_credentials.refresh_token,
            ),
        )
        tenant_registry.register(tenant)


def create_api_app():
    from fastapi import FastAPI, HTTPException, Depends, Request
    from pydantic import BaseModel

    from platform_foundation.observability.tracing import build_trace_event
    from platform_foundation.state_store.repository import InMemoryStateRepository
    from platform_foundation.auth.tenant_registry import TenantRegistry
    from platform_foundation.auth.middleware import (
        create_tenant_dependency,
        assert_tenant_owns_client,
    )
    from contracts.schemas.tenant import TenantContext
    from services.read_models.query_service import ReadModelQueryService
    from services.insights_and_decisions.decision_engine import DecisionEngine
    from services.insights_and_decisions.campaign_analysis import CampaignAnalysisService
    from services.insights_and_decisions.bid_optimization import BidOptimizationService
    from services.insights_and_decisions.keyword_opportunity import KeywordOpportunityService
    from services.insights_and_decisions.account_audit import AccountAuditService
    from services.policy_and_execution.policy_engine import PolicyEngine
    from services.policy_and_execution.approval_service import ApprovalService
    from services.policy_and_execution.execution_engine import ExecutionEngine
    from services.policy_and_execution.account_operator_service import AccountOperatorService
    from services.ingestion_amazon_ads.client import AmazonAdsIngestionClient
    from services.canonical_model.store import CanonicalStore
    from services.canonical_model.transform import (
        build_canonical_campaign_rows,
        build_canonical_keyword_rows,
        build_quality_metadata,
    )
    from services.read_models.report_generator_service import ReportGeneratorService
    from services.orchestration.router import AssistantRouter
    from services.orchestration.runtime import OrchestrationRuntime
    from services.orchestration.scheduler_service import SchedulerService

    _bootstrap_settings()

    from platform_foundation.config.settings import get_settings
    settings = get_settings()

    app = FastAPI(title="Maz SaaS API Gateway")

    # -- Tenant registry --
    tenant_registry = TenantRegistry()
    _bootstrap_tenants(tenant_registry, settings)
    internal_key = os.environ.get("MAZ_INTERNAL_KEY", "")
    auth_required = os.environ.get("MAZ_AUTH_REQUIRED", "false").lower() == "true"
    get_tenant = create_tenant_dependency(
        tenant_registry, internal_key=internal_key, auth_required=auth_required,
    )

    # -- Canonical store (shared across read services) --
    canonical_store = CanonicalStore()

    # -- Business services --
    ads_client = AmazonAdsIngestionClient()
    read_service = ReadModelQueryService(canonical=canonical_store)
    report_generator = ReportGeneratorService(canonical=canonical_store)
    decision_engine = DecisionEngine()
    campaign_analysis = CampaignAnalysisService()
    bid_optimization = BidOptimizationService()
    keyword_opportunity = KeywordOpportunityService()
    account_audit = AccountAuditService()
    policy_engine = PolicyEngine()
    approval_service = ApprovalService()
    execution_engine = ExecutionEngine(api_client=ads_client)
    operator_service = AccountOperatorService()

    # -- Orchestration services --
    state_store = InMemoryStateRepository()
    router = AssistantRouter()
    runtime = OrchestrationRuntime(state_store=state_store, router=router)
    scheduler = SchedulerService()

    # -- Helper: enforce tenant owns client --
    def _check_client(ctx: TenantContext, client: str) -> None:
        assert_tenant_owns_client(tenant_registry, ctx, client)

    # -- Request DTOs --

    class AccountSnapshotRequest(BaseModel):
        client: str
        marketplace: str

    class BudgetDecisionRequest(BaseModel):
        client: str
        marketplace: str
        campaign: str
        current_budget: float
        spend: float
        sales: float
        clicks: int
        acos_target: float = 25.0

    class ApprovalResolveRequest(BaseModel):
        approved: bool
        resolved_by: str = "api"

    # -- Root / Health / Readiness (unauthenticated) --

    @app.get("/")
    async def root():
        return {
            "service": "Maz SaaS API Gateway",
            "status": "running",
            "docs": "/docs",
            "health": "/health",
            "ready": "/ready",
            "dashboard": "/dashboard",
            "api_prefix": "/v1",
        }

    @app.get("/health")
    async def health():
        return {"status": "ok", "service": "api_gateway"}

    @app.get("/ready")
    async def readiness():
        checks: dict = {}
        overall = "ready"
        try:
            s = get_settings()
            checks["config"] = "ok" if s.clients else "no_clients"
            if not s.clients:
                overall = "degraded"
        except Exception as exc:
            checks["config"] = f"error:{exc}"
            overall = "not_ready"

        checks["canonical_store"] = "ok"
        checks["canonical_campaigns"] = canonical_store.campaign_count
        checks["canonical_keywords"] = canonical_store.keyword_count
        checks["approval_service"] = "ok"
        checks["execution_engine"] = "ok" if execution_engine._api_client else "no_api_client"
        checks["scheduler"] = scheduler.health()
        checks["state_store"] = "ok"
        checks["tenants"] = len(tenant_registry.list_tenants())

        return {"status": overall, "checks": checks}

    # -- Tenant management --

    @app.get("/v1/tenants")
    async def list_tenants(ctx: TenantContext = Depends(get_tenant)):
        tenants = tenant_registry.list_tenants()
        return {
            "tenants": [
                {
                    "tenant_id": t.tenant_id,
                    "name": t.name,
                    "enabled": t.enabled,
                    "client_count": len(t.clients),
                    "client_names": t.client_names,
                }
                for t in tenants
            ],
            "count": len(tenants),
        }

    @app.get("/v1/tenants/me")
    async def tenant_me(ctx: TenantContext = Depends(get_tenant)):
        tenant = tenant_registry.get(ctx.tenant_id)
        if not tenant:
            return {"tenant_id": ctx.tenant_id, "name": ctx.tenant_name}
        return {
            "tenant_id": tenant.tenant_id,
            "name": tenant.name,
            "enabled": tenant.enabled,
            "clients": [asdict(c) for c in tenant.clients],
            "client_names": tenant.client_names,
        }

    # -- Config surfaces --

    @app.get("/v1/config/clients")
    async def config_clients(ctx: TenantContext = Depends(get_tenant)):
        tenant = tenant_registry.get(ctx.tenant_id)
        if tenant:
            clients = tenant.clients
        else:
            clients = settings.clients
        return {
            "clients": [asdict(c) for c in clients],
            "count": len(clients),
        }

    @app.get("/v1/config/clients/{name}")
    async def config_client_detail(name: str, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, name)
        tenant = tenant_registry.get(ctx.tenant_id)
        if tenant:
            client = tenant.get_client(name)
        else:
            client = settings.get_client(name)
        if not client:
            raise HTTPException(status_code=404, detail=f"Client '{name}' not found")
        return asdict(client)

    @app.get("/v1/config/settings")
    async def config_settings(ctx: TenantContext = Depends(get_tenant)):
        return {
            "runtime": asdict(settings.runtime),
            "endpoints": {
                "region_count": len(settings.endpoints.endpoints),
                "regions": sorted(settings.endpoints.endpoints.keys()),
            },
            "ads_credentials_configured": bool(settings.ads_credentials.client_id),
            "client_count": len(settings.clients),
        }

    # -- Agent status --

    AGENT_REGISTRY = [
        {"agent_id": "budget_monitor", "service": "DecisionEngine",
         "capabilities": ["budget_exhaustion_detection", "acos_evaluation", "coverage_gating"],
         "accepts": "feature_payload", "native": True},
        {"agent_id": "campaign_analyst", "service": "CampaignAnalysisService",
         "capabilities": ["campaign_categorization", "health_scoring", "risk_detection"],
         "accepts": "CanonicalCampaignRow[]", "native": True},
        {"agent_id": "bid_optimizer", "service": "BidOptimizationService",
         "capabilities": ["bid_adjustment", "volume_gating", "clamping"],
         "accepts": "CanonicalKeywordRow[]", "native": True},
        {"agent_id": "keyword_researcher", "service": "KeywordOpportunityService",
         "capabilities": ["match_type_promotion", "negative_keywords", "duplicate_detection"],
         "accepts": "CanonicalKeywordRow[]", "native": True},
        {"agent_id": "asin_researcher", "service": "KeywordOpportunityService",
         "capabilities": ["asin_target_analysis", "opportunity_ranking"],
         "accepts": "CanonicalKeywordRow[]", "native": True},
        {"agent_id": "account_auditor", "service": "AccountAuditService",
         "capabilities": ["budget_utilization", "efficiency_breakdown", "health_scoring", "concentration_risk"],
         "accepts": "CanonicalCampaignRow[]", "native": True},
        {"agent_id": "report_generator", "service": "ReportGeneratorService",
         "capabilities": ["account_summary", "metric_aggregation"],
         "accepts": "client+marketplace", "native": True},
    ]

    @app.get("/v1/agents/status")
    async def agents_status(ctx: TenantContext = Depends(get_tenant)):
        return {
            "agents": AGENT_REGISTRY,
            "total": len(AGENT_REGISTRY),
            "native_count": sum(1 for a in AGENT_REGISTRY if a["native"]),
        }

    # -- Tasks (unified view) --

    @app.get("/v1/tasks")
    async def list_tasks(
        correlation_id: Optional[str] = None,
        event_type: Optional[str] = None,
        limit: int = 50,
        ctx: TenantContext = Depends(get_tenant),
    ):
        task_events = await state_store.get_task_events(
            correlation_id=correlation_id, limit=limit * 2,
        )
        if event_type:
            task_events = [e for e in task_events if e.get("event_type") == event_type]
        return {"tasks": task_events[:limit], "count": len(task_events[:limit])}

    @app.get("/v1/tasks/{event_id}")
    async def get_task(event_id: str, ctx: TenantContext = Depends(get_tenant)):
        all_events = await state_store.get_task_events(limit=10_000)
        match = next((e for e in all_events if e.get("event_id") == event_id), None)
        if not match:
            raise HTTPException(status_code=404, detail="Task event not found")
        related_traces = await state_store.get_trace_events(
            correlation_id=match.get("correlation_id"), limit=100,
        )
        return {"task": match, "related_traces": related_traces}

    # -- Dashboard overview --

    @app.get("/v1/dashboard/overview")
    async def dashboard_overview(ctx: TenantContext = Depends(get_tenant)):
        pending_approvals = approval_service.list_pending()
        jobs = scheduler.list_jobs()
        recent_tasks = await state_store.get_task_events(limit=10)
        recent_traces = await state_store.get_trace_events(limit=10)

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "health": "ok",
            "tenant": {"id": ctx.tenant_id, "name": ctx.tenant_name},
            "clients": {
                "count": len(settings.clients),
                "names": [c.name for c in settings.clients],
            },
            "canonical_data": {
                "campaigns": canonical_store.campaign_count,
                "keywords": canonical_store.keyword_count,
            },
            "approvals": {
                "pending_count": len(pending_approvals),
                "pending": [
                    {"approval_id": a.approval_id, "action_type": a.action_type,
                     "description": a.description, "created_at": a.created_at}
                    for a in pending_approvals
                ],
            },
            "agents": {
                "total": len(AGENT_REGISTRY),
                "native": sum(1 for a in AGENT_REGISTRY if a["native"]),
            },
            "scheduler": {
                **scheduler.health(),
                "jobs": [
                    {"job_id": j.job_id, "name": j.name, "enabled": j.enabled,
                     "schedule_minutes": j.schedule_minutes, "last_run": j.last_run}
                    for j in jobs
                ],
            },
            "execution": {
                "audit_entries": len(execution_engine.get_audit_log()),
                "recent_failures": [
                    e for e in execution_engine.get_audit_log(limit=10) if not e["success"]
                ],
            },
            "recent_activity": {
                "task_count": len(recent_tasks),
                "trace_count": len(recent_traces),
            },
        }

    # -- Canonical Model --

    class CanonicalIngestRequest(BaseModel):
        client: str
        marketplace: str
        profile_id: str
        report_type: str = "campaign"
        rows: list[dict] = []
        expected_dates: list[str] = []

    class CampaignSnapshotRequest(BaseModel):
        client: str
        marketplace: str
        campaign: str

    class CampaignListRequest(BaseModel):
        client: str
        marketplace: str
        limit: int = 50

    class ReportSummaryRequest(BaseModel):
        client: str
        marketplace: str
        report_type: str = "account_overview"

    @app.post("/v1/canonical/ingest")
    async def canonical_ingest(req: CanonicalIngestRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        if req.report_type == "keyword":
            rows = build_canonical_keyword_rows(
                req.rows, client=req.client, marketplace=req.marketplace,
                profile_id=req.profile_id,
            )
            added = canonical_store.ingest_keywords(rows)
        else:
            rows = build_canonical_campaign_rows(
                req.rows, client=req.client, marketplace=req.marketplace,
                profile_id=req.profile_id,
            )
            added = canonical_store.ingest_campaigns(rows)
        quality = build_quality_metadata(
            rows, expected_dates=req.expected_dates or None,
            provenance=[f"api_ingest:{req.report_type}"],
        )
        return {
            "rows_ingested": added,
            "quality": asdict(quality),
            "store_totals": {
                "campaigns": canonical_store.campaign_count,
                "keywords": canonical_store.keyword_count,
            },
        }

    @app.get("/v1/canonical/stats")
    async def canonical_stats(ctx: TenantContext = Depends(get_tenant)):
        return {
            "campaigns": canonical_store.campaign_count,
            "keywords": canonical_store.keyword_count,
        }

    # -- Read Model --

    @app.post("/v1/read/account-snapshot")
    async def account_snapshot(req: AccountSnapshotRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        envelope = await read_service.get_account_snapshot(
            client=req.client, marketplace=req.marketplace,
        )
        return asdict(envelope)

    @app.post("/v1/read/campaign-snapshot")
    async def campaign_snapshot(req: CampaignSnapshotRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        envelope = await read_service.get_campaign_snapshot(
            client=req.client, marketplace=req.marketplace, campaign=req.campaign,
        )
        return asdict(envelope)

    @app.post("/v1/read/campaign-list")
    async def campaign_list(req: CampaignListRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        envelope = await read_service.get_campaign_list(
            client=req.client, marketplace=req.marketplace, limit=req.limit,
        )
        return asdict(envelope)

    @app.post("/v1/read/report-summary")
    async def report_summary(req: ReportSummaryRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        envelope = await report_generator.generate_summary(
            client=req.client, marketplace=req.marketplace,
            report_type=req.report_type,
        )
        return asdict(envelope)

    # -- Decision (standalone) --

    @app.post("/v1/decisions/budget")
    async def budget_decision(req: BudgetDecisionRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        output = await decision_engine.evaluate(req.model_dump())
        return {
            "recommendations": [asdict(r) for r in output.recommendations],
            "change_candidates": [asdict(c) for c in output.change_candidates],
            "risk_flags": [asdict(f) for f in output.risk_flags],
            "summary": output.summary,
        }

    # -- Insights: Campaign Analysis --

    class CampaignAnalysisRequest(BaseModel):
        client: str
        marketplace: str
        acos_target: float = 25.0

    @app.post("/v1/insights/campaign-analysis")
    async def insights_campaign_analysis(req: CampaignAnalysisRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        campaigns = canonical_store.query_campaigns(
            client=req.client, marketplace=req.marketplace, limit=10_000,
        )
        output = await campaign_analysis.analyze(
            campaigns, acos_target=req.acos_target,
            coverage_pct=100.0 if campaigns else 0.0,
        )
        return {
            "recommendations": [asdict(r) for r in output.recommendations],
            "change_candidates": [asdict(c) for c in output.change_candidates],
            "risk_flags": [asdict(f) for f in output.risk_flags],
            "summary": output.summary,
        }

    # -- Insights: Bid Optimization --

    class BidOptimizationRequest(BaseModel):
        client: str
        marketplace: str
        acos_target: float = 25.0

    @app.post("/v1/insights/bid-optimization")
    async def insights_bid_optimization(req: BidOptimizationRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        keywords = canonical_store.query_keywords(
            client=req.client, marketplace=req.marketplace, limit=10_000,
        )
        output = await bid_optimization.analyze(
            keywords, acos_target=req.acos_target,
            coverage_pct=100.0 if keywords else 0.0,
        )
        return {
            "recommendations": [asdict(r) for r in output.recommendations],
            "change_candidates": [asdict(c) for c in output.change_candidates],
            "risk_flags": [asdict(f) for f in output.risk_flags],
            "summary": output.summary,
        }

    # -- Insights: Keyword Opportunities --

    class KeywordOpportunityRequest(BaseModel):
        client: str
        marketplace: str
        acos_target: float = 25.0

    @app.post("/v1/insights/keyword-opportunities")
    async def insights_keyword_opportunities(req: KeywordOpportunityRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        keywords = canonical_store.query_keywords(
            client=req.client, marketplace=req.marketplace, limit=10_000,
        )
        output = await keyword_opportunity.analyze(
            keywords, acos_target=req.acos_target,
            coverage_pct=100.0 if keywords else 0.0,
        )
        return {
            "recommendations": [asdict(r) for r in output.recommendations],
            "change_candidates": [asdict(c) for c in output.change_candidates],
            "risk_flags": [asdict(f) for f in output.risk_flags],
            "summary": output.summary,
        }

    # -- Insights: Account Audit --

    class AccountAuditRequest(BaseModel):
        client: str
        marketplace: str
        acos_target: float = 25.0
        daily_budget_alert_threshold: float = 500.0

    @app.post("/v1/insights/account-audit")
    async def insights_account_audit(req: AccountAuditRequest, ctx: TenantContext = Depends(get_tenant)):
        _check_client(ctx, req.client)
        campaigns = canonical_store.query_campaigns(
            client=req.client, marketplace=req.marketplace, limit=10_000,
        )
        output = await account_audit.audit(
            campaigns, acos_target=req.acos_target,
            daily_budget_alert_threshold=req.daily_budget_alert_threshold,
            coverage_pct=100.0 if campaigns else 0.0,
        )
        return {
            "recommendations": [asdict(r) for r in output.recommendations],
            "change_candidates": [asdict(c) for c in output.change_candidates],
            "risk_flags": [asdict(f) for f in output.risk_flags],
            "summary": output.summary,
        }

    # -- Budget Cycle Workflow (full path) --

    @app.post("/v1/workflows/budget-cycle")
    async def budget_cycle_workflow(req: BudgetDecisionRequest, ctx: TenantContext = Depends(get_tenant)):
        from contracts.schemas.workflow import WorkflowStep

        _check_client(ctx, req.client)
        correlation_id = uuid.uuid4().hex[:12]
        steps: list[dict] = []
        trace: list[dict] = []

        snapshot = await read_service.get_account_snapshot(
            client=req.client, marketplace=req.marketplace,
        )
        profile_id = snapshot.payload.get("profile_id", "")
        steps.append(asdict(WorkflowStep(
            step="read_model", status="completed",
            data={"profile_id": profile_id, "coverage_pct": snapshot.coverage_pct},
        )))
        trace.append(build_trace_event(correlation_id, "read_model_completed", {
            "client": req.client, "marketplace": req.marketplace,
            "coverage_pct": snapshot.coverage_pct,
        }))

        decision = await decision_engine.evaluate(
            req.model_dump(), coverage_pct=snapshot.coverage_pct,
        )
        recs = decision.recommendations
        trace.append(build_trace_event(correlation_id, "decision_completed", {
            "recommendation_count": len(recs),
            "change_candidate_count": len(decision.change_candidates),
            "risk_flag_count": len(decision.risk_flags),
        }))

        if not recs:
            steps.append(asdict(WorkflowStep(step="decision", status="completed", data={"count": 0})))
            return _workflow_result("hold", steps=steps, summary=decision.summary, trace=trace)

        rec = recs[0]
        steps.append(asdict(WorkflowStep(
            step="decision", status="completed",
            data={
                "recommendation_type": rec.recommendation_type,
                "recommendation_id": rec.recommendation_id,
                "summary": decision.summary,
            },
        )))

        if rec.recommendation_type == "hold":
            return _workflow_result(
                "hold", recommendation=rec, steps=steps,
                risk_flags=decision.risk_flags, summary=decision.summary, trace=trace,
            )

        policy_result = policy_engine.evaluate_recommendation(asdict(rec))
        steps.append(asdict(WorkflowStep(
            step="policy_gate",
            status="completed" if policy_result.allowed else "blocked",
            data=asdict(policy_result),
        )))
        trace.append(build_trace_event(correlation_id, "policy_evaluated", {
            "allowed": policy_result.allowed, "needs_approval": policy_result.needs_approval,
        }))

        if policy_result.blocked:
            return _workflow_result(
                "blocked", recommendation=rec, policy_result=policy_result,
                steps=steps, trace=trace,
            )

        if policy_result.needs_approval:
            approval = approval_service.create(
                action_type=rec.recommendation_type,
                description=_build_approval_description(rec),
                details={
                    "recommendation": asdict(rec),
                    "profile_id": profile_id,
                    "marketplace": req.marketplace,
                    "tenant_id": ctx.tenant_id,
                },
                recommendation_id=rec.recommendation_id,
            )
            steps.append(asdict(WorkflowStep(
                step="approval_created", status="pending_approval",
                data={"approval_id": approval.approval_id},
            )))
            trace.append(build_trace_event(correlation_id, "approval_created", {
                "approval_id": approval.approval_id,
            }))
            return _workflow_result(
                "pending_approval", recommendation=rec, policy_result=policy_result,
                approval=approval, steps=steps, summary=decision.summary, trace=trace,
            )

        return _workflow_result(
            "hold", recommendation=rec, policy_result=policy_result,
            steps=steps, summary=decision.summary, trace=trace,
        )

    # -- Approval endpoints (specific paths before parameterized) --

    @app.get("/v1/approvals")
    async def list_approvals(ctx: TenantContext = Depends(get_tenant)):
        pending = approval_service.list_pending()
        return {"approvals": [asdict(a) for a in pending]}

    @app.get("/v1/approvals/history")
    async def approval_history(status: Optional[str] = None, limit: int = 100, ctx: TenantContext = Depends(get_tenant)):
        if status:
            records = approval_service.list_by_status(status, limit=limit)
        else:
            records = approval_service.list_all(limit=limit)
        return {"approvals": [asdict(a) for a in records], "count": len(records)}

    @app.get("/v1/approvals/audit-trail")
    async def approval_audit_trail(approval_id: Optional[str] = None, limit: int = 100, ctx: TenantContext = Depends(get_tenant)):
        trail = approval_service.get_audit_trail(approval_id=approval_id, limit=limit)
        return {"trail": trail, "count": len(trail)}

    @app.get("/v1/approvals/{approval_id}")
    async def get_approval(approval_id: str, ctx: TenantContext = Depends(get_tenant)):
        record = approval_service.get(approval_id)
        if not record:
            raise HTTPException(status_code=404, detail="Approval not found")
        return asdict(record)

    @app.post("/v1/approvals/{approval_id}/resolve")
    async def resolve_approval(approval_id: str, req: ApprovalResolveRequest, ctx: TenantContext = Depends(get_tenant)):
        try:
            record = approval_service.resolve(
                approval_id=approval_id,
                approved=req.approved,
                resolved_by=req.resolved_by,
            )
        except KeyError:
            raise HTTPException(status_code=404, detail="Approval not found")
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

        result: dict = {"approval": asdict(record), "execution_result": None}

        if record.status == "approved":
            action = _build_execution_action(record, operator_service)
            pre_exec = policy_engine.evaluate_execution(action)
            if pre_exec.allowed:
                exec_result = await execution_engine.execute(
                    action,
                    idempotency_key=f"approval-{approval_id}",
                    correlation_id=approval_id,
                )
                result["execution_result"] = asdict(exec_result)
            else:
                result["execution_result"] = {
                    "success": False,
                    "action_type": action.get("action_type", ""),
                    "error": f"Pre-execution blocked: {pre_exec.reason_codes}",
                    "details": asdict(pre_exec),
                    "audit_ref": "",
                }

        return result

    # -- Approval revert --

    class RevertRequest(BaseModel):
        reverted_by: str = "api"
        reason: str = ""

    @app.post("/v1/approvals/{approval_id}/revert")
    async def revert_approval(approval_id: str, req: RevertRequest, ctx: TenantContext = Depends(get_tenant)):
        record = approval_service.get(approval_id)
        if not record:
            raise HTTPException(status_code=404, detail="Approval not found")

        exec_record = execution_engine.get_audit_log()
        matching_exec = next(
            (e for e in reversed(exec_record) if e.get("correlation_id") == approval_id or
             e.get("action_type", "").replace("_candidate", "") in record.action_type),
            None,
        )

        revert_payload = None
        if matching_exec and operator_service.is_reversible(matching_exec.get("action_type", "")):
            details = record.details
            rec_data = details.get("recommendation", {})
            evidence = rec_data.get("evidence", {})
            revert_payload = operator_service.build_revert_payload(
                original_action_type=matching_exec["action_type"],
                profile_id=details.get("profile_id", evidence.get("profile_id", "")),
                marketplace=details.get("marketplace", evidence.get("marketplace", "")),
                before_state=matching_exec.get("before_state"),
                execution_record=matching_exec,
            )

        try:
            reverted = approval_service.revert(
                approval_id=approval_id,
                reverted_by=req.reverted_by,
                reason=req.reason,
            )
        except KeyError:
            raise HTTPException(status_code=404, detail="Approval not found")
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

        result: dict = {"approval": asdict(reverted), "revert_payload": None, "revert_result": None}

        if revert_payload:
            result["revert_payload"] = revert_payload
            revert_exec = await execution_engine.execute(
                revert_payload,
                idempotency_key=f"revert-{approval_id}",
                correlation_id=approval_id,
            )
            result["revert_result"] = asdict(revert_exec)

        return result

    # -- Execution audit --

    @app.get("/v1/execution/audit")
    async def execution_audit(limit: int = 100, ctx: TenantContext = Depends(get_tenant)):
        log = execution_engine.get_audit_log(limit=limit)
        return {"audit_log": log, "count": len(log)}

    @app.get("/v1/execution/{execution_id}")
    async def execution_detail(execution_id: str, ctx: TenantContext = Depends(get_tenant)):
        record = execution_engine.get_execution(execution_id)
        if not record:
            raise HTTPException(status_code=404, detail="Execution not found")
        return record

    # -- Orchestration endpoints --

    class MessageDispatchRequest(BaseModel):
        text: str
        client: str = ""
        marketplace: str = ""
        channel: str = ""
        thread_ts: str = ""
        user_id: str = ""

    class ScheduledJobRegisterRequest(BaseModel):
        name: str
        schedule_minutes: int
        agent: str = ""
        task_type: str = "scheduled_task"
        description: str = ""
        client: str = ""
        marketplace: str = ""
        enabled: bool = True

    @app.get("/v1/orchestration/status")
    async def orchestration_status(ctx: TenantContext = Depends(get_tenant)):
        heartbeat_result = await runtime.handle_event({"type": "heartbeat"})
        return {
            "service": "orchestration",
            "heartbeat": heartbeat_result.get("heartbeat", {}),
            "jobs": [asdict(j) for j in scheduler.list_jobs()],
        }

    @app.get("/v1/orchestration/traces")
    async def orchestration_traces(
        correlation_id: Optional[str] = None, limit: int = 50,
        ctx: TenantContext = Depends(get_tenant),
    ):
        traces = await state_store.get_trace_events(
            correlation_id=correlation_id, limit=limit,
        )
        return {"traces": traces, "count": len(traces)}

    @app.get("/v1/orchestration/jobs")
    async def orchestration_jobs(ctx: TenantContext = Depends(get_tenant)):
        return {"jobs": [asdict(j) for j in scheduler.list_jobs()]}

    @app.post("/v1/orchestration/jobs")
    async def register_job(req: ScheduledJobRegisterRequest, ctx: TenantContext = Depends(get_tenant)):
        from contracts.schemas.orchestration import ScheduledJob as SJob
        job = scheduler.register_job(SJob(
            job_id="", name=req.name, schedule_minutes=req.schedule_minutes,
            agent=req.agent, task_type=req.task_type,
            description=req.description, client=req.client,
            marketplace=req.marketplace, enabled=req.enabled,
        ))
        return asdict(job)

    @app.delete("/v1/orchestration/jobs/{job_id}")
    async def unregister_job(job_id: str, ctx: TenantContext = Depends(get_tenant)):
        removed = scheduler.unregister_job(job_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Job not found")
        return {"removed": True, "job_id": job_id}

    @app.post("/v1/orchestration/heartbeat")
    async def trigger_heartbeat(ctx: TenantContext = Depends(get_tenant)):
        return await runtime.handle_event({"type": "heartbeat"})

    @app.post("/v1/orchestration/dispatch")
    async def dispatch_message(req: MessageDispatchRequest, ctx: TenantContext = Depends(get_tenant)):
        if req.client:
            _check_client(ctx, req.client)
        return await runtime.handle_event({
            "type": "message", "text": req.text, "client": req.client,
            "marketplace": req.marketplace, "channel": req.channel,
            "thread_ts": req.thread_ts, "user_id": req.user_id,
        })

    @app.get("/v1/orchestration/events")
    async def orchestration_events(
        correlation_id: Optional[str] = None, limit: int = 50,
        ctx: TenantContext = Depends(get_tenant),
    ):
        events = await state_store.get_task_events(
            correlation_id=correlation_id, limit=limit,
        )
        return {"events": events, "count": len(events)}

    # -- Helpers --

    def _workflow_result(
        outcome, *, recommendation=None, policy_result=None,
        approval=None, steps=None, risk_flags=None, summary="", trace=None,
    ) -> dict:
        result: dict = {"schema_version": "1.0.0", "outcome": outcome, "steps": steps or []}
        if recommendation is not None:
            result["recommendation"] = asdict(recommendation)
        if policy_result is not None:
            result["policy_result"] = asdict(policy_result)
        if approval is not None:
            result["approval"] = asdict(approval)
        if risk_flags:
            result["risk_flags"] = [asdict(f) for f in risk_flags]
        if summary:
            result["summary"] = summary
        if trace:
            result["trace"] = trace
        return result

    # -- Mount web dashboard --
    from apps.web.dashboard import create_dashboard_app
    dashboard_app = create_dashboard_app()
    app.mount("/dashboard", dashboard_app)

    return app


def _build_approval_description(rec) -> str:
    ev = rec.evidence
    campaign = ev.get("campaign", "?")
    marketplace = ev.get("marketplace", "?")
    if rec.recommendation_type == "budget_increase_candidate":
        current = ev.get("current_budget", "?")
        suggested = ev.get("suggested_budget", "?")
        return f"Increase budget for '{campaign}' ({marketplace}) from ${current} to ${suggested}"
    if rec.recommendation_type == "budget_hold_or_reduce_candidate":
        return f"Review budget for '{campaign}' ({marketplace}) — ACoS above target"
    return f"{rec.recommendation_type} for '{campaign}' ({marketplace})"


def _build_execution_action(record, operator_service) -> dict:
    details = record.details
    rec_data = details.get("recommendation", {})
    evidence = rec_data.get("evidence", {})
    profile_id = details.get("profile_id", evidence.get("profile_id", ""))
    marketplace = details.get("marketplace", evidence.get("marketplace", ""))

    action_map = {"budget_increase_candidate": "budget_increase"}
    action_type = action_map.get(record.action_type, record.action_type)

    return operator_service.build_execution_payload(
        action_type=action_type,
        profile_id=profile_id,
        marketplace=marketplace,
        parameters={
            "campaign": evidence.get("campaign", ""),
            "budget": evidence.get("suggested_budget"),
            "previous_budget": evidence.get("current_budget"),
            **{k: v for k, v in evidence.items() if k not in (
                "campaign", "suggested_budget", "current_budget", "client", "marketplace",
            )},
        },
    )
