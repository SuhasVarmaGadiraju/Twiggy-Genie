import re
from typing import Any

from app.core.allergens import normalize_allergens
from app.core.constants import normalize_city
from app.models import UserProfile

DIET_STRICTNESS = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}

_UNDER_BUDGET_RE = re.compile(
    r"(?:under|below|less than|within|max(?:imum)?(?:\s+budget)?|<=?)\s*(?:₹|rs\.?|inr)?\s*(\d{2,5})",
    re.IGNORECASE,
)
_ETA_RE = re.compile(
    r"(?:within|under|in|less than|<=?)\s*(\d{1,3})\s*(?:min(?:ute)?s?|mins?)",
    re.IGNORECASE,
)


def extract_constraints_from_text(
    text: str,
    existing_constraints: dict[str, Any] | None,
    profile: UserProfile,
) -> dict[str, Any]:
    """
    Extract temporary request constraints from natural language.

    Only narrows/strengthens saved profile restrictions; never weakens them.
    """
    merged = dict(existing_constraints or {})
    lower = text.lower()

    # Budget extraction (integer INR)
    budget_match = _UNDER_BUDGET_RE.search(text)
    if budget_match:
        parsed_budget = int(budget_match.group(1))
        if parsed_budget > 0:
            if profile.budget is not None:
                merged["max_budget"] = min(parsed_budget, profile.budget)
            else:
                merged["max_budget"] = parsed_budget

    # ETA extraction (minutes)
    eta_match = _ETA_RE.search(text)
    if eta_match:
        parsed_eta = int(eta_match.group(1))
        if 1 <= parsed_eta <= 180:
            merged["max_eta"] = parsed_eta

    # Temporary allergen exclusions ("no peanuts", "without dairy", etc.)
    extra_allergens = list(merged.get("extra_allergens") or [])
    allergen_phrases = {
        "peanut": ["no peanut", "no peanuts", "without peanut", "without peanuts", "peanut-free", "peanut allergy"],
        "dairy": ["no dairy", "without dairy", "dairy-free", "lactose"],
        "gluten": ["no gluten", "without gluten", "gluten-free"],
        "soy": ["no soy", "without soy", "soy-free"],
        "tree_nut": ["no tree nut", "no tree nuts", "without nuts", "nut-free"],
        "egg": ["no egg", "no eggs", "without egg", "without eggs", "egg-free"],
        "shellfish": ["no shellfish", "without shellfish", "shellfish-free"],
    }
    for canonical, phrases in allergen_phrases.items():
        if any(p in lower for p in phrases):
            extra_allergens.append(canonical)
    if extra_allergens:
        merged["extra_allergens"] = normalize_allergens(extra_allergens)

    # Dietary narrowing only (jain > veg > eggetarian > nonveg)
    requested_diet: str | None = None
    if "jain" in lower:
        requested_diet = "jain"
        merged["jain_only"] = True
    elif "vegetarian" in lower or re.search(r"\bveg\b", lower):
        requested_diet = "veg"
    elif "eggetarian" in lower:
        requested_diet = "eggetarian"

    if requested_diet:
        if DIET_STRICTNESS[requested_diet] >= DIET_STRICTNESS.get(profile.diet, 0):
            merged["diet"] = requested_diet

    # Spice preferences
    if "less spicy" in lower or "mild" in lower or "not spicy" in lower:
        merged["max_spice_level"] = 1
        merged.pop("spice_level", None)
    elif "spicy" in lower:
        merged.setdefault("min_spice_hint", True)

    # City override if explicitly mentioned
    for city_name in ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"):
        if city_name.lower() in lower:
            merged["city"] = normalize_city(city_name)
            break

    return merged


def sanitize_tool_output_for_llm(
    tool_name: str, structured_content: dict[str, Any]
) -> dict[str, Any]:
    """
    Strip sensitive confirmation tokens and untrusted descriptions before
    sending tool results into LLM context.
    """
    sanitized = dict(structured_content)
    if tool_name == "preview_order" and "confirmation_id" in sanitized:
        sanitized["confirmation_id"] = "[BACKEND_MANAGED_CONFIRMATION]"
    if (
        "error" in sanitized
        and isinstance(sanitized["error"], dict)
        and isinstance(sanitized["error"].get("details"), dict)
    ):
        details = dict(sanitized["error"]["details"])
        if "high_value_acknowledgment" in details:
            details["high_value_acknowledgment"] = "[BACKEND_MANAGED_HIGH_VALUE_CHALLENGE]"
        sanitized["error"] = {**sanitized["error"], "details": details}
    return sanitized
