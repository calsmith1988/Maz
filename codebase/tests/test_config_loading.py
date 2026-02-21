"""Tests for config file loading (YAML, JSON, env-var resolution)."""

import json
import os
import textwrap

import pytest

from platform_foundation.config.settings import (
    NativeSettings,
    _load_config_file,
    _load_from_env,
    get_settings,
    reset_settings,
)


@pytest.fixture(autouse=True)
def _reset():
    reset_settings()
    yield
    reset_settings()


class TestYamlConfigLoading:
    def test_loads_clients_from_yaml(self, tmp_path):
        cfg = tmp_path / "config.yaml"
        cfg.write_text(textwrap.dedent("""\
            clients:
              - name: TestClient
                marketplaces: [US, UK]
                profile_ids:
                  US: "111"
                  UK: "222"
                acos_target: 20.0
                tacos_target: 10.0
                daily_budget_alert_threshold: 100.0
              - name: SecondClient
                marketplaces: [DE]
                profile_ids:
                  DE: "333"
        """))
        result = _load_config_file(str(cfg))
        assert result is not None
        assert len(result["clients"]) == 2
        assert result["clients"][0].name == "TestClient"
        assert result["clients"][0].profile_ids == {"US": "111", "UK": "222"}
        assert result["clients"][1].name == "SecondClient"

    def test_loads_marketplace_endpoints(self, tmp_path):
        cfg = tmp_path / "config.yaml"
        cfg.write_text(textwrap.dedent("""\
            amazon_ads:
              marketplace_endpoints:
                US: https://advertising-api.amazon.com
                JP: https://advertising-api-fe.amazon.com
              client_id_env: TEST_CID
              client_secret_env: TEST_CSEC
              refresh_token_env: TEST_RT
            clients: []
        """))
        os.environ["TEST_CID"] = "my-client-id"
        os.environ["TEST_CSEC"] = "my-secret"
        os.environ["TEST_RT"] = "my-token"
        try:
            result = _load_config_file(str(cfg))
            assert result is not None
            assert result["endpoints"]["US"] == "https://advertising-api.amazon.com"
            assert result["ads_credentials"]["client_id"] == "my-client-id"
        finally:
            os.environ.pop("TEST_CID", None)
            os.environ.pop("TEST_CSEC", None)
            os.environ.pop("TEST_RT", None)

    def test_returns_none_for_missing_file(self):
        result = _load_config_file("/nonexistent/path.yaml")
        assert result is None

    def test_returns_none_for_bad_yaml(self, tmp_path):
        cfg = tmp_path / "bad.yaml"
        cfg.write_text(":\n  :\n  - {\n")
        result = _load_config_file(str(cfg))
        assert result is None

    def test_loads_heartbeat_settings(self, tmp_path):
        cfg = tmp_path / "config.yaml"
        cfg.write_text(textwrap.dedent("""\
            heartbeat:
              enabled: true
              interval_minutes: 15
            clients: []
        """))
        result = _load_config_file(str(cfg))
        assert result is not None
        assert result["heartbeat"]["enabled"] is True
        assert result["heartbeat"]["interval_minutes"] == 15


class TestJsonConfigLoading:
    def test_loads_clients_from_json(self, tmp_path):
        cfg = tmp_path / "config.json"
        cfg.write_text(json.dumps({
            "clients": [
                {"name": "JsonClient", "marketplaces": ["US"], "profile_ids": {"US": "999"}}
            ]
        }))
        result = _load_config_file(str(cfg))
        assert result is not None
        assert len(result["clients"]) == 1
        assert result["clients"][0].name == "JsonClient"


class TestEndToEndSettings:
    def test_env_var_triggers_config_file_load(self, tmp_path):
        cfg = tmp_path / "config.yaml"
        cfg.write_text(textwrap.dedent("""\
            amazon_ads:
              client_id_env: ""
              client_secret_env: ""
              refresh_token_env: ""
            clients:
              - name: E2EClient
                marketplaces: [US]
                profile_ids:
                  US: "555"
        """))
        os.environ["MAZ_CONFIG_FILE"] = str(cfg)
        try:
            settings = _load_from_env()
            assert len(settings.clients) == 1
            assert settings.clients[0].name == "E2EClient"
        finally:
            os.environ.pop("MAZ_CONFIG_FILE", None)

    def test_get_settings_uses_config_file(self, tmp_path):
        cfg = tmp_path / "config.yaml"
        cfg.write_text(textwrap.dedent("""\
            clients:
              - name: CachedClient
                marketplaces: [DE]
                profile_ids:
                  DE: "777"
        """))
        os.environ["MAZ_CONFIG_FILE"] = str(cfg)
        try:
            s = get_settings()
            assert len(s.clients) == 1
            assert s.clients[0].name == "CachedClient"
        finally:
            os.environ.pop("MAZ_CONFIG_FILE", None)

    def test_real_config_yaml(self):
        """Validates the actual project config.yaml if present."""
        import pathlib
        real = pathlib.Path(__file__).resolve().parent.parent.parent / "config.yaml"
        if not real.is_file():
            pytest.skip("config.yaml not present in project root")
        os.environ["MAZ_CONFIG_FILE"] = str(real)
        try:
            s = _load_from_env()
            assert len(s.clients) >= 10
            names = [c.name for c in s.clients]
            assert "Calgee" in names
        finally:
            os.environ.pop("MAZ_CONFIG_FILE", None)
