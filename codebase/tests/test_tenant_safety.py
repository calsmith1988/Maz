"""
Tenant isolation and SaaS-readiness test suite.

Covers:
- Tenant registry: CRUD, API key resolution, key rotation, ownership checks
- Auth middleware: key enforcement, anonymous dev mode, production mode rejection
- Tenant isolation: cross-tenant data access blocked, same-tenant access allowed
- Process separation: entrypoints importable
- Multi-tenant config: tenants see only their own clients
"""

import os

import pytest
from fastapi.testclient import TestClient

from contracts.schemas.client_config import ClientConfig
from contracts.schemas.tenant import Tenant, TenantAdsCredentials, TenantContext
from platform_foundation.auth.tenant_registry import TenantRegistry
from platform_foundation.config.settings import NativeSettings, configure, reset_settings


# ===================================================================
# TENANT REGISTRY (unit tests, no HTTP)
# ===================================================================

class TestTenantRegistry:
    def test_register_and_get(self):
        reg = TenantRegistry()
        t = reg.register(Tenant(tenant_id="t1", name="Acme"))
        assert t.api_key.startswith("maz_")
        assert reg.get("t1") is t

    def test_get_by_api_key(self):
        reg = TenantRegistry()
        t = reg.register(Tenant(tenant_id="t1", name="Acme"))
        found = reg.get_by_api_key(t.api_key)
        assert found is t

    def test_invalid_key_returns_none(self):
        reg = TenantRegistry()
        assert reg.get_by_api_key("bogus") is None

    def test_resolve_context(self):
        reg = TenantRegistry()
        t = reg.register(Tenant(tenant_id="t1", name="Acme"))
        ctx = reg.resolve_context(t.api_key)
        assert ctx is not None
        assert ctx.tenant_id == "t1"
        assert ctx.tenant_name == "Acme"

    def test_disabled_tenant_returns_none(self):
        reg = TenantRegistry()
        reg.register(Tenant(tenant_id="t1", name="Acme", enabled=False))
        t = reg.get("t1")
        assert reg.resolve_context(t.api_key) is None

    def test_unregister(self):
        reg = TenantRegistry()
        t = reg.register(Tenant(tenant_id="t1", name="Acme"))
        key = t.api_key
        assert reg.unregister("t1") is True
        assert reg.get("t1") is None
        assert reg.get_by_api_key(key) is None

    def test_unregister_nonexistent(self):
        reg = TenantRegistry()
        assert reg.unregister("fake") is False

    def test_list_tenants(self):
        reg = TenantRegistry()
        reg.register(Tenant(tenant_id="t1", name="A"))
        reg.register(Tenant(tenant_id="t2", name="B"))
        assert len(reg.list_tenants()) == 2

    def test_rotate_api_key(self):
        reg = TenantRegistry()
        t = reg.register(Tenant(tenant_id="t1", name="Acme"))
        old_key = t.api_key
        new_key = reg.rotate_api_key("t1")
        assert new_key != old_key
        assert reg.get_by_api_key(old_key) is None
        assert reg.get_by_api_key(new_key) is t

    def test_rotate_nonexistent(self):
        reg = TenantRegistry()
        assert reg.rotate_api_key("fake") is None


class TestTenantOwnership:
    def test_owns_client(self):
        reg = TenantRegistry()
        reg.register(Tenant(
            tenant_id="t1", name="Acme",
            clients=[ClientConfig(name="ClientA"), ClientConfig(name="ClientB")],
        ))
        assert reg.owns_client("t1", "ClientA") is True
        assert reg.owns_client("t1", "ClientB") is True
        assert reg.owns_client("t1", "ClientC") is False

    def test_owns_client_unknown_tenant(self):
        reg = TenantRegistry()
        assert reg.owns_client("fake", "Client") is False


# ===================================================================
# HTTP — AUTH ENFORCEMENT (auth_required=true)
# ===================================================================

@pytest.fixture()
def auth_required_client():
    """Creates an app with MAZ_AUTH_REQUIRED=true and returns client + default API key."""
    old_val = os.environ.get("MAZ_AUTH_REQUIRED")
    os.environ["MAZ_AUTH_REQUIRED"] = "true"
    configure(NativeSettings(
        clients=[
            ClientConfig(name="AlphaClient", marketplaces=["US"], profile_ids={"US": "prof-a"}),
        ],
    ))
    from apps.api_gateway.app import create_api_app
    app = create_api_app()
    client = TestClient(app)

    # Extract the default tenant's API key by calling /ready (unauthenticated)
    # Then retrieve it from the tenant registry bootstrapped inside create_api_app
    # We need to find the key — use a known key via env var for determinism
    yield client

    if old_val is None:
        os.environ.pop("MAZ_AUTH_REQUIRED", None)
    else:
        os.environ["MAZ_AUTH_REQUIRED"] = old_val
    reset_settings()


@pytest.fixture()
def auth_required_client_with_key():
    """Creates an app with a known tenant key for auth testing."""
    old_val = os.environ.get("MAZ_AUTH_REQUIRED")
    old_key = os.environ.get("MAZ_DEFAULT_TENANT_KEY")
    os.environ["MAZ_AUTH_REQUIRED"] = "true"
    os.environ["MAZ_DEFAULT_TENANT_KEY"] = "maz_test_key_12345"
    configure(NativeSettings(
        clients=[
            ClientConfig(name="AlphaClient", marketplaces=["US"], profile_ids={"US": "prof-a"}),
        ],
    ))
    from apps.api_gateway.app import create_api_app
    app = create_api_app()
    client = TestClient(app)
    yield client, "maz_test_key_12345"

    if old_val is None:
        os.environ.pop("MAZ_AUTH_REQUIRED", None)
    else:
        os.environ["MAZ_AUTH_REQUIRED"] = old_val
    if old_key is None:
        os.environ.pop("MAZ_DEFAULT_TENANT_KEY", None)
    else:
        os.environ["MAZ_DEFAULT_TENANT_KEY"] = old_key
    reset_settings()


class TestAuthEnforcement:
    def test_health_is_unauthenticated(self, auth_required_client):
        resp = auth_required_client.get("/health")
        assert resp.status_code == 200

    def test_ready_is_unauthenticated(self, auth_required_client):
        resp = auth_required_client.get("/ready")
        assert resp.status_code == 200

    def test_v1_requires_auth(self, auth_required_client):
        resp = auth_required_client.get("/v1/config/clients")
        assert resp.status_code == 401

    def test_invalid_key_rejected(self, auth_required_client):
        resp = auth_required_client.get(
            "/v1/config/clients",
            headers={"X-Tenant-Key": "bad_key"},
        )
        assert resp.status_code == 403

    def test_valid_key_accepted(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.get(
            "/v1/config/clients",
            headers={"X-Tenant-Key": key},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] >= 1


# ===================================================================
# HTTP — ANONYMOUS DEV MODE (default, auth_required=false)
# ===================================================================

@pytest.fixture(autouse=False)
def _dev_mode_config():
    os.environ.pop("MAZ_AUTH_REQUIRED", None)
    configure(NativeSettings(
        clients=[
            ClientConfig(name="DevClient", marketplaces=["US"], profile_ids={"US": "prof-dev"}),
        ],
    ))
    yield
    reset_settings()


@pytest.fixture()
def dev_client(_dev_mode_config):
    from apps.api_gateway.app import create_api_app
    return TestClient(create_api_app())


class TestAnonymousDevMode:
    def test_anonymous_access_allowed(self, dev_client):
        resp = dev_client.get("/v1/config/clients")
        assert resp.status_code == 200

    def test_anonymous_can_read_settings(self, dev_client):
        resp = dev_client.get("/v1/config/settings")
        assert resp.status_code == 200

    def test_anonymous_can_access_agents(self, dev_client):
        resp = dev_client.get("/v1/agents/status")
        assert resp.status_code == 200


# ===================================================================
# HTTP — TENANT ENDPOINTS
# ===================================================================

class TestTenantEndpoints:
    def test_tenant_me_anonymous(self, dev_client):
        resp = dev_client.get("/v1/tenants/me")
        assert resp.status_code == 200
        data = resp.json()
        assert data["tenant_id"] == "__anonymous__"

    def test_tenants_list(self, dev_client):
        resp = dev_client.get("/v1/tenants")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] >= 1

    def test_tenant_me_with_key(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.get("/v1/tenants/me", headers={"X-Tenant-Key": key})
        assert resp.status_code == 200
        data = resp.json()
        assert data["tenant_id"] == "default"
        assert "clients" in data


# ===================================================================
# HTTP — CROSS-TENANT DATA ISOLATION
# ===================================================================

class TestCrossTenantIsolation:
    def test_tenant_sees_own_clients(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.get("/v1/config/clients", headers={"X-Tenant-Key": key})
        assert resp.status_code == 200
        names = [c["name"] for c in resp.json()["clients"]]
        assert "AlphaClient" in names

    def test_tenant_can_access_own_client_detail(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.get(
            "/v1/config/clients/AlphaClient",
            headers={"X-Tenant-Key": key},
        )
        assert resp.status_code == 200

    def test_tenant_cannot_access_other_client(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.get(
            "/v1/config/clients/SomeOtherClient",
            headers={"X-Tenant-Key": key},
        )
        assert resp.status_code == 403

    def test_tenant_cannot_ingest_other_client(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.post(
            "/v1/canonical/ingest",
            json={
                "client": "SomeOtherClient",
                "marketplace": "US",
                "profile_id": "prof-other",
                "rows": [],
            },
            headers={"X-Tenant-Key": key},
        )
        assert resp.status_code == 403

    def test_tenant_can_ingest_own_client(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.post(
            "/v1/canonical/ingest",
            json={
                "client": "AlphaClient",
                "marketplace": "US",
                "profile_id": "prof-a",
                "rows": [],
            },
            headers={"X-Tenant-Key": key},
        )
        assert resp.status_code == 200

    def test_tenant_cannot_run_snapshot_for_other_client(self, auth_required_client_with_key):
        client, key = auth_required_client_with_key
        resp = client.post(
            "/v1/read/account-snapshot",
            json={"client": "OtherClient", "marketplace": "US"},
            headers={"X-Tenant-Key": key},
        )
        assert resp.status_code == 403


# ===================================================================
# PROCESS SEPARATION
# ===================================================================

class TestProcessEntrypoints:
    def test_scheduler_run_importable(self):
        import apps.scheduler_worker.run as mod
        assert hasattr(mod, "main")

    def test_slack_run_importable(self):
        import apps.slack_gateway.run as mod
        assert hasattr(mod, "main")

    def test_api_run_importable(self):
        import apps.api_gateway.run as mod
        assert hasattr(mod, "main")


# ===================================================================
# TENANT CONTRACT SHAPES
# ===================================================================

class TestTenantContracts:
    def test_tenant_dataclass_fields(self):
        t = Tenant(tenant_id="t1", name="Test")
        assert t.enabled is True
        assert t.clients == []
        assert t.client_names == []

    def test_tenant_with_clients(self):
        t = Tenant(
            tenant_id="t1", name="Test",
            clients=[ClientConfig(name="C1"), ClientConfig(name="C2")],
        )
        assert t.client_names == ["C1", "C2"]
        assert t.get_client("C1") is not None
        assert t.get_client("C3") is None

    def test_tenant_context_fields(self):
        ctx = TenantContext(tenant_id="t1", tenant_name="Test")
        assert ctx.api_key == ""

    def test_tenant_ads_credentials(self):
        creds = TenantAdsCredentials(
            client_id="cid", client_secret="secret", refresh_token="token",
        )
        assert creds.client_id == "cid"


# ===================================================================
# READINESS CHECK INCLUDES TENANT COUNT
# ===================================================================

class TestReadinessIncludesTenants:
    def test_ready_shows_tenants(self, dev_client):
        resp = dev_client.get("/ready")
        assert resp.status_code == 200
        data = resp.json()
        assert "tenants" in data["checks"]
        assert data["checks"]["tenants"] >= 1
