import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.core.config import get_settings
from app.core.exceptions import CommerceError
from app.core.security import get_current_user
from app.db.session import SessionLocal, get_db
from app.models import User, UserProfile
from app.schemas.orders import (
    AcknowledgeHighValueRequest,
    AcknowledgeHighValueResponse,
    CancelOrderRequest,
    CancelOrderResponse,
    OrderListResponse,
    OrderPreviewResponse,
    OrderResponse,
    OrderTrackResponse,
    PlaceOrderRequest,
)
from app.services import orders as order_service

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _parse_order_uuid(order_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(order_id)
    except ValueError as exc:
        raise CommerceError(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found.",
            status_code=404,
        ) from exc


@router.post("/preview", response_model=OrderPreviewResponse)
def preview_order_endpoint(
    current_user: User = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    """Preview active cart, revalidate guardrails, and issue confirmation ID."""
    return order_service.preview_order(db, current_user, profile)


@router.post("/acknowledge-high-value", response_model=AcknowledgeHighValueResponse)
def acknowledge_high_value_endpoint(
    payload: AcknowledgeHighValueRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AcknowledgeHighValueResponse:
    """Acknowledge a high-value (> ₹2,000) confirmation challenge."""
    return order_service.acknowledge_high_value(
        db,
        current_user,
        payload.confirmation_id,
        payload.high_value_acknowledgment,
    )


@router.post("/place", response_model=OrderResponse)
def place_order_endpoint(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Transactionally place an order using a valid confirmation ID."""
    return order_service.place_order(
        db,
        current_user,
        profile,
        payload.confirmation_id,
        high_value_acknowledgment=payload.high_value_acknowledgment,
    )


@router.get("", response_model=OrderListResponse)
def list_orders_endpoint(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    """List the authenticated user's order history, newest first."""
    return order_service.list_orders(db, current_user, limit=limit, offset=offset)


@router.get("/latest", response_model=OrderResponse)
def get_latest_order_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Return the authenticated user's most recent order."""
    return order_service.get_latest_order(db, current_user)


@router.get("/{order_id}", response_model=OrderResponse)
def get_order_endpoint(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Return details of a specific user-owned order."""
    return order_service.get_order_detail(
        db, current_user, _parse_order_uuid(order_id)
    )


@router.get("/{order_id}/track", response_model=OrderTrackResponse)
def track_order_endpoint(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderTrackResponse:
    """Track a user-owned order with simulated status progression."""
    return order_service.track_order(
        db, current_user, _parse_order_uuid(order_id)
    )


@router.get("/{order_id}/stream")
async def stream_order_status_endpoint(
    order_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream live simulated status updates for a user-owned order over SSE."""
    order_uuid = _parse_order_uuid(order_id)
    initial_track = order_service.track_order(db, current_user, order_uuid)
    user_id = current_user.id
    poll_interval = max(1, min(3, get_settings().order_sim_step_seconds))
    terminal_statuses = {"DELIVERED", "CANCELLED"}

    async def event_generator():
        last_status = initial_track.order.status
        last_history_len = len(initial_track.order.status_history)

        yield f"event: order_status\ndata: {initial_track.model_dump_json()}\n\n"
        if last_status in terminal_statuses:
            yield f"event: stream_end\ndata: {json.dumps({'status': last_status})}\n\n"
            return

        ticks_without_change = 0
        while True:
            if await request.is_disconnected():
                break
            await asyncio.sleep(poll_interval)
            if await request.is_disconnected():
                break

            with SessionLocal() as stream_db:
                stream_user = stream_db.get(User, user_id)
                if stream_user is None:
                    break
                try:
                    current_track = order_service.track_order(
                        stream_db, stream_user, order_uuid
                    )
                except CommerceError:
                    break

            curr_status = current_track.order.status
            curr_len = len(current_track.order.status_history)
            if curr_status != last_status or curr_len != last_history_len:
                last_status = curr_status
                last_history_len = curr_len
                ticks_without_change = 0
                yield f"event: order_status\ndata: {current_track.model_dump_json()}\n\n"
                if curr_status in terminal_statuses:
                    yield f"event: stream_end\ndata: {json.dumps({'status': curr_status})}\n\n"
                    break
            else:
                ticks_without_change += 1
                if ticks_without_change >= 5:
                    ticks_without_change = 0
                    yield f"event: heartbeat\ndata: {json.dumps({'status': curr_status})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


@router.post("/{order_id}/cancel", response_model=CancelOrderResponse)
def cancel_order_endpoint(
    order_id: str,
    payload: CancelOrderRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CancelOrderResponse:
    """Cancel an eligible user-owned order."""
    reason = payload.reason if payload else None
    return order_service.cancel_order(
        db, current_user, _parse_order_uuid(order_id), reason=reason
    )
