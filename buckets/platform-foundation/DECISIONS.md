# Decisions

## D-801: Config and state are platform concerns

Avoid per-bucket custom config/state code that drifts over time.

## D-802: Fallbacks are mandatory, not optional

Retain model/provider fallback and expose runtime stats to operators.

## D-803: Observability by default

Tracing and logs must be built-in from first implementation, not bolted on later.

## D-804: Tenant isolation at the platform layer

Tenant identity resolved once (middleware), threaded as `TenantContext`, and enforced via `assert_tenant_owns_client()`. Services receive tenant context as a parameter — they never look it up themselves.

## D-805: Auth modes for dev/production

`MAZ_AUTH_REQUIRED=false` (default) allows anonymous access for development and testing. `MAZ_AUTH_REQUIRED=true` enforces API key on all business endpoints. Health/readiness stay unauthenticated for load balancers.

## D-806: API keys hashed at rest

Tenant API keys stored as SHA-256 hashes in the registry index. Raw keys never persisted in logs or state. Key rotation invalidates old key immediately.
