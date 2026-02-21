"""
Tenant registry — manages tenant lifecycle and API key lookups.
In-memory for now; replace with database adapter for production.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import Any

from contracts.schemas.tenant import Tenant, TenantContext


class TenantRegistry:

    def __init__(self) -> None:
        self._tenants: dict[str, Tenant] = {}
        self._api_key_index: dict[str, str] = {}

    def register(self, tenant: Tenant) -> Tenant:
        if not tenant.api_key:
            tenant.api_key = f"maz_{secrets.token_hex(24)}"
        self._tenants[tenant.tenant_id] = tenant
        key_hash = _hash_key(tenant.api_key)
        self._api_key_index[key_hash] = tenant.tenant_id
        return tenant

    def unregister(self, tenant_id: str) -> bool:
        tenant = self._tenants.pop(tenant_id, None)
        if not tenant:
            return False
        key_hash = _hash_key(tenant.api_key)
        self._api_key_index.pop(key_hash, None)
        return True

    def get(self, tenant_id: str) -> Tenant | None:
        return self._tenants.get(tenant_id)

    def get_by_api_key(self, api_key: str) -> Tenant | None:
        key_hash = _hash_key(api_key)
        tenant_id = self._api_key_index.get(key_hash)
        if not tenant_id:
            return None
        return self._tenants.get(tenant_id)

    def resolve_context(self, api_key: str) -> TenantContext | None:
        """Resolve an API key to a tenant context. Returns None if invalid/disabled."""
        tenant = self.get_by_api_key(api_key)
        if not tenant or not tenant.enabled:
            return None
        return TenantContext(
            tenant_id=tenant.tenant_id,
            tenant_name=tenant.name,
            api_key=api_key,
        )

    def list_tenants(self) -> list[Tenant]:
        return list(self._tenants.values())

    def owns_client(self, tenant_id: str, client_name: str) -> bool:
        """Check if a tenant owns a specific client. Used for data isolation."""
        tenant = self._tenants.get(tenant_id)
        if not tenant:
            return False
        return any(c.name == client_name for c in tenant.clients)

    def rotate_api_key(self, tenant_id: str) -> str | None:
        tenant = self._tenants.get(tenant_id)
        if not tenant:
            return None
        old_hash = _hash_key(tenant.api_key)
        self._api_key_index.pop(old_hash, None)
        tenant.api_key = f"maz_{secrets.token_hex(24)}"
        new_hash = _hash_key(tenant.api_key)
        self._api_key_index[new_hash] = tenant.tenant_id
        return tenant.api_key


def _hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()
