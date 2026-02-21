# Code Skeleton

This is a starter implementation layout that matches the bucket architecture.

## Goal

Give every bucket a concrete code home so work can begin immediately without layout decisions.

## Structure

- `apps/` - transport and process entrypoints
- `services/` - domain/business capabilities
- `platform_foundation/` - config/state/observability/runtime support
- `contracts/` - shared schemas and typed envelopes
- `tests/` - baseline test entrypoints

## How To Use

1. Start in one bucket only.
2. Keep service logic behind contracts.
3. Import from `contracts` rather than ad-hoc dict payloads.

## Quickstart (Current Starter)

Run from this `codebase` folder:

1. Ensure your existing project dependencies are installed.
2. Start API gateway:
   - `python -m apps.api_gateway.run`
3. Test endpoints:
   - `GET /health`
   - `POST /v1/read/account-snapshot`
   - `POST /v1/decisions/budget`

Example payload for budget decision:

```json
{
  "client": "Calgee",
  "marketplace": "US",
  "campaign": "Example Campaign",
  "current_budget": 50,
  "spend": 50,
  "sales": 300,
  "clicks": 42,
  "acos_target": 25
}
```
