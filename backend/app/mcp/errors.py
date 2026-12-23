import json
import uuid

from mcp.types import CallToolResult, TextContent

from app.core.exceptions import CommerceError


def commerce_error_result(exc: CommerceError) -> CallToolResult:
    """Convert a CommerceError into a structured MCP CallToolResult(isError=True)."""
    payload = {
        "error": {
            "code": exc.code,
            "message": exc.message,
            "details": exc.details,
        }
    }
    return CallToolResult(
        is_error=True,
        content=[TextContent(type="text", text=json.dumps(payload))],
        structured_content=payload,
    )


def unexpected_error_result(
    message: str = "An unexpected internal error occurred.",
) -> CallToolResult:
    """Return a safe structured error without leaking internal details or stack traces."""
    payload = {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": message,
            "details": {},
        }
    }
    return CallToolResult(
        is_error=True,
        content=[TextContent(type="text", text=json.dumps(payload))],
        structured_content=payload,
    )


def parse_uuid_arg(
    raw_id: str,
    *,
    code: str,
    message: str,
    status_code: int = 404,
    details: dict | None = None,
) -> uuid.UUID:
    """Parse a string UUID argument or raise a structured CommerceError."""
    try:
        return uuid.UUID(raw_id)
    except ValueError as exc:
        raise CommerceError(
            code=code,
            message=message,
            status_code=status_code,
            details=details or {},
        ) from exc
