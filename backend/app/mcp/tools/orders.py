from typing import Annotated

from mcp.server import MCPServer
from pydantic import Field

from app.core.exceptions import CommerceError
from app.db.session import SessionLocal
from app.mcp.auth import resolve_authenticated_user_and_profile
from app.mcp.errors import (
    commerce_error_result,
    parse_uuid_arg,
    unexpected_error_result,
)
from app.schemas.orders import (
    CancelOrderResponse,
    OrderPreviewResponse,
    OrderResponse,
    OrderTrackResponse,
)
from app.services import orders as order_service


def register_order_tools(mcp: MCPServer) -> None:
    """Register mandatory order preview, placement, tracking, and cancellation tools."""

    @mcp.tool(
        name="preview_order",
        description=(
            "Preview the authenticated user's active cart, revalidate all safety "
            "guardrails, and issue a short-lived confirmation_id without creating an order. "
            "IMPORTANT: The order preview MUST be shown to the user for explicit "
            "confirmation before calling place_order."
        ),
        structured_output=True,
    )
    def preview_order() -> OrderPreviewResponse:
        try:
            with SessionLocal() as db:
                user, profile = resolve_authenticated_user_and_profile(db)
                return order_service.preview_order(db, user, profile)
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to preview order.")  # type: ignore[return-value]

    @mcp.tool(
        name="place_order",
        description=(
            "Transactionally place an order using a valid confirmation_id obtained "
            "from preview_order after explicit user confirmation. For orders above "
            "INR 2,000, the first attempt returns HIGH_VALUE_CONFIRMATION_REQUIRED "
            "with a high_value_acknowledgment challenge token that must be confirmed "
            "by the user and passed back on the second attempt."
        ),
        structured_output=True,
    )
    def place_order(
        confirmation_id: Annotated[str, Field(min_length=1)],
        high_value_acknowledgment: str | None = None,
    ) -> OrderResponse:
        try:
            with SessionLocal() as db:
                user, profile = resolve_authenticated_user_and_profile(db)
                return order_service.place_order(
                    db,
                    user,
                    profile,
                    confirmation_id,
                    high_value_acknowledgment=high_value_acknowledgment,
                )
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to place order.")  # type: ignore[return-value]

    @mcp.tool(
        name="track_order",
        description=(
            "Track a user-owned order by order_id (or the user's latest order if "
            "order_id is omitted), returning current simulated status, complete "
            "status history, ETA, and cancellation eligibility."
        ),
        structured_output=True,
    )
    def track_order(
        order_id: str | None = None,
    ) -> OrderTrackResponse:
        try:
            with SessionLocal() as db:
                user, _ = resolve_authenticated_user_and_profile(db)
                if order_id is None:
                    latest = order_service.get_latest_order(db, user)
                    order_uuid = latest.id
                else:
                    order_uuid = parse_uuid_arg(
                        order_id,
                        code="ORDER_NOT_FOUND",
                        message=f"Order '{order_id}' not found.",
                    )
                return order_service.track_order(db, user, order_uuid)
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to track order.")  # type: ignore[return-value]

    @mcp.tool(
        name="cancel_order",
        description=(
            "Cancel a user-owned order if its current status is PLACED, ACCEPTED, "
            "or PREPARING. Rejects orders that are OUT_FOR_DELIVERY or DELIVERED."
        ),
        structured_output=True,
    )
    def cancel_order(
        order_id: Annotated[str, Field(min_length=1)],
        reason: Annotated[str | None, Field(max_length=255)] = None,
    ) -> CancelOrderResponse:
        try:
            order_uuid = parse_uuid_arg(
                order_id,
                code="ORDER_NOT_FOUND",
                message=f"Order '{order_id}' not found.",
            )
            with SessionLocal() as db:
                user, _ = resolve_authenticated_user_and_profile(db)
                return order_service.cancel_order(
                    db, user, order_uuid, reason=reason
                )
        except CommerceError as exc:
            return commerce_error_result(exc)  # type: ignore[return-value]
        except Exception:
            return unexpected_error_result("Failed to cancel order.")  # type: ignore[return-value]
