# Deployment Guide

## Architecture Overview

Maz runs as three independent processes:

| Process | Entrypoint | Purpose |
|---|---|---|
| **API Gateway** | `python -m apps.api_gateway.run` | HTTP API + web dashboard |
| **Scheduler Worker** | `python -m apps.scheduler_worker.run` | Cron-style job execution |
| **Slack Gateway** | `python -m apps.slack_gateway.run` | Slack event → orchestration |

All processes share the same codebase and import the same service/contract libraries.
In production, each runs as a separate container or service instance.

## Environment Setup

1. Copy `codebase/.env.example` to `codebase/.env`
2. Fill in credentials:
   - `AMAZON_ADS_CLIENT_ID`, `AMAZON_ADS_CLIENT_SECRET`, `AMAZON_ADS_REFRESH_TOKEN`
   - `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` (if using Slack)
3. Set auth mode:
   - Development: `MAZ_AUTH_REQUIRED=false` (default)
   - Production: `MAZ_AUTH_REQUIRED=true`
4. Set `MAZ_DEFAULT_TENANT_KEY` for deterministic API key, or leave empty for auto-generation
5. Set `MAZ_INTERNAL_KEY` for service-to-service auth (scheduler → API)

## Tenant Configuration

### Single-Tenant (Migration Path)
The system auto-creates a "default" tenant from existing client configs on startup. This is backward-compatible with the single-tenant project.

### Multi-Tenant (SaaS Mode)
Register tenants via the registry (programmatic for now, admin API planned):

```python
from contracts.schemas.tenant import Tenant, TenantAdsCredentials
from contracts.schemas.client_config import ClientConfig

tenant = Tenant(
    tenant_id="acme-corp",
    name="Acme Corp",
    clients=[
        ClientConfig(name="AcmeBrand", marketplaces=["US", "UK"], ...),
    ],
    ads_credentials=TenantAdsCredentials(
        client_id="...", client_secret="...", refresh_token="...",
    ),
)
registry.register(tenant)
```

### Authentication Flow

1. Each tenant gets a unique API key (`maz_` prefix)
2. Clients send `X-Tenant-Key: maz_...` header on all `/v1/*` requests
3. Middleware resolves tenant → context → enforces data isolation
4. Health/readiness endpoints are unauthenticated
5. Dashboard is unauthenticated (add reverse proxy auth for production)

## Running

### Development

```bash
cd codebase

# API (with auto-reload for development)
uvicorn apps.api_gateway.app:create_api_app --factory --host 127.0.0.1 --port 8010 --reload

# Or via entrypoint
python -m apps.api_gateway.run
```

### Production

```bash
cd codebase

# API Gateway (use gunicorn/uvicorn workers)
uvicorn apps.api_gateway.app:create_api_app --factory --host 0.0.0.0 --port 8010 --workers 4

# Scheduler Worker (single instance)
python -m apps.scheduler_worker.run

# Slack Gateway (single instance per workspace)
python -m apps.slack_gateway.run
```

### Tests

```bash
cd codebase
python -m pytest tests/ -v           # All 488 tests
python -m pytest tests/test_tenant_safety.py -v  # Tenant isolation only
```

## Deployment Checklist

### Before First Deploy

- [ ] Set `MAZ_AUTH_REQUIRED=true`
- [ ] Generate and store tenant API keys securely
- [ ] Set `MAZ_INTERNAL_KEY` for worker-to-API communication
- [ ] Configure Amazon Ads API credentials per tenant
- [ ] Place reverse proxy (nginx/Cloudflare) in front of API for TLS
- [ ] Set up health check at `GET /health` for load balancer
- [ ] Set up readiness check at `GET /ready` for orchestrator

### Security

- [ ] API keys stored in secrets manager (not `.env` in production)
- [ ] Dashboard behind auth (reverse proxy or VPN)
- [ ] Rate limiting on API endpoints
- [ ] CORS configured for web dashboard domain
- [ ] Logs do not contain API keys or credentials

### Operational

- [ ] Monitor `/ready` for degraded status
- [ ] Set up alerts on scheduler failure rate (`GET /v1/dashboard/overview` → scheduler.total_failures)
- [ ] Set up alerts on execution failures (`GET /v1/execution/audit`)
- [ ] Review pending approvals regularly (`GET /v1/approvals`)
- [ ] Back up tenant registry data (when moved to persistent store)

### Data Persistence (Planned)

Current state: all data is in-memory (resets on restart).

Production migration path:
1. Replace `CanonicalStore` → PostgreSQL/warehouse adapter
2. Replace `InMemoryStateRepository` → Redis/SQLite adapter
3. Replace `TenantRegistry` → database-backed tenant store
4. Replace `ApprovalService._store` → persistent approval store

## Process Separation Diagram

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│  API Gateway    │     │ Scheduler Worker│     │  Slack Gateway  │
│  (port 8010)    │     │ (background)    │     │  (socket mode)  │
│                 │     │                 │     │                 │
│  FastAPI app    │     │  SchedulerSvc   │     │  SlackWorker    │
│  + Middleware   │     │  + Runtime      │     │  + Runtime      │
│  + Dashboard    │     │  + State Store  │     │  + State Store  │
└────────┬────────┘     └────────┬────────┘     └────────┬────────┘
         │                       │                       │
         └───────────────────────┼───────────────────────┘
                                 │
                    ┌────────────┴────────────┐
                    │  Shared Service Layer   │
                    │  (imported, not served) │
                    │                         │
                    │  services/*             │
                    │  platform_foundation/*  │
                    │  contracts/*            │
                    └─────────────────────────┘
```

Note: In the current in-memory architecture, each process has its own data.
When persistent stores are added, all processes will share the same database.
