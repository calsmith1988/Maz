from __future__ import annotations

import logging
from typing import Any

from services.ingestion_amazon_ads.client import AmazonAdsIngestionClient

logger = logging.getLogger(__name__)


class ProfileDiscoveryService:
    """
    Native profile discovery via the Amazon Ads Profiles API.
    Used for onboarding and account mapping.
    """

    def __init__(self, client: AmazonAdsIngestionClient | None = None) -> None:
        self._client = client
        self._owns_client = client is None

    async def discover(self, marketplace: str = "US") -> dict[str, Any]:
        if self._client is None:
            self._client = AmazonAdsIngestionClient()
            self._owns_client = True

        try:
            profiles = await self._client.request(
                method="GET",
                endpoint="/v2/profiles",
                profile_id="",
                marketplace=marketplace,
            )
            if not isinstance(profiles, list):
                profiles = []

            accounts: dict[str, list[dict[str, str]]] = {}
            for p in profiles:
                account_info = p.get("accountInfo", {}) if isinstance(p, dict) else {}
                account_id = str(account_info.get("id", "unknown"))
                if account_id not in accounts:
                    accounts[account_id] = []
                accounts[account_id].append({
                    "profile_id": str(p.get("profileId", "")),
                    "marketplace": str(p.get("countryCode", "")),
                    "account_name": str(account_info.get("name", "")),
                    "type": str(account_info.get("type", "")),
                })

            return {
                "success": True,
                "accounts": accounts,
                "total_profiles": len(profiles),
            }
        except Exception as exc:
            logger.exception("Profile discovery failed for marketplace %s", marketplace)
            return {"success": False, "error": str(exc), "accounts": {}}

    async def close(self) -> None:
        if self._client and self._owns_client:
            await self._client.close()
