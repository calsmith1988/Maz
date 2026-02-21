"""
Tenant contract types for multi-tenant SaaS operation.
"""

from dataclasses import dataclass, field
from typing import Any

from contracts.schemas.client_config import ClientConfig


@dataclass
class TenantAdsCredentials:
    """Per-tenant Amazon Ads API credentials."""

    client_id: str = ""
    client_secret: str = ""
    refresh_token: str = ""


@dataclass
class Tenant:
    """
    A tenant represents an isolated organizational unit in the SaaS platform.
    Each tenant has its own clients, credentials, and data scope.
    """

    tenant_id: str
    name: str
    api_key: str = ""
    clients: list[ClientConfig] = field(default_factory=list)
    ads_credentials: TenantAdsCredentials = field(default_factory=TenantAdsCredentials)
    enabled: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def get_client(self, name: str) -> ClientConfig | None:
        return next((c for c in self.clients if c.name == name), None)

    @property
    def client_names(self) -> list[str]:
        return [c.name for c in self.clients]


@dataclass
class TenantContext:
    """
    Scoped context for the current request/operation.
    Threaded through the call chain to enforce data isolation.
    """

    tenant_id: str
    tenant_name: str = ""
    api_key: str = ""
