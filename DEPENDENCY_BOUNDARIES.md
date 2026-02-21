# Dependency Boundaries

Use this to prevent recoupling while rebuilding.

## Allowed Import Direction

- `apps/*` -> may import `services/*`, `platform_foundation/*`, `contracts/*`
- `services/*` -> may import `platform_foundation/*`, `contracts/*`
- `platform_foundation/*` -> may import `contracts/*` only
- `contracts/*` -> imports should be internal only

## Disallowed

- `services/*` importing `apps/*`
- `platform_foundation/*` importing `services/*` or `apps/*`
- Cross-service direct table/file assumptions without contract

## Practical Rule

If you need data from another bucket, consume it through a contract-shaped service call or DTO, not by reaching into internal module structures.

## Legacy Exception (Closed)

Phase-1 compatibility wrappers previously imported legacy modules.
All wrappers have been replaced with native implementations.
Zero `backend.*` imports remain in `codebase/` as of this version.
