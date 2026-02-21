from datetime import datetime, timezone


def build_trace_event(correlation_id: str, event: str, details: dict) -> dict:
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "correlation_id": correlation_id,
        "event": event,
        "details": details,
    }
