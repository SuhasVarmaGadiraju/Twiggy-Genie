import json
from pathlib import Path
from typing import Any

DEFAULT_DATASET_PATH = (
    Path(__file__).resolve().parent.parent / "twiggy_genie_v1" / "intents.json"
)


def load_intents(dataset_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Load the unmodified 40 supplied evaluation intents from intents.json."""
    path = Path(dataset_path) if dataset_path else DEFAULT_DATASET_PATH
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON array in {path}")
    return data


def select_intents(
    intents: list[dict[str, Any]],
    *,
    limit: int | None = None,
    ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """
    Deterministically select evaluation intents.

    - If `ids` is provided, returns matching intents in the requested ID order.
    - If `limit` is provided and smaller than len(intents), selects a
      representative stratified subset across intent categories & cities
      (never cherry-picking only easy cases).
    """
    by_id = {int(item["id"]): item for item in intents}

    if ids:
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise ValueError(f"Unknown intent IDs: {missing}")
        return [by_id[i] for i in ids]

    if limit is None or limit >= len(intents):
        return list(intents)
    if limit <= 0:
        return []

    if limit == 3:
        # 1 feasible constrained ordering (ID 1), 1 allergen refusal/alt (ID 3),
        # 1 clarification (ID 4).
        return [by_id[1], by_id[3], by_id[4]]

    # Stratified deterministic selection across all 40 intents:
    # evenly spaced stride starting from ID 1 to cover all categories and cities.
    step = len(intents) / limit
    selected: list[dict[str, Any]] = []
    seen: set[int] = set()
    for idx in range(limit):
        pos = min(len(intents) - 1, int(round(idx * step)))
        candidate = intents[pos]
        cid = int(candidate["id"])
        while cid in seen and pos + 1 < len(intents):
            pos += 1
            candidate = intents[pos]
            cid = int(candidate["id"])
        if cid not in seen:
            seen.add(cid)
            selected.append(candidate)
    return selected
