SUPPORTED_CITIES: tuple[str, ...] = (
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Pune",
    "Chennai",
)

_CITY_LOOKUP: dict[str, str] = {city.lower(): city for city in SUPPORTED_CITIES}

USER_DIETS: tuple[str, ...] = ("veg", "nonveg", "jain", "eggetarian")

DATASET_ALLERGENS: frozenset[str] = frozenset(
    {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}
)

# Strictness rank (higher = more restrictive) for request-level narrowing.
DIET_STRICTNESS_RANK: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}

# Explicit mapping from user profile diet to compatible dish veg_type values.
COMPATIBLE_DISH_VEG_TYPES: dict[str, tuple[str, ...]] = {
    "veg": ("veg",),
    "jain": ("veg",),
    "eggetarian": ("veg", "egg"),
    "nonveg": ("veg", "egg", "nonveg"),
}


def normalize_city(value: str) -> str:
    """Validate and canonicalize a city name against the 6 dataset cities."""
    cleaned = value.strip().lower()
    if cleaned not in _CITY_LOOKUP:
        raise ValueError(
            f"Unsupported city '{value}'. Must be one of: {', '.join(SUPPORTED_CITIES)}."
        )
    return _CITY_LOOKUP[cleaned]
