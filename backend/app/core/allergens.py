ALLERGEN_ALIASES: dict[str, str] = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nuts": "tree_nut",
    "eggs": "egg",
    "milk": "dairy",
    "lactose": "dairy",
    "wheat": "gluten",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "shellfishes": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
}


def normalize_allergen(value: str) -> str:
    """Normalize a single allergen token to its canonical dataset name."""
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return ALLERGEN_ALIASES.get(cleaned, cleaned)


def normalize_allergens(values: list[str] | None) -> list[str]:
    """Normalize and deduplicate a list of allergen strings, preserving order."""
    if not values:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        token = normalize_allergen(item)
        if token and token not in seen:
            seen.add(token)
            result.append(token)
    return result
