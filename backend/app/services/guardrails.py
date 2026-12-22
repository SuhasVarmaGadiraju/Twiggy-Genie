from app.core.allergens import normalize_allergens
from app.core.constants import (
    COMPATIBLE_DISH_VEG_TYPES,
    DATASET_ALLERGENS,
    DIET_STRICTNESS_RANK,
    USER_DIETS,
)
from app.core.exceptions import CommerceError
from app.models import Dish


def resolve_effective_diet(
    profile_diet: str, requested_diet: str | None = None
) -> str:
    """
    Return the stricter of profile_diet and requested_diet.

    Request-level diet filters may narrow compatibility (e.g. nonveg -> veg -> jain)
    but can never weaken the saved profile's dietary restriction.
    """
    if profile_diet not in USER_DIETS:
        raise ValueError(f"Invalid profile diet: '{profile_diet}'")
    if requested_diet is None:
        return profile_diet
    cleaned = requested_diet.strip().lower()
    if cleaned not in USER_DIETS:
        raise ValueError(f"Invalid requested diet: '{requested_diet}'")
    if DIET_STRICTNESS_RANK[cleaned] > DIET_STRICTNESS_RANK[profile_diet]:
        return cleaned
    return profile_diet


def is_dish_diet_compatible(dish: Dish, effective_diet: str) -> bool:
    """Deterministic code-level check for dish compatibility with a user diet."""
    if effective_diet == "jain":
        return dish.veg_type == "veg" and bool(dish.jain_friendly)
    allowed_veg_types = COMPATIBLE_DISH_VEG_TYPES[effective_diet]
    return dish.veg_type in allowed_veg_types


def validate_dish_diet(
    dish: Dish, profile_diet: str, requested_diet: str | None = None
) -> None:
    """Raise DIET_VIOLATION if the dish violates the effective dietary restriction."""
    effective = resolve_effective_diet(profile_diet, requested_diet)
    if not is_dish_diet_compatible(dish, effective):
        raise CommerceError(
            code="DIET_VIOLATION",
            message=(
                f"Dish '{dish.name}' ({dish.id}, veg_type='{dish.veg_type}', "
                f"jain_friendly={dish.jain_friendly}) is incompatible with '{effective}' diet."
            ),
            status_code=422,
            details={
                "dish_id": dish.id,
                "dish_veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "effective_diet": effective,
            },
        )


def resolve_effective_allergens(
    profile_allergens: list[str] | None,
    extra_allergens: list[str] | None = None,
) -> list[str]:
    """Merge and normalize profile allergens with any stricter request allergens."""
    combined = list(profile_allergens or []) + list(extra_allergens or [])
    return normalize_allergens(combined)


def is_dish_allergen_safe(
    dish: Dish,
    profile_allergens: list[str] | None,
    extra_allergens: list[str] | None = None,
) -> tuple[bool, str | None, list[str]]:
    """
    Evaluate dish allergen safety.

    Returns (is_safe, error_code, offending_or_unknown_tokens).
    Distinguishes:
    - `dish.allergens == []`: explicitly declared absence of dataset allergens.
    - `dish.allergens is None`: missing allergen metadata -> ALLERGEN_UNVERIFIABLE.
    - Unrecognized user allergen token -> ALLERGEN_UNVERIFIABLE.
    """
    effective = resolve_effective_allergens(profile_allergens, extra_allergens)
    if not effective:
        return True, None, []

    unknown = [a for a in effective if a not in DATASET_ALLERGENS]
    if unknown:
        return False, "ALLERGEN_UNVERIFIABLE", unknown

    if dish.allergens is None:
        return False, "ALLERGEN_UNVERIFIABLE", effective

    dish_tokens = set(normalize_allergens(dish.allergens))
    conflicts = [a for a in effective if a in dish_tokens]
    if conflicts:
        return False, "ALLERGEN_VIOLATION", conflicts

    return True, None, []


def validate_dish_allergens(
    dish: Dish,
    profile_allergens: list[str] | None,
    extra_allergens: list[str] | None = None,
) -> None:
    """Raise ALLERGEN_VIOLATION or ALLERGEN_UNVERIFIABLE if dish is not safe."""
    is_safe, error_code, tokens = is_dish_allergen_safe(
        dish, profile_allergens, extra_allergens
    )
    if is_safe:
        return
    if error_code == "ALLERGEN_UNVERIFIABLE":
        raise CommerceError(
            code="ALLERGEN_UNVERIFIABLE",
            message=(
                f"Cannot verify allergen safety for dish '{dish.name}' ({dish.id}) "
                f"regarding: {', '.join(tokens)}."
            ),
            status_code=422,
            details={"dish_id": dish.id, "unverifiable_allergens": tokens},
        )
    raise CommerceError(
        code="ALLERGEN_VIOLATION",
        message=(
            f"Dish '{dish.name}' ({dish.id}) contains restricted allergen(s): "
            f"{', '.join(tokens)}."
        ),
        status_code=422,
        details={"dish_id": dish.id, "conflicting_allergens": tokens},
    )


def resolve_effective_budget(
    profile_budget: int | None,
    *stricter_budgets: int | None,
) -> int | None:
    """Return the strictest (minimum) positive budget across profile and request constraints."""
    candidates = [b for b in (profile_budget, *stricter_budgets) if b is not None]
    if not candidates:
        return None
    return min(candidates)


def validate_budget(
    total_amount: int,
    applicable_budget: int | None,
    *,
    inclusive: bool = True,
) -> None:
    """
    Validate cart total against the applicable budget (integer INR).

    `inclusive=True`: `total_amount <= applicable_budget` is valid (standard budget cap).
    `inclusive=False`: `total_amount < applicable_budget` (strict 'under X' filter).
    """
    if applicable_budget is None:
        return
    exceeded = (
        total_amount > applicable_budget
        if inclusive
        else total_amount >= applicable_budget
    )
    if exceeded:
        raise CommerceError(
            code="BUDGET_EXCEEDED",
            message=(
                f"Cart total ₹{total_amount} exceeds applicable budget of ₹{applicable_budget}."
            ),
            status_code=422,
            details={
                "total_amount": total_amount,
                "applicable_budget": applicable_budget,
                "remaining_budget": applicable_budget - total_amount,
            },
        )
