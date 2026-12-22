from pydantic import BaseModel


class DishResponse(BaseModel):
    """Structured dish representation using verified dataset fields + computed ETA."""

    id: str
    restaurant_id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str] | None
    spice_level: int
    prep_minutes: int
    estimated_eta_minutes: int
    eta_is_estimated: bool
    rating: float


class RestaurantSummary(BaseModel):
    """Structured restaurant representation excluding untrusted description text."""

    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    estimated_eta_minutes: int | None = None
    eta_is_estimated: bool = True
    matching_dish_count: int = 0
    matching_dishes: list[DishResponse] = []


class RestaurantListResponse(BaseModel):
    items: list[RestaurantSummary]
    total: int
    limit: int
    offset: int
    city: str
    applied_diet: str
    applied_allergens: list[str]


class MenuResponse(BaseModel):
    restaurant: RestaurantSummary
    items: list[DishResponse]
    total: int
    limit: int
    offset: int
    applied_diet: str
    applied_allergens: list[str]
