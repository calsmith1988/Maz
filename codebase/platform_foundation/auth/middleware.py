"""
FastAPI middleware and dependency for tenant-aware request handling.
Extracts API key from header, resolves tenant context, and makes it
available to endpoint handlers via FastAPI dependency injection.

Note: do NOT use 'from __future__ import annotations' here —
FastAPI resolves parameter annotations at runtime for dependency injection,
and stringified annotations break Request detection in closures.
"""

from typing import Any

from contracts.schemas.tenant import TenantContext


TENANT_HEADER = "X-Tenant-Key"
INTERNAL_HEADER = "X-Internal-Key"

UNAUTHENTICATED_PATHS = frozenset({
    "/health",
    "/ready",
    "/docs",
    "/openapi.json",
    "/redoc",
})


def create_tenant_dependency(
    tenant_registry: Any,
    *,
    internal_key: str = "",
    auth_required: bool = False,
):
    """
    Factory that returns a FastAPI dependency function.
    When auth_required=False (dev/test), missing keys yield an anonymous context.
    When auth_required=True (production), missing keys return 401.
    """
    from fastapi import HTTPException, Request

    async def get_tenant_context(request: Request) -> TenantContext:
        path = request.url.path.rstrip("/")

        if path in UNAUTHENTICATED_PATHS or path.startswith("/dashboard"):
            return TenantContext(tenant_id="__anonymous__", tenant_name="anonymous")

        api_key = request.headers.get(TENANT_HEADER, "")

        if not api_key and internal_key:
            ik = request.headers.get(INTERNAL_HEADER, "")
            if ik == internal_key:
                return TenantContext(tenant_id="__internal__", tenant_name="internal")

        if not api_key:
            if auth_required:
                raise HTTPException(status_code=401, detail="Missing X-Tenant-Key header")
            return TenantContext(tenant_id="__anonymous__", tenant_name="anonymous")

        ctx = tenant_registry.resolve_context(api_key)
        if ctx is None:
            raise HTTPException(status_code=403, detail="Invalid or disabled tenant key")

        return ctx

    return get_tenant_context


def assert_tenant_owns_client(
    tenant_registry: Any,
    tenant_ctx: "TenantContext",
    client_name: str,
) -> None:
    """Raise 403 if the tenant does not own the given client."""
    from fastapi import HTTPException

    if tenant_ctx.tenant_id in ("__anonymous__", "__internal__"):
        return
    if not tenant_registry.owns_client(tenant_ctx.tenant_id, client_name):
        raise HTTPException(
            status_code=403,
            detail=f"Tenant '{tenant_ctx.tenant_name}' does not own client '{client_name}'",
        )
