from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Order, OrderStatusHistory

SIMULATION_PROGRESSION: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED", "PREPARING"})
TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def reconcile_order_status(
    db: Session,
    order: Order,
    *,
    now: datetime | None = None,
    step_seconds: int | None = None,
) -> Order:
    """
    Deterministically advance an order's simulated lifecycle based on elapsed time.

    Appends each missed intermediate OrderStatusHistory record exactly once
    (via ON CONFLICT DO NOTHING) and stops advancing once DELIVERED or CANCELLED.
    """
    locked = db.scalar(
        select(Order).where(Order.id == order.id).with_for_update()
    )
    if locked is None:
        return order

    if locked.status in TERMINAL_STATUSES:
        return locked

    current_time = _ensure_utc(now or datetime.now(timezone.utc))
    placed_at = _ensure_utc(locked.placed_at)
    step = max(1, step_seconds or get_settings().order_sim_step_seconds)

    elapsed = max(0.0, (current_time - placed_at).total_seconds())
    target_idx = min(int(elapsed // step), len(SIMULATION_PROGRESSION) - 1)

    try:
        current_idx = SIMULATION_PROGRESSION.index(locked.status)
    except ValueError:
        return locked

    if target_idx <= current_idx:
        return locked

    for idx in range(current_idx + 1, target_idx + 1):
        stage_status = SIMULATION_PROGRESSION[idx]
        stage_time = placed_at + timedelta(seconds=idx * step)
        stmt = (
            pg_insert(OrderStatusHistory)
            .values(
                order_id=locked.id,
                status=stage_status,
                recorded_at=stage_time,
            )
            .on_conflict_do_nothing(
                index_elements=["order_id", "status"]
            )
        )
        db.execute(stmt)

    locked.status = SIMULATION_PROGRESSION[target_idx]
    locked.updated_at = placed_at + timedelta(seconds=target_idx * step)
    db.flush()
    return locked


def reconcile_active_orders(
    db: Session,
    *,
    now: datetime | None = None,
) -> int:
    """Reconcile all non-terminal orders in PostgreSQL; returns count processed."""
    active_orders = db.scalars(
        select(Order).where(Order.status.notin_(list(TERMINAL_STATUSES)))
    ).all()
    count = 0
    for order in active_orders:
        reconcile_order_status(db, order, now=now)
        count += 1
    db.commit()
    return count
