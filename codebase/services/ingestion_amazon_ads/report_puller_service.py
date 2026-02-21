from __future__ import annotations

import logging

from contracts.schemas.ingestion import IngestionResult
from services.ingestion_amazon_ads.client import AmazonAdsIngestionClient

logger = logging.getLogger(__name__)


class ReportPullerService:
    """
    Native report pull workflow: request -> poll -> download (D-101).
    No legacy imports. Uses the native AmazonAdsIngestionClient.
    """

    def __init__(self, client: AmazonAdsIngestionClient | None = None) -> None:
        self._client = client
        self._owns_client = client is None

    async def _get_client(self) -> AmazonAdsIngestionClient:
        if self._client is None:
            self._client = AmazonAdsIngestionClient()
            self._owns_client = True
        return self._client

    async def pull(
        self,
        *,
        profile_id: str,
        marketplace: str,
        report_type: str,
        start_date: str,
        end_date: str,
        time_unit: str = "DAILY",
        poll_interval: int = 30,
        max_attempts: int = 60,
    ) -> IngestionResult:
        client = await self._get_client()
        try:
            report_id = await client.request_report(
                profile_id=profile_id,
                marketplace=marketplace,
                report_type=report_type,
                start_date=start_date,
                end_date=end_date,
                time_unit=time_unit,
            )
            logger.info(
                "Report requested: %s for %s/%s", report_id, marketplace, report_type
            )

            data = await client.poll_and_download_report(
                report_id=report_id,
                profile_id=profile_id,
                marketplace=marketplace,
                poll_interval=poll_interval,
                max_attempts=max_attempts,
            )

            return IngestionResult(
                success=True,
                report_id=report_id,
                status="COMPLETED",
                metadata={
                    "marketplace": marketplace,
                    "report_type": report_type,
                    "start_date": start_date,
                    "end_date": end_date,
                    "size_bytes": len(data),
                },
            )
        except TimeoutError as exc:
            return IngestionResult(success=False, status="TIMEOUT", error=str(exc))
        except Exception as exc:
            logger.exception("Report pull failed for %s/%s", marketplace, report_type)
            return IngestionResult(success=False, status="FAILED", error=str(exc))

    async def close(self) -> None:
        if self._client and self._owns_client:
            await self._client.close()
