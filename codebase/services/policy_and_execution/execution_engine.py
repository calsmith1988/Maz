"""
Execution engine with operational safety (D-501, D-502).
- Idempotency: each execution gets a unique execution_id; duplicate dispatches are rejected
- Audit: every execution is recorded with before/after state, timestamps, correlation
- Retry: transient failures (network/5xx) are retried with backoff
- Revert context: persists enough state to construct reverse operations
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

from contracts.schemas.execution import ExecutionResult


@runtime_checkable
class AdsApiCallable(Protocol):
    """Structural protocol for API write dispatch. Satisfied by AmazonAdsIngestionClient."""

    async def request(
        self,
        *,
        method: str,
        endpoint: str,
        profile_id: str,
        marketplace: str,
        body: dict | None = ...,
        params: dict | None = ...,
        headers_override: dict | None = ...,
    ) -> Any: ...


TRANSIENT_ERRORS = ("timeout", "connection", "502", "503", "429", "rate")
MAX_RETRIES = 2
RETRY_BASE_DELAY = 1.0


class ExecutionEngine:
    """
    Executes approved actions with idempotency, audit, and retry (D-501, D-502).
    """

    def __init__(self, api_client: AdsApiCallable | None = None) -> None:
        self._api_client = api_client
        self._audit_log: list[dict[str, Any]] = []
        self._executed_ids: set[str] = set()

    async def execute(
        self,
        action: dict,
        *,
        idempotency_key: str | None = None,
        correlation_id: str = "",
    ) -> ExecutionResult:
        execution = action.get("execution", {}) or {}
        action_type = str(action.get("action_type", ""))
        execution_id = idempotency_key or f"exec-{uuid.uuid4().hex[:12]}"

        if idempotency_key and idempotency_key in self._executed_ids:
            prior = next(
                (e for e in reversed(self._audit_log) if e["execution_id"] == idempotency_key),
                None,
            )
            return ExecutionResult(
                success=prior["success"] if prior else True,
                action_type=action_type,
                details={"idempotent_replay": True, "original_execution_id": idempotency_key},
                audit_ref=idempotency_key,
            )

        before_state = execution.get("body", {}).get("previous_budget") if execution.get("body") else None
        requested_state = execution.get("body", {}) if execution.get("body") else {}

        if self._api_client is None:
            result = ExecutionResult(
                success=False,
                action_type=action_type,
                error="No API client configured for execution dispatch",
                audit_ref=execution_id,
            )
            self._record_audit(
                execution_id, action_type, correlation_id, result,
                before_state=before_state, requested_state=requested_state,
            )
            return result

        last_error = ""
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await self._api_client.request(
                    method=execution.get("method", "POST"),
                    endpoint=execution.get("endpoint", ""),
                    profile_id=execution.get("profile_id", ""),
                    marketplace=execution.get("marketplace", ""),
                    body=execution.get("body"),
                )
                result = ExecutionResult(
                    success=True,
                    action_type=action_type,
                    details={"response": response, "execution_id": execution_id, "attempts": attempt + 1},
                    audit_ref=execution_id,
                )
                self._executed_ids.add(execution_id)
                self._record_audit(
                    execution_id, action_type, correlation_id, result,
                    before_state=before_state, requested_state=requested_state,
                )
                return result
            except Exception as exc:
                last_error = str(exc)
                if attempt < MAX_RETRIES and _is_transient(last_error):
                    await asyncio.sleep(RETRY_BASE_DELAY * (2 ** attempt))
                    continue
                break

        result = ExecutionResult(
            success=False,
            action_type=action_type,
            error=last_error,
            details={"execution_id": execution_id, "attempts": MAX_RETRIES + 1},
            audit_ref=execution_id,
        )
        self._record_audit(
            execution_id, action_type, correlation_id, result,
            before_state=before_state, requested_state=requested_state,
        )
        return result

    def _record_audit(
        self,
        execution_id: str,
        action_type: str,
        correlation_id: str,
        result: ExecutionResult,
        *,
        before_state: Any = None,
        requested_state: Any = None,
    ) -> None:
        self._audit_log.append({
            "execution_id": execution_id,
            "action_type": action_type,
            "correlation_id": correlation_id,
            "success": result.success,
            "error": result.error,
            "before_state": before_state,
            "requested_state": requested_state,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def get_audit_log(self, *, limit: int = 100) -> list[dict[str, Any]]:
        return self._audit_log[-limit:]

    def get_execution(self, execution_id: str) -> dict[str, Any] | None:
        return next(
            (e for e in reversed(self._audit_log) if e["execution_id"] == execution_id),
            None,
        )


def _is_transient(error_msg: str) -> bool:
    lowered = error_msg.lower()
    return any(t in lowered for t in TRANSIENT_ERRORS)
