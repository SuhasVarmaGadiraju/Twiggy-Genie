from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.db.session import get_db
from app.models import UserProfile
from app.schemas.catalog import (
    DishResponse,
    MenuResponse,
    RestaurantListResponse,
    RestaurantSummary,
)
from app.services import catalog as catalog_service

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/restaurants", response_model=RestaurantListResponse)
def search_restaurants(
    q: str | None = Query(default=None, description="Restaurant name search query"),
    cuisine: str | None = Query(default=None, description="Cuisine filter"),
    city: str | None = Query(default=None, description="Override search city"),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_price: int | None = Query(default=None, gt=0),
    max_eta: int | None = Query(default=None, gt=0),
    diet: str | None = Query(default=None, description="Stricter dietary filter"),
    jain_only: bool = Query(default=False),
    spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    open_only: bool = Query(default=True),
    extra_allergens: list[str] | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> RestaurantListResponse:
    """Discover eligible restaurants matching the user's profile and filters."""
    filters = catalog_service.RestaurantSearchFilters(
        query=q,
        cuisine=cuisine,
        city=city,
        min_rating=min_rating,
        max_price=max_price,
        max_eta=max_eta,
        diet=diet,
        jain_only=jain_only,
        spice_level=spice_level,
        max_spice_level=max_spice_level,
        open_only=open_only,
        extra_allergens=extra_allergens,
        limit=limit,
        offset=offset,
    )
    return catalog_service.list_restaurants(db, profile, filters)


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantSummary)
def get_restaurant(
    restaurant_id: str,
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> RestaurantSummary:
    """Retrieve structured restaurant metadata by canonical ID."""
    return catalog_service.get_restaurant_detail(db, restaurant_id, profile)


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
def get_menu(
    restaurant_id: str,
    q: str | None = Query(default=None, description="Dish name search query"),
    diet: str | None = Query(default=None, description="Stricter dietary filter"),
    jain_only: bool = Query(default=False),
    spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_price: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    extra_allergens: list[str] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> MenuResponse:
    """Retrieve eligible dishes for a restaurant respecting profile safety guardrails."""
    filters = catalog_service.MenuSearchFilters(
        query=q,
        diet=diet,
        jain_only=jain_only,
        spice_level=spice_level,
        max_spice_level=max_spice_level,
        max_price=max_price,
        min_rating=min_rating,
        max_eta=max_eta,
        extra_allergens=extra_allergens,
        limit=limit,
        offset=offset,
    )
    return catalog_service.get_restaurant_menu(db, restaurant_id, profile, filters)


@router.get("/dishes/{dish_id}", response_model=DishResponse)
def get_dish(
    dish_id: str,
    _profile: UserProfile = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> DishResponse:
    """Retrieve a single dish by canonical ID (D0001-D3000)."""
    return catalog_service.get_dish_detail(db, dish_id)
