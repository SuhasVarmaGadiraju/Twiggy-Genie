import hashlib
import hmac
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import CommerceError
from app.models import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Restaurant,
    User,
    UserProfile,
)
from app.schemas.cart import CartRestaurantSummary
from app.schemas.orders import (
    AcknowledgeHighValueResponse,
    CancelOrderResponse,
    OrderItemResponse,
    OrderListResponse,
    OrderPreviewItem,
    OrderPreviewResponse,
    OrderResponse,
    OrderStatusEvent,
    OrderTrackResponse,
)
from app.services.availability import require_restaurant_open
from app.services.cart import get_or_create_active_cart
from app.services.eta import calculate_cart_eta
from app.services.guardrails import (
    resolve_effective_allergens,
    resolve_effective_budget,
    resolve_effective_diet,
    validate_budget,
    validate_dish_allergens,
    validate_dish_diet,
)
from app.services.order_simulator import (
    CANCELLABLE_STATUSES,
    reconcile_order_status,
)


def _utc_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _compute_cart_fingerprint(
    restaurant_id: str, items: list[tuple[str, int, int]]
) -> str:
    payload = {
        "restaurant_id": restaurant_id,
        "items": sorted(items, key=lambda x: x[0]),
    }
    return hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()


def _compute_constraint_fingerprint(
    effective_diet: str, effective_allergens: list[str], applicable_budget: int | None
) -> str:
    payload = {
        "diet": effective_diet,
        "allergens": sorted(effective_allergens),
        "budget": applicable_budget,
    }
    return hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()


def _validate_and_snapshot_cart(
    db: Session,
    cart: Cart,
    profile: UserProfile,
) -> tuple[
    Restaurant,
    list[tuple[CartItem, Dish, int]],
    int,
    int,
    bool,
    str,
    str,
]:
    """Load and revalidate active cart items, guardrails, availability, and ETA."""
    items_rows = db.scalars(
        select(CartItem)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.created_at.asc())
        .with_for_update()
    ).all()

    if not items_rows or not cart.restaurant_id:
        raise CommerceError(
            code="EMPTY_CART",
            message="Cannot preview or place an order with an empty cart.",
            status_code=422,
        )

    rest = db.get(Restaurant, cart.restaurant_id)
    if rest is None:
        raise CommerceError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{cart.restaurant_id}' not found.",
            status_code=404,
        )
    require_restaurant_open(rest)

    dish_ids = [row.dish_id for row in items_rows]
    dishes_map = {
        d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()
    }

    effective_diet = resolve_effective_diet(profile.diet, cart.active_diet_override)
    effective_allergens = resolve_effective_allergens(
        profile.allergens, cart.active_extra_allergens
    )
    applicable_budget = resolve_effective_budget(
        profile.budget, cart.active_max_budget
    )

    resolved: list[tuple[CartItem, Dish, int]] = []
    fingerprint_items: list[tuple[str, int, int]] = []
    total_amount = 0
    prep_minutes_list: list[int] = []

    for row in items_rows:
        dish = dishes_map.get(row.dish_id)
        if dish is None:
            raise CommerceError(
                code="DISH_NOT_FOUND",
                message=f"Dish '{row.dish_id}' is no longer available.",
                status_code=404,
            )
        validate_dish_diet(dish, effective_diet)
        validate_dish_allergens(dish, effective_allergens)
        subtotal = dish.price * row.quantity
        total_amount += subtotal
        prep_minutes_list.append(dish.prep_minutes)
        resolved.append((row, dish, subtotal))
        fingerprint_items.append((dish.id, row.quantity, dish.price))

    validate_budget(total_amount, applicable_budget)

    eta = calculate_cart_eta(prep_minutes_list, rest.lat, rest.lng)
    cart_fp = _compute_cart_fingerprint(rest.id, fingerprint_items)
    constraint_fp = _compute_constraint_fingerprint(
        effective_diet, effective_allergens, applicable_budget
    )
    return (
        rest,
        resolved,
        total_amount,
        eta.eta_minutes,
        eta.is_estimated,
        cart_fp,
        constraint_fp,
    )


def preview_order(
    db: Session,
    user: User,
    profile: UserProfile,
    *,
    now: datetime | None = None,
) -> OrderPreviewResponse:
    """Validate the active cart and issue an expiring, single-use confirmation token."""
    settings = get_settings()
    current_time = _utc_now(now)
    cart = get_or_create_active_cart(db, user.id, for_update=True)

    (
        rest,
        resolved,
        total_amount,
        eta_minutes,
        eta_is_estimated,
        cart_fp,
        constraint_fp,
    ) = _validate_and_snapshot_cart(db, cart, profile)

    high_value_required = total_amount > settings.high_value_order_threshold
    raw_token = secrets.token_urlsafe(32)
    expires_at = current_time + timedelta(seconds=settings.order_confirmation_ttl_seconds)

    confirmation = OrderConfirmation(
        token_hash=_hash_token(raw_token),
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        cart_fingerprint=cart_fp,
        constraint_fingerprint=constraint_fp,
        validated_total=total_amount,
        high_value_required=high_value_required,
        created_at=current_time,
        expires_at=expires_at,
    )
    db.add(confirmation)
    db.commit()

    warnings: list[str] = []
    if high_value_required:
        warnings.append(
            f"Order total ₹{total_amount} exceeds ₹{settings.high_value_order_threshold}; "
            "explicit high-value acknowledgment is required before placement."
        )

    return OrderPreviewResponse(
        confirmation_id=raw_token,
        expires_at=expires_at,
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant=CartRestaurantSummary(
            id=rest.id,
            name=rest.name,
            city=rest.city,
            cuisine=rest.cuisine,
            open_hours=rest.open_hours,
            is_open=rest.is_open,
        ),
        items=[
            OrderPreviewItem(
                item_id=row.id,
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price=dish.price,
                quantity=row.quantity,
                subtotal=subtotal,
            )
            for row, dish, subtotal in resolved
        ],
        total_amount=total_amount,
        estimated_eta_minutes=eta_minutes,
        eta_is_estimated=eta_is_estimated,
        confirmation_required=True,
        high_value_confirmation_required=high_value_required,
        warnings=warnings,
    )


def _load_valid_confirmation_for_update(
    db: Session,
    user: User,
    confirmation_id: str,
    current_time: datetime,
) -> OrderConfirmation:
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError(
            code="CONFIRMATION_REQUIRED",
            message="A valid confirmation_id from preview_order is required.",
            status_code=422,
        )

    token_hash = _hash_token(confirmation_id.strip())
    conf = db.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.token_hash == token_hash)
        .with_for_update()
    )
    if conf is None or conf.user_id != user.id:
        raise CommerceError(
            code="CONFIRMATION_INVALID",
            message="Confirmation ID is invalid.",
            status_code=422,
        )
    if conf.consumed_at is not None:
        raise CommerceError(
            code="CONFIRMATION_USED",
            message="Confirmation ID has already been used.",
            status_code=409,
        )
    if conf.invalidated:
        raise CommerceError(
            code="CONFIRMATION_INVALIDATED",
            message="Confirmation ID has been invalidated.",
            status_code=409,
        )
    expires_at = _utc_now(conf.expires_at)
    if current_time > expires_at:
        raise CommerceError(
            code="CONFIRMATION_EXPIRED",
            message="Confirmation ID has expired. Please preview your order again.",
            status_code=409,
        )
    return conf


def acknowledge_high_value(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_acknowledgment: str,
    *,
    now: datetime | None = None,
) -> AcknowledgeHighValueResponse:
    """Satisfy the second-stage high-value challenge for orders above ₹2,000."""
    current_time = _utc_now(now)
    conf = _load_valid_confirmation_for_update(
        db, user, confirmation_id, current_time
    )
    if not conf.high_value_required or not conf.high_value_challenge_hash:
        raise CommerceError(
            code="HIGH_VALUE_CONFIRMATION_INVALID",
            message="No high-value confirmation challenge is active for this confirmation.",
            status_code=422,
        )
    if not hmac.compare_digest(
        _hash_token(high_value_acknowledgment.strip()), conf.high_value_challenge_hash
    ):
        raise CommerceError(
            code="HIGH_VALUE_CONFIRMATION_INVALID",
            message="High-value acknowledgment token is invalid.",
            status_code=422,
        )

    conf.high_value_acknowledged_at = current_time
    db.commit()
    return AcknowledgeHighValueResponse(
        acknowledged=True,
        acknowledged_at=current_time,
        expires_at=_utc_now(conf.expires_at),
    )


def _to_order_response(db: Session, order: Order) -> OrderResponse:
    rest = db.get(Restaurant, order.restaurant_id)
    rest_name = rest.name if rest else order.restaurant_id
    items = db.scalars(
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.dish_id.asc())
    ).all()
    history = db.scalars(
        select(OrderStatusHistory)
        .where(OrderStatusHistory.order_id == order.id)
        .order_by(OrderStatusHistory.recorded_at.asc())
    ).all()

    return OrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=rest_name,
        status=order.status,
        total_amount=order.total_amount,
        estimated_eta_minutes=order.estimated_eta_minutes,
        eta_is_estimated=order.eta_is_estimated,
        delivery_address=order.delivery_address,
        delivery_city=order.delivery_city,
        placed_at=order.placed_at,
        updated_at=order.updated_at,
        cancelled_at=order.cancelled_at,
        cancellation_reason=order.cancellation_reason,
        cancellable=order.status in CANCELLABLE_STATUSES,
        is_simulated=True,
        items=[
            OrderItemResponse(
                id=i.id,
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                unit_price=i.unit_price,
                quantity=i.quantity,
                subtotal=i.subtotal,
            )
            for i in items
        ],
        status_history=[
            OrderStatusEvent(status=h.status, recorded_at=h.recorded_at)
            for h in history
        ],
    )


def place_order(
    db: Session,
    user: User,
    profile: UserProfile,
    confirmation_id: str,
    high_value_acknowledgment: str | None = None,
    *,
    now: datetime | None = None,
) -> OrderResponse:
    """Atomically validate confirmation, guardrails, and cart state, then place order."""
    settings = get_settings()
    current_time = _utc_now(now)

    conf = _load_valid_confirmation_for_update(
        db, user, confirmation_id, current_time
    )

    cart = db.scalar(
        select(Cart)
        .where(Cart.id == conf.cart_id, Cart.user_id == user.id)
        .with_for_update()
    )
    if cart is None or cart.status != "active" or cart.version != conf.cart_version:
        raise CommerceError(
            code="CART_CHANGED",
            message="Your cart has changed since preview. Please preview your order again.",
            status_code=409,
        )

    (
        rest,
        resolved,
        total_amount,
        eta_minutes,
        eta_is_estimated,
        cart_fp,
        constraint_fp,
    ) = _validate_and_snapshot_cart(db, cart, profile)

    if total_amount != conf.validated_total:
        raise CommerceError(
            code="ORDER_TOTAL_CHANGED",
            message="Order total has changed since preview. Please preview your order again.",
            status_code=409,
        )
    if cart_fp != conf.cart_fingerprint:
        raise CommerceError(
            code="CART_CHANGED",
            message="Cart items have changed since preview. Please preview your order again.",
            status_code=409,
        )
    if constraint_fp != conf.constraint_fingerprint:
        raise CommerceError(
            code="CONFIRMATION_INVALIDATED",
            message="Profile or ordering constraints changed since preview. Please preview again.",
            status_code=409,
        )

    if conf.high_value_required:
        if conf.high_value_acknowledged_at is None:
            if high_value_acknowledgment is not None:
                if not conf.high_value_challenge_hash or not hmac.compare_digest(
                    _hash_token(high_value_acknowledgment.strip()),
                    conf.high_value_challenge_hash,
                ):
                    raise CommerceError(
                        code="HIGH_VALUE_CONFIRMATION_INVALID",
                        message="High-value acknowledgment token is invalid.",
                        status_code=422,
                    )
                conf.high_value_acknowledged_at = current_time
            else:
                challenge = secrets.token_urlsafe(32)
                conf.high_value_challenge_hash = _hash_token(challenge)
                db.commit()
                raise CommerceError(
                    code="HIGH_VALUE_CONFIRMATION_REQUIRED",
                    message=(
                        f"Orders above ₹{settings.high_value_order_threshold} require an "
                        "additional explicit acknowledgment before placement."
                    ),
                    status_code=409,
                    details={
                        "high_value_acknowledgment": challenge,
                        "total_amount": total_amount,
                        "threshold": settings.high_value_order_threshold,
                        "expires_at": _utc_now(conf.expires_at).isoformat(),
                    },
                )

    order = Order(
        user_id=user.id,
        restaurant_id=rest.id,
        cart_id=cart.id,
        confirmation_id=conf.id,
        status="PLACED",
        total_amount=total_amount,
        estimated_eta_minutes=eta_minutes,
        eta_is_estimated=eta_is_estimated,
        delivery_address=profile.address,
        delivery_city=profile.city,
        placed_at=current_time,
        updated_at=current_time,
    )
    db.add(order)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise CommerceError(
            code="CONFIRMATION_USED",
            message="Confirmation ID has already been used.",
            status_code=409,
        ) from exc

    for row, dish, subtotal in resolved:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price=dish.price,
                quantity=row.quantity,
                subtotal=subtotal,
            )
        )

    db.execute(
        pg_insert(OrderStatusHistory)
        .values(order_id=order.id, status="PLACED", recorded_at=current_time)
        .on_conflict_do_nothing(index_elements=["order_id", "status"])
    )

    conf.consumed_at = current_time
    cart.status = "converted"

    # Provide a fresh empty active cart for subsequent orders.
    db.add(Cart(user_id=user.id, status="active", version=1, active_extra_allergens=[]))
    db.commit()
    db.refresh(order)
    return _to_order_response(db, order)


def list_orders(
    db: Session,
    user: User,
    *,
    limit: int = 20,
    offset: int = 0,
    now: datetime | None = None,
) -> OrderListResponse:
    """List the authenticated user's orders newest-first after reconciling statuses."""
    total = (
        db.scalar(
            select(func.count()).select_from(Order).where(Order.user_id == user.id)
        )
        or 0
    )
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc(), Order.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    reconciled: list[OrderResponse] = []
    for order in orders:
        updated = reconcile_order_status(db, order, now=now)
        reconciled.append(_to_order_response(db, updated))
    db.commit()

    return OrderListResponse(items=reconciled, total=total, limit=limit, offset=offset)


def get_order_detail(
    db: Session,
    user: User,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> OrderResponse:
    """Return a single user-owned order after reconciling simulator status."""
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user.id)
    )
    if order is None:
        raise CommerceError(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found.",
            status_code=404,
        )
    updated = reconcile_order_status(db, order, now=now)
    db.commit()
    return _to_order_response(db, updated)


def get_latest_order(
    db: Session,
    user: User,
    *,
    now: datetime | None = None,
) -> OrderResponse:
    """Return the authenticated user's most recent order."""
    order = db.scalar(
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc(), Order.id.desc())
        .limit(1)
    )
    if order is None:
        raise CommerceError(
            code="ORDER_NOT_FOUND",
            message="You have no orders yet.",
            status_code=404,
        )
    updated = reconcile_order_status(db, order, now=now)
    db.commit()
    return _to_order_response(db, updated)


def track_order(
    db: Session,
    user: User,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> OrderTrackResponse:
    """Track a user-owned order with simulated status reconciliation."""
    order_resp = get_order_detail(db, user, order_id, now=now)
    return OrderTrackResponse(order=order_resp)


def cancel_order(
    db: Session,
    user: User,
    order_id: uuid.UUID,
    reason: str | None = None,
    *,
    now: datetime | None = None,
) -> CancelOrderResponse:
    """Atomically reconcile simulator status and cancel an eligible user-owned order."""
    current_time = _utc_now(now)
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == user.id)
        .with_for_update()
    )
    if order is None:
        raise CommerceError(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' not found.",
            status_code=404,
        )

    order = reconcile_order_status(db, order, now=current_time)

    if order.status == "CANCELLED":
        db.commit()
        raise CommerceError(
            code="ORDER_ALREADY_CANCELLED",
            message=f"Order '{order_id}' is already cancelled.",
            status_code=409,
        )
    if order.status not in CANCELLABLE_STATUSES:
        db.commit()
        raise CommerceError(
            code="ORDER_NOT_CANCELLABLE",
            message=(
                f"Order '{order_id}' cannot be cancelled in status '{order.status}'."
            ),
            status_code=409,
            details={"current_status": order.status},
        )

    order.status = "CANCELLED"
    order.cancelled_at = current_time
    order.cancellation_reason = reason.strip() if reason else "Cancelled by user"
    order.updated_at = current_time

    db.execute(
        pg_insert(OrderStatusHistory)
        .values(order_id=order.id, status="CANCELLED", recorded_at=current_time)
        .on_conflict_do_nothing(index_elements=["order_id", "status"])
    )
    db.commit()
    db.refresh(order)
    return CancelOrderResponse(order=_to_order_response(db, order), cancelled=True)
