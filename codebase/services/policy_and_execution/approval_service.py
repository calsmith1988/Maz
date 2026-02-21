"""
Approval lifecycle manager with revert support and full audit trail.
Phase-1: in-memory store. Swap to StateRepository for persistence.
"""

import uuid
from datetime import datetime, timezone
from typing import Any

from contracts.schemas.approvals import ApprovalRecord


class ApprovalService:

    def __init__(self) -> None:
        self._store: dict[str, ApprovalRecord] = {}
        self._audit_trail: list[dict[str, Any]] = []

    def create(
        self,
        *,
        action_type: str,
        description: str,
        details: dict[str, Any],
        recommendation_id: str = "",
    ) -> ApprovalRecord:
        approval_id = f"apr-{uuid.uuid4().hex[:12]}"
        record = ApprovalRecord(
            approval_id=approval_id,
            status="pending",
            action_type=action_type,
            description=description,
            details=details,
            recommendation_id=recommendation_id,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._store[approval_id] = record
        self._log("created", record)
        return record

    def resolve(
        self,
        *,
        approval_id: str,
        approved: bool,
        resolved_by: str = "api",
    ) -> ApprovalRecord:
        record = self._store.get(approval_id)
        if not record:
            raise KeyError(f"Approval not found: {approval_id}")
        if record.status != "pending":
            raise ValueError(f"Approval {approval_id} already resolved as {record.status}")
        record.status = "approved" if approved else "rejected"
        record.resolved_at = datetime.now(timezone.utc).isoformat()
        record.resolved_by = resolved_by
        self._log("approved" if approved else "rejected", record, resolved_by=resolved_by)
        return record

    def revert(
        self,
        *,
        approval_id: str,
        reverted_by: str = "api",
        reason: str = "",
    ) -> ApprovalRecord:
        """Mark an approved action as reverted. Only approved records can be reverted."""
        record = self._store.get(approval_id)
        if not record:
            raise KeyError(f"Approval not found: {approval_id}")
        if record.status != "approved":
            raise ValueError(f"Only approved records can be reverted, current status: {record.status}")
        record.status = "reverted"
        record.resolved_at = datetime.now(timezone.utc).isoformat()
        record.resolved_by = reverted_by
        self._log("reverted", record, resolved_by=reverted_by, reason=reason)
        return record

    def get(self, approval_id: str) -> ApprovalRecord | None:
        return self._store.get(approval_id)

    def list_pending(self) -> list[ApprovalRecord]:
        return [r for r in self._store.values() if r.status == "pending"]

    def list_all(self, *, limit: int = 100) -> list[ApprovalRecord]:
        """Return all approvals (most recent first), regardless of status."""
        records = list(self._store.values())
        records.sort(key=lambda r: r.created_at or "", reverse=True)
        return records[:limit]

    def list_by_status(self, status: str, *, limit: int = 100) -> list[ApprovalRecord]:
        return [r for r in self._store.values() if r.status == status][:limit]

    def get_audit_trail(self, *, approval_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        trail = self._audit_trail
        if approval_id:
            trail = [e for e in trail if e.get("approval_id") == approval_id]
        return trail[-limit:]

    def _log(self, action: str, record: ApprovalRecord, **extra: Any) -> None:
        self._audit_trail.append({
            "action": action,
            "approval_id": record.approval_id,
            "status": record.status,
            "action_type": record.action_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **extra,
        })
