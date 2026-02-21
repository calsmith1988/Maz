"""
Standard API response formatting.
Wraps service outputs in consistent paginated/error envelopes.
Business logic stays in services; this only handles presentation.
"""

from __future__ import annotations

from typing import Any


def paginated_list(
    items: list[Any],
    *,
    total: int | None = None,
    offset: int = 0,
    limit: int = 50,
    resource: str = "items",
) -> dict[str, Any]:
    """Wrap a list in a standard paginated response."""
    page = items[offset : offset + limit]
    actual_total = total if total is not None else len(items)
    return {
        resource: page,
        "pagination": {
            "offset": offset,
            "limit": limit,
            "count": len(page),
            "total": actual_total,
            "has_more": (offset + limit) < actual_total,
        },
    }


def error_envelope(
    status: int,
    message: str,
    *,
    code: str = "",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Standard error response shape."""
    result: dict[str, Any] = {
        "error": {
            "status": status,
            "message": message,
        },
    }
    if code:
        result["error"]["code"] = code
    if details:
        result["error"]["details"] = details
    return result


def success_envelope(
    data: Any,
    *,
    message: str = "ok",
) -> dict[str, Any]:
    """Standard success response shape."""
    return {
        "status": "ok",
        "message": message,
        "data": data,
    }
