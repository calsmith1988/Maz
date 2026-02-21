# Web Dashboard

## Purpose

Self-contained operations dashboard for day-to-day monitoring.

## How to access

Run the API gateway (`python -m apps.api_gateway.run`) and visit `http://localhost:8010/dashboard/`.

## Architecture

- `dashboard.py` — FastAPI sub-app mounted at `/dashboard` in the API gateway
- `static/index.html` — Single-page HTML/CSS/JS dashboard, no external dependencies or build tooling

## Dashboard sections

| Section | API source | What it shows |
|---|---|---|
| System Health | `/v1/dashboard/overview` | Status, client count, agent count |
| Canonical Data | `/v1/dashboard/overview` | Campaign and keyword row counts |
| Pending Approvals | `/v1/dashboard/overview` | Approval list with action types |
| Scheduler | `/v1/dashboard/overview` | Job list with enabled/interval status |
| Clients | `/v1/config/clients` | Client table with marketplaces and targets |
| Agent Status | `/v1/agents/status` | All agents with service, status, capabilities |
| Recent Traces | `/v1/orchestration/traces` | Latest trace events timeline |

## Rules

- No service imports — fetches all data from the API
- No build tooling required — static HTML served directly
- Auto-refreshes every 30 seconds
- Depends on contract-based API responses only
