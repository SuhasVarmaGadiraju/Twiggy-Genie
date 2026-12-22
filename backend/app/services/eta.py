import math
from dataclasses import dataclass

from app.core.config import get_settings

EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True)
class ETAResult:
    """Structured delivery ETA calculation result."""

    eta_minutes: int
    prep_minutes: int
    travel_minutes: int
    distance_km: float
    is_estimated: bool


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 coordinates."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def calculate_travel_minutes(
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> tuple[int, float, bool]:
    """Compute travel time in minutes, distance in km, and whether fallback was used."""
    settings = get_settings()
    speed_kmph = max(settings.eta_speed_kmph, 1.0)

    if user_lat is not None and user_lng is not None:
        distance_km = round(
            haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng), 2
        )
        is_estimated = False
    else:
        # Deterministic city-level fallback when exact user coordinates are unavailable.
        distance_km = settings.eta_fallback_distance_km
        is_estimated = True

    travel_minutes = max(0, round((distance_km / speed_kmph) * 60.0))
    return travel_minutes, distance_km, is_estimated


def calculate_delivery_eta(
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> ETAResult:
    """Calculate Delivery ETA = prep_minutes + distance-based travel time."""
    safe_prep = max(0, prep_minutes)
    travel_minutes, distance_km, is_estimated = calculate_travel_minutes(
        restaurant_lat=restaurant_lat,
        restaurant_lng=restaurant_lng,
        user_lat=user_lat,
        user_lng=user_lng,
    )
    return ETAResult(
        eta_minutes=max(0, safe_prep + travel_minutes),
        prep_minutes=safe_prep,
        travel_minutes=travel_minutes,
        distance_km=distance_km,
        is_estimated=is_estimated,
    )


def calculate_cart_eta(
    prep_minutes_list: list[int],
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> ETAResult:
    """Calculate cart ETA using max item prep_minutes (parallel kitchen prep) + travel."""
    max_prep = max(prep_minutes_list, default=0)
    return calculate_delivery_eta(
        prep_minutes=max_prep,
        restaurant_lat=restaurant_lat,
        restaurant_lng=restaurant_lng,
        user_lat=user_lat,
        user_lng=user_lng,
    )
