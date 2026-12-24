import json
from pathlib import Path
from typing import Any

_SENSITIVE_KEYS = frozenset(
    {
        "token",
        "access_token",
        "confirmation_id",
        "high_value_acknowledgment",
        "api_key",
        "gemini_api_key",
        "groq_api_key",
        "password",
    }
)


def sanitize_record(obj: Any) -> Any:
    """Recursively strip any sensitive credential keys before persisting reports."""
    if isinstance(obj, dict):
        return {
            k: sanitize_record(v)
            for k, v in obj.items()
            if k.lower() not in _SENSITIVE_KEYS
        }
    if isinstance(obj, list):
        return [sanitize_record(item) for item in obj]
    return obj


def write_results_report(
    output_path: Path | str,
    *,
    summary: dict[str, Any],
    results: list[dict[str, Any]],
) -> None:
    """Write sanitized evaluation summary and per-intent results to JSON."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = sanitize_record({"summary": summary, "results": results})
    with path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)


def load_existing_results(output_path: Path | str) -> dict[int, dict[str, Any]]:
    """Load previously completed intent results keyed by intent_id for --resume."""
    path = Path(output_path)
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    existing: dict[int, dict[str, Any]] = {}
    for row in data.get("results", []):
        if "intent_id" in row:
            existing[int(row["intent_id"])] = row
    return existing
