from dataclasses import dataclass, field


@dataclass
class ClientConfig:
    """Client configuration for Amazon Ads management."""

    name: str
    marketplaces: list[str] = field(default_factory=list)
    profile_ids: dict[str, str] = field(default_factory=dict)
    acos_target: float = 25.0
    tacos_target: float = 15.0
    daily_budget_alert_threshold: float = 500.0
