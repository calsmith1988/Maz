from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from contracts.schemas.ingestion import ReportStatus
from platform_foundation.config.settings import get_settings

logger = logging.getLogger(__name__)

REGION_ENDPOINTS: dict[str, str] = {
    # North America
    "US": "https://advertising-api.amazon.com",
    "CA": "https://advertising-api.amazon.com",
    "MX": "https://advertising-api.amazon.com",
    "BR": "https://advertising-api.amazon.com",
    # Europe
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
    "TR": "https://advertising-api-eu.amazon.com",
    # Far East
    "JP": "https://advertising-api-fe.amazon.com",
    "AU": "https://advertising-api-fe.amazon.com",
    "SG": "https://advertising-api-fe.amazon.com",
}

TOKEN_URL = "https://api.amazon.com/auth/o2/token"


@dataclass
class RetryConfig:
    max_retries: int = 3
    base_delay: float = 2.0
    max_delay: float = 60.0
    retry_statuses: frozenset[int] = field(
        default_factory=lambda: frozenset({429, 500, 502, 503})
    )


class AmazonAdsIngestionClient:
    """
    Native Amazon Ads API client.
    - Region endpoint routing: NA / EU / FE  (D-103)
    - OAuth2 token refresh
    - v3 Reporting API flow  (D-101)
    - /adsApi/v1/* write/query compatibility  (D-102)
    - 429 rate-limit retry with backoff  (D-104)
    - 425 duplicate report handling  (D-104)
    """

    def __init__(
        self,
        *,
        client_id: str = "",
        client_secret: str = "",
        refresh_token: str = "",
        endpoint_overrides: dict[str, str] | None = None,
        retry_config: RetryConfig | None = None,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        if not client_id:
            settings = get_settings()
            client_id = settings.ads_credentials.client_id
            client_secret = settings.ads_credentials.client_secret
            refresh_token = settings.ads_credentials.refresh_token

        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._endpoint_overrides = endpoint_overrides or {}
        self._retry = retry_config or RetryConfig()
        self._session = session
        self._owns_session = session is None
        self._access_token: str = ""

    # ------------------------------------------------------------------
    # Region routing
    # ------------------------------------------------------------------

    def _resolve_endpoint(self, marketplace: str) -> str:
        if marketplace in self._endpoint_overrides:
            return self._endpoint_overrides[marketplace]
        endpoint = REGION_ENDPOINTS.get(marketplace.upper())
        if not endpoint:
            raise ValueError(
                f"Unsupported marketplace: {marketplace}. "
                f"Supported: {sorted(REGION_ENDPOINTS.keys())}"
            )
        return endpoint

    # ------------------------------------------------------------------
    # Session & auth
    # ------------------------------------------------------------------

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        return self._session

    async def _refresh_access_token(self) -> str:
        if not self._refresh_token:
            raise RuntimeError("No refresh token configured for Amazon Ads API")
        session = await self._ensure_session()
        async with session.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "refresh_token": self._refresh_token,
            },
        ) as resp:
            data = await resp.json()
            if "access_token" not in data:
                raise RuntimeError(f"Token refresh failed: {data}")
            self._access_token = data["access_token"]
            return self._access_token

    def _build_headers(self, profile_id: str) -> dict[str, str]:
        headers: dict[str, str] = {
            "Amazon-Advertising-API-ClientId": self._client_id,
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/vnd.amazon.ads.v3+json",
        }
        if profile_id:
            headers["Amazon-Advertising-API-Scope"] = profile_id
        return headers

    # ------------------------------------------------------------------
    # Generic request with retry / 425 / 429 handling
    # ------------------------------------------------------------------

    async def request(
        self,
        *,
        method: str,
        endpoint: str,
        profile_id: str,
        marketplace: str,
        body: dict | None = None,
        params: dict | None = None,
        headers_override: dict | None = None,
    ) -> Any:
        if not self._access_token:
            await self._refresh_access_token()

        base_url = self._resolve_endpoint(marketplace)
        url = f"{base_url}{endpoint}"
        headers = self._build_headers(profile_id)
        if headers_override:
            headers.update(headers_override)

        session = await self._ensure_session()
        token_refreshed = False

        for attempt in range(self._retry.max_retries + 1):
            try:
                async with session.request(
                    method, url, json=body, params=params, headers=headers
                ) as resp:
                    # 425 = duplicate report request; treat as idempotent success
                    if resp.status == 425:
                        data = (
                            await resp.json()
                            if resp.content_type
                            and "json" in resp.content_type
                            else {}
                        )
                        logger.info("425 duplicate for %s %s", method, endpoint)
                        return data

                    # 401 = token expired; refresh once then retry
                    if resp.status == 401 and not token_refreshed:
                        await self._refresh_access_token()
                        headers = self._build_headers(profile_id)
                        if headers_override:
                            headers.update(headers_override)
                        token_refreshed = True
                        continue

                    # Retryable server / rate-limit errors
                    if (
                        resp.status in self._retry.retry_statuses
                        and attempt < self._retry.max_retries
                    ):
                        retry_after = float(
                            resp.headers.get(
                                "Retry-After",
                                self._retry.base_delay * (2**attempt),
                            )
                        )
                        delay = min(retry_after, self._retry.max_delay)
                        logger.warning(
                            "Retryable %d on %s %s, waiting %.1fs (%d/%d)",
                            resp.status,
                            method,
                            url,
                            delay,
                            attempt + 1,
                            self._retry.max_retries,
                        )
                        await asyncio.sleep(delay)
                        continue

                    resp.raise_for_status()

                    if resp.content_type and "json" in resp.content_type:
                        return await resp.json()
                    return await resp.text()

            except aiohttp.ClientError as exc:
                if attempt < self._retry.max_retries:
                    delay = min(
                        self._retry.base_delay * (2**attempt), self._retry.max_delay
                    )
                    logger.warning(
                        "Network error on %s %s: %s, retrying in %.1fs",
                        method, url, exc, delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise

        raise RuntimeError(f"Request to {method} {url} failed after retries")

    # ------------------------------------------------------------------
    # v3 Reporting API
    # ------------------------------------------------------------------

    async def request_report(
        self,
        *,
        profile_id: str,
        marketplace: str,
        report_type: str,
        start_date: str,
        end_date: str,
        time_unit: str = "DAILY",
    ) -> str:
        """Request a report via v3 Reporting API. Returns report_id."""
        body = {
            "startDate": start_date,
            "endDate": end_date,
            "configuration": {
                "reportTypeId": report_type,
                "timeUnit": time_unit,
                "format": "GZIP_JSON",
            },
        }
        response = await self.request(
            method="POST",
            endpoint="/reporting/reports",
            profile_id=profile_id,
            marketplace=marketplace,
            body=body,
        )
        report_id = response.get("reportId", "") if isinstance(response, dict) else ""
        if not report_id:
            raise RuntimeError(f"No reportId in response: {response}")
        return report_id

    async def poll_report_status(
        self,
        *,
        report_id: str,
        profile_id: str,
        marketplace: str,
    ) -> ReportStatus:
        """Check report status via v3 Reporting API."""
        response = await self.request(
            method="GET",
            endpoint=f"/reporting/reports/{report_id}",
            profile_id=profile_id,
            marketplace=marketplace,
        )
        if not isinstance(response, dict):
            response = {}
        return ReportStatus(
            report_id=report_id,
            status=response.get("status", "UNKNOWN"),
            url=response.get("url", ""),
            failure_reason=response.get("failureReason", ""),
        )

    async def download_report(self, *, url: str) -> bytes:
        """Download a completed report from its pre-signed URL."""
        session = await self._ensure_session()
        async with session.get(url) as resp:
            resp.raise_for_status()
            return await resp.read()

    async def poll_and_download_report(
        self,
        *,
        report_id: str,
        profile_id: str,
        marketplace: str,
        poll_interval: int = 30,
        max_attempts: int = 60,
    ) -> bytes:
        """Poll until complete, then download. Returns raw report bytes."""
        for _ in range(max_attempts):
            status = await self.poll_report_status(
                report_id=report_id,
                profile_id=profile_id,
                marketplace=marketplace,
            )
            if status.status == "COMPLETED" and status.url:
                return await self.download_report(url=status.url)
            if status.status == "FAILED":
                raise RuntimeError(
                    f"Report {report_id} failed: {status.failure_reason}"
                )
            await asyncio.sleep(poll_interval)
        raise TimeoutError(
            f"Report {report_id} did not complete after {max_attempts} polls"
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def close(self) -> None:
        if self._session and self._owns_session and not self._session.closed:
            await self._session.close()
