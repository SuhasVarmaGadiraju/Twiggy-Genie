from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.core.exceptions import CommerceError
from app.models import Restaurant

IST_ZONE = ZoneInfo("Asia/Kolkata")


def parse_open_hours(open_hours: str) -> tuple[time, time]:
    """Parse 'HH:MM-HH:MM' into (open_time, close_time)."""
    parts = open_hours.strip().split("-")
    if len(parts) != 2:
        raise ValueError(f"Invalid open_hours format: '{open_hours}'")
    open_str, close_str = parts[0].strip(), parts[1].strip()
    open_h, open_m = (int(x) for x in open_str.split(":"))
    close_h, close_m = (int(x) for x in close_str.split(":"))
    return time(open_h, open_m), time(close_h, close_m)


def is_within_open_hours(open_hours: str, at_time: time | None = None) -> bool:
    """Check whether at_time (default current Asia/Kolkata time) is within open_hours."""
    open_t, close_t = parse_open_hours(open_hours)
    current = at_time or datetime.now(IST_ZONE).time()
    if open_t == close_t:
        return True
    if open_t < close_t:
        return open_t <= current < close_t
    # Overnight schedule (e.g. 18:00-02:00)
    return current >= open_t or current < close_t


def is_restaurant_available(
    restaurant: Restaurant,
    *,
    check_schedule: bool = False,
    at_time: time | None = None,
) -> bool:
    """
    Determine whether a restaurant can accept orders.

    Policy: `restaurant.is_open` is the authoritative seeded availability flag for
    deterministic evaluations. Schedule checking via `open_hours` in Asia/Kolkata is
    available when `check_schedule=True` with an explicit or current time.
    """
    if not restaurant.is_open:
        return False
    if check_schedule:
        return is_within_open_hours(restaurant.open_hours, at_time=at_time)
    return True


def require_restaurant_open(restaurant: Restaurant) -> None:
    """Raise RESTAURANT_CLOSED if the restaurant is flagged as closed."""
    if not is_restaurant_available(restaurant):
        raise CommerceError(
            code="RESTAURANT_CLOSED",
            message=f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed.",
            status_code=409,
            details={"restaurant_id": restaurant.id, "is_open": restaurant.is_open},
        )
