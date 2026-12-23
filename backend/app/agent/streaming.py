import json
from typing import Any, Literal

SSEEventType = Literal[
    "message_start",
    "assistant_delta",
    "tool_call_started",
    "tool_call_completed",
    "tool_call_failed",
    "cart_updated",
    "order_preview",
    "confirmation_required",
    "high_value_confirmation_required",
    "order_placed",
    "order_updated",
    "error",
    "message_done",
]


def format_sse_event(event_type: SSEEventType, data: dict[str, Any]) -> str:
    """Format a Server-Sent Event frame with JSON payload."""
    serialized = json.dumps(data, default=str)
    return f"event: {event_type}\ndata: {serialized}\n\n"


def sanitize_preview_for_event(preview: dict[str, Any]) -> dict[str, Any]:
    """Strip raw confirmation_id before emitting order_preview over SSE/API."""
    safe = dict(preview)
    safe.pop("confirmation_id", None)
    return safe
