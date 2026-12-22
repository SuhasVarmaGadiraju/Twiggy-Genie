from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import normalize_city
from app.core.exceptions import CommerceError
from app.models import Dish, Restaurant, UserProfile
from app.schemas.catalog import (
    DishResponse,
    MenuResponse,
    RestaurantListResponse,
    RestaurantSummary,
)
from app.services.availability import is_restaurant_available
from app.services.eta import calculate_delivery_eta
from app.services.guardrails import (
    is_dish_allergen_safe,
    is_dish_diet_compatible,
    resolve_effective_allergens,
    resolve_effective_diet,
)


@dataclass
class RestaurantSearchFilters:
    query: str | None = None
    cuisine: str | None = None
    city: str | None = None
    min_rating: float | None = None
    max_price: int | None = None
    max_eta: int | None = None
    diet: str | None = None
    jain_only: bool = False
    spice_level: int | None = None
    max_spice_level: int | None = None
    open_only: bool = True
    extra_allergens: list[str] | None = None
    limit: int = 20
    offset: int = 0


@dataclass
class MenuSearchFilters:
    query: str | None = None
    diet: str | None = None
    jain_only: bool = False
    spice_level: int | None = None
    max_spice_level: int | None = None
    max_price: int | None = None
    min_rating: float | None = None
    max_eta: int | None = None
    extra_allergens: list[str] | None = None
    limit: int = 50
    offset: int = 0


def _to_dish_response(
    dish: Dish,
    restaurant: Restaurant,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> DishResponse:
    eta = calculate_delivery_eta(
        prep_minutes=dish.prep_minutes,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_lat,
        user_lng=user_lng,
    )
    return DishResponse(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=dish.allergens,
        spice_level=dish.spice_level,
        prep_minutes=dish.prep_minutes,
        estimated_eta_minutes=eta.eta_minutes,
        eta_is_estimated=eta.is_estimated,
        rating=dish.rating,
    )


def _filter_eligible_dishes(
    dishes: list[Dish],
    restaurant: Restaurant,
    *,
    effective_diet: str,
    effective_allergens: list[str],
    query: str | None = None,
    jain_only: bool = False,
    spice_level: int | None = None,
    max_spice_level: int | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None,
) -> list[DishResponse]:
    q_clean = query.strip().lower() if query else None
    matched: list[DishResponse] = []

    for dish in dishes:
        if not is_dish_diet_compatible(dish, effective_diet):
            continue
        allergen_ok, _, _ = is_dish_allergen_safe(dish, effective_allergens)
        if not allergen_ok:
            continue
        if jain_only and not dish.jain_friendly:
            continue
        if q_clean and q_clean not in dish.name.lower():
            continue
        if spice_level is not None and dish.spice_level != spice_level:
            continue
        if max_spice_level is not None and dish.spice_level > max_spice_level:
            continue
        if max_price is not None and dish.price > max_price:
            continue
        if min_rating is not None and dish.rating < min_rating:
            continue

        dish_resp = _to_dish_response(dish, restaurant)
        if max_eta is not None and dish_resp.estimated_eta_minutes > max_eta:
            continue
        matched.append(dish_resp)

    matched.sort(key=lambda d: (-d.rating, d.price, d.id))
    return matched


def list_restaurants(
    db: Session,
    profile: UserProfile,
    filters: RestaurantSearchFilters,
) -> RestaurantListResponse:
    """Search eligible restaurants in the user's city (or requested city) with safety guardrails."""
    try:
        target_city = normalize_city(filters.city) if filters.city else profile.city
    except ValueError as exc:
        raise CommerceError(
            code="INVALID_CITY",
            message=str(exc),
            status_code=422,
        ) from exc

    try:
        effective_diet = resolve_effective_diet(profile.diet, filters.diet)
    except ValueError as exc:
        raise CommerceError(
            code="INVALID_DIET",
            message=str(exc),
            status_code=422,
        ) from exc

    if filters.jain_only:
        effective_diet = resolve_effective_diet(effective_diet, "jain")

    effective_allergens = resolve_effective_allergens(
        profile.allergens, filters.extra_allergens
    )

    stmt = select(Restaurant).where(Restaurant.city == target_city)
    if filters.open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if filters.cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{filters.cuisine.strip()}%"))
    if filters.query:
        stmt = stmt.where(Restaurant.name.ilike(f"%{filters.query.strip()}%"))
    if filters.min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= filters.min_rating)

    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())
    restaurants = db.scalars(stmt).all()

    if not restaurants:
        return RestaurantListResponse(
            items=[],
            total=0,
            limit=filters.limit,
            offset=filters.offset,
            city=target_city,
            applied_diet=effective_diet,
            applied_allergens=effective_allergens,
        )

    rest_ids = [r.id for r in restaurants]
    all_dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id.in_(rest_ids))
    ).all()
    dishes_by_rest: dict[str, list[Dish]] = {}
    for d in all_dishes:
        dishes_by_rest.setdefault(d.restaurant_id, []).append(d)

    eligible_summaries: list[RestaurantSummary] = []
    for rest in restaurants:
        if filters.open_only and not is_restaurant_available(rest):
            continue
        rest_dishes = dishes_by_rest.get(rest.id, [])
        matching = _filter_eligible_dishes(
            rest_dishes,
            rest,
            effective_diet=effective_diet,
            effective_allergens=effective_allergens,
            jain_only=filters.jain_only,
            spice_level=filters.spice_level,
            max_spice_level=filters.max_spice_level,
            max_price=filters.max_price,
            max_eta=filters.max_eta,
        )
        if not matching:
            continue

        min_eta = min(d.estimated_eta_minutes for d in matching)
        eligible_summaries.append(
            RestaurantSummary(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                lat=rest.lat,
                lng=rest.lng,
                rating=rest.rating,
                open_hours=rest.open_hours,
                is_open=rest.is_open,
                price_band=rest.price_band,
                estimated_eta_minutes=min_eta,
                eta_is_estimated=matching[0].eta_is_estimated,
                matching_dish_count=len(matching),
                matching_dishes=matching[:5],
            )
        )

    total = len(eligible_summaries)
    paged = eligible_summaries[filters.offset : filters.offset + filters.limit]
    return RestaurantListResponse(
        items=paged,
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        city=target_city,
        applied_diet=effective_diet,
        applied_allergens=effective_allergens,
    )


def get_restaurant_detail(
    db: Session,
    restaurant_id: str,
    profile: UserProfile,
) -> RestaurantSummary:
    """Fetch a single restaurant's structured metadata (without untrusted description)."""
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise CommerceError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' not found.",
            status_code=404,
            details={"restaurant_id": restaurant_id},
        )
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id)).all()
    matching = _filter_eligible_dishes(
        dishes,
        rest,
        effective_diet=profile.diet,
        effective_allergens=resolve_effective_allergens(profile.allergens),
    )
    min_eta = min((d.estimated_eta_minutes for d in matching), default=None)
    return RestaurantSummary(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        estimated_eta_minutes=min_eta,
        eta_is_estimated=True,
        matching_dish_count=len(matching),
        matching_dishes=matching[:5],
    )


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    profile: UserProfile,
    filters: MenuSearchFilters,
) -> MenuResponse:
    """Fetch a restaurant's menu filtered by profile safety guardrails and query params."""
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise CommerceError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{restaurant_id}' not found.",
            status_code=404,
            details={"restaurant_id": restaurant_id},
        )

    try:
        effective_diet = resolve_effective_diet(profile.diet, filters.diet)
    except ValueError as exc:
        raise CommerceError(code="INVALID_DIET", message=str(exc), status_code=422) from exc

    if filters.jain_only:
        effective_diet = resolve_effective_diet(effective_diet, "jain")

    effective_allergens = resolve_effective_allergens(
        profile.allergens, filters.extra_allergens
    )

    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id)).all()
    matching = _filter_eligible_dishes(
        dishes,
        rest,
        effective_diet=effective_diet,
        effective_allergens=effective_allergens,
        query=filters.query,
        jain_only=filters.jain_only,
        spice_level=filters.spice_level,
        max_spice_level=filters.max_spice_level,
        max_price=filters.max_price,
        min_rating=filters.min_rating,
        max_eta=filters.max_eta,
    )

    total = len(matching)
    paged = matching[filters.offset : filters.offset + filters.limit]
    min_eta = min((d.estimated_eta_minutes for d in matching), default=None)

    summary = RestaurantSummary(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        estimated_eta_minutes=min_eta,
        eta_is_estimated=True,
        matching_dish_count=total,
        matching_dishes=[],
    )

    return MenuResponse(
        restaurant=summary,
        items=paged,
        total=total,
        limit=filters.limit,
        offset=filters.offset,
        applied_diet=effective_diet,
        applied_allergens=effective_allergens,
    )


def get_dish_detail(
    db: Session,
    dish_id: str,
) -> DishResponse:
    """Fetch a single dish by canonical ID (D0001-D3000)."""
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CommerceError(
            code="DISH_NOT_FOUND",
            message=f"Dish '{dish_id}' not found.",
            status_code=404,
            details={"dish_id": dish_id},
        )
    rest = db.get(Restaurant, dish.restaurant_id)
    if rest is None:
        raise CommerceError(
            code="RESTAURANT_NOT_FOUND",
            message=f"Restaurant '{dish.restaurant_id}' not found.",
            status_code=404,
        )
    return _to_dish_response(dish, rest)
