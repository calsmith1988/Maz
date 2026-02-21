import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from contracts.schemas.client_config import ClientConfig

logger = logging.getLogger(__name__)


@dataclass
class RuntimeSettings:
    app_name: str = "maz-saas-rebuild"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    heartbeat_enabled: bool = False
    heartbeat_interval_minutes: int = 30


@dataclass
class MarketplaceEndpoints:
    endpoints: dict[str, str] = field(default_factory=lambda: {
        "US": "https://advertising-api.amazon.com",
        "CA": "https://advertising-api.amazon.com",
        "MX": "https://advertising-api.amazon.com",
        "UK": "https://advertising-api-eu.amazon.com",
        "GB": "https://advertising-api-eu.amazon.com",
        "DE": "https://advertising-api-eu.amazon.com",
        "FR": "https://advertising-api-eu.amazon.com",
        "ES": "https://advertising-api-eu.amazon.com",
        "IT": "https://advertising-api-eu.amazon.com",
        "NL": "https://advertising-api-eu.amazon.com",
        "SE": "https://advertising-api-eu.amazon.com",
        "PL": "https://advertising-api-eu.amazon.com",
        "IN": "https://advertising-api-eu.amazon.com",
        "AE": "https://advertising-api-eu.amazon.com",
        "JP": "https://advertising-api-fe.amazon.com",
        "AU": "https://advertising-api-fe.amazon.com",
        "SG": "https://advertising-api-fe.amazon.com",
    })


@dataclass
class AdsApiCredentials:
    client_id: str = ""
    client_secret: str = ""
    refresh_token: str = ""


@dataclass
class NativeSettings:
    runtime: RuntimeSettings = field(default_factory=RuntimeSettings)
    endpoints: MarketplaceEndpoints = field(default_factory=MarketplaceEndpoints)
    ads_credentials: AdsApiCredentials = field(default_factory=AdsApiCredentials)
    clients: list[ClientConfig] = field(default_factory=list)

    def get_client(self, name: str) -> ClientConfig | None:
        return next((c for c in self.clients if c.name == name), None)


_settings: NativeSettings | None = None


def get_settings() -> NativeSettings:
    """Get or lazily create settings from environment variables."""
    global _settings
    if _settings is None:
        _settings = _load_from_env()
    return _settings


def _load_from_env() -> NativeSettings:
    ads_credentials = AdsApiCredentials(
        client_id=os.environ.get("AMAZON_ADS_CLIENT_ID", ""),
        client_secret=os.environ.get("AMAZON_ADS_CLIENT_SECRET", ""),
        refresh_token=os.environ.get("AMAZON_ADS_REFRESH_TOKEN", ""),
    )

    config_file = os.environ.get("MAZ_CONFIG_FILE", "")
    clients: list[ClientConfig] = []
    runtime = RuntimeSettings()
    endpoints = MarketplaceEndpoints()

    if config_file:
        loaded = _load_config_file(config_file)
        if loaded:
            clients = loaded.get("clients", [])
            if loaded.get("endpoints"):
                endpoints = MarketplaceEndpoints(endpoints={**endpoints.endpoints, **loaded["endpoints"]})
            if loaded.get("heartbeat"):
                runtime.heartbeat_enabled = loaded["heartbeat"].get("enabled", False)
                runtime.heartbeat_interval_minutes = loaded["heartbeat"].get("interval_minutes", 30)
            # Config file credentials are env-var references — resolve them
            ads_cfg = loaded.get("ads_credentials", {})
            if ads_cfg:
                ads_credentials = AdsApiCredentials(
                    client_id=ads_credentials.client_id or ads_cfg.get("client_id", ""),
                    client_secret=ads_credentials.client_secret or ads_cfg.get("client_secret", ""),
                    refresh_token=ads_credentials.refresh_token or ads_cfg.get("refresh_token", ""),
                )

    return NativeSettings(
        runtime=runtime,
        endpoints=endpoints,
        ads_credentials=ads_credentials,
        clients=clients,
    )


def _load_config_file(path: str) -> dict | None:
    """Load config from a YAML or JSON file. Returns parsed dict or None on failure."""
    p = Path(path)
    if not p.is_file():
        logger.warning("Config file not found: %s", path)
        return None

    try:
        raw = p.read_text(encoding="utf-8")
    except Exception as exc:
        logger.warning("Failed to read config file %s: %s", path, exc)
        return None

    data: dict = {}
    if p.suffix in (".yaml", ".yml"):
        try:
            import yaml
            data = yaml.safe_load(raw) or {}
        except Exception as exc:
            logger.warning("Failed to parse YAML config %s: %s", path, exc)
            return None
    elif p.suffix == ".json":
        import json
        try:
            data = json.loads(raw) or {}
        except Exception as exc:
            logger.warning("Failed to parse JSON config %s: %s", path, exc)
            return None
    else:
        logger.warning("Unsupported config file format: %s", p.suffix)
        return None

    result: dict = {}

    # Parse clients
    raw_clients = data.get("clients", [])
    if isinstance(raw_clients, list):
        parsed_clients = []
        for c in raw_clients:
            if isinstance(c, dict) and c.get("name"):
                parsed_clients.append(ClientConfig(
                    name=c["name"],
                    marketplaces=c.get("marketplaces", []),
                    profile_ids={str(k): str(v) for k, v in c.get("profile_ids", {}).items()},
                    acos_target=float(c.get("acos_target", 25.0)),
                    tacos_target=float(c.get("tacos_target", 15.0)),
                    daily_budget_alert_threshold=float(c.get("daily_budget_alert_threshold", 500.0)),
                ))
        result["clients"] = parsed_clients

    # Parse marketplace endpoints
    ads_section = data.get("amazon_ads", {})
    if isinstance(ads_section, dict):
        ep = ads_section.get("marketplace_endpoints", {})
        if ep:
            result["endpoints"] = {str(k): str(v) for k, v in ep.items()}
        # Resolve credentials from env var names
        cid_env = ads_section.get("client_id_env", "")
        csec_env = ads_section.get("client_secret_env", "")
        rt_env = ads_section.get("refresh_token_env", "")
        result["ads_credentials"] = {
            "client_id": os.environ.get(cid_env, "") if cid_env else "",
            "client_secret": os.environ.get(csec_env, "") if csec_env else "",
            "refresh_token": os.environ.get(rt_env, "") if rt_env else "",
        }

    # Parse heartbeat
    hb = data.get("heartbeat", {})
    if isinstance(hb, dict):
        result["heartbeat"] = hb

    logger.info("Loaded config from %s: %d clients", path, len(result.get("clients", [])))
    return result


def configure(settings: NativeSettings) -> None:
    """Explicitly set settings. Used by app bootstrap and tests."""
    global _settings
    _settings = settings


def reset_settings() -> None:
    """Reset cached settings. Used by tests."""
    global _settings
    _settings = None
