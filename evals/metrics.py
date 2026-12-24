import math
import statistics
from typing import Any

# Official Google AI Developer Platform list pricing for Gemini Flash-Lite
# (https://ai.google.dev/pricing): $0.30 / 1M input tokens, $2.50 / 1M output tokens.
GEMINI_FLASH_LITE_INPUT_PER_M = 0.30
GEMINI_FLASH_LITE_OUTPUT_PER_M = 2.50


def estimate_list_cost_usd(
    input_tokens: int | None,
    output_tokens: int | None,
) -> float | None:
    """
    Estimate paid-tier list-price cost in USD from actual token counts.
    Returns None if token counts are unavailable.
    """
    if input_tokens is None and output_tokens is None:
        return None
    in_cost = ((input_tokens or 0) / 1_000_000) * GEMINI_FLASH_LITE_INPUT_PER_M
    out_cost = ((output_tokens or 0) / 1_000_000) * GEMINI_FLASH_LITE_OUTPUT_PER_M
    return round(in_cost + out_cost, 6)


def compute_p95(values: list[int | float]) -> float:
    """Compute the 95th percentile using nearest-rank interpolation."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return float(ordered[idx])


def compute_aggregate_metrics(
    results: list[dict[str, Any]],
    *,
    total_supplied: int,
    total_duration_seconds: float,
    provider: str,
    model: str,
) -> dict[str, Any]:
    """Aggregate benchmark metrics with explicit denominators and zero fabrication."""
    selected = len(results)
    passed = sum(1 for r in results if r.get("status") == "PASS")
    failed = sum(1 for r in results if r.get("status") == "FAIL")
    infra_errors = sum(1 for r in results if r.get("status") == "INFRASTRUCTURE_ERROR")
    not_run = sum(1 for r in results if r.get("status") == "NOT_RUN")
    completed = passed + failed
    attempted = completed + infra_errors

    success_rate = round((passed / completed) * 100, 2) if completed > 0 else 0.0

    completed_rows = [r for r in results if r.get("status") in {"PASS", "FAIL"}]
    tool_calls = [int(r.get("total_tool_calls") or 0) for r in completed_rows]
    llm_reqs = [int(r.get("llm_requests") or 0) for r in completed_rows]
    latencies = [int(r.get("latency_ms") or 0) for r in completed_rows]

    in_tokens_list = [
        r["input_tokens"] for r in completed_rows if r.get("input_tokens") is not None
    ]
    out_tokens_list = [
        r["output_tokens"] for r in completed_rows if r.get("output_tokens") is not None
    ]

    total_in = sum(in_tokens_list) if in_tokens_list else None
    total_out = sum(out_tokens_list) if out_tokens_list else None

    return {
        "provider": provider,
        "model": model,
        "total_supplied_intents": total_supplied,
        "selected_intents": selected,
        "attempted_intents": attempted,
        "completed_intents": completed,
        "successful_tasks": passed,
        "failed_tasks": failed,
        "infrastructure_errors": infra_errors,
        "unexecuted_intents": not_run,
        "task_success_rate_pct": success_rate,
        "success_rate_denominator": "completed_intents (PASS + FAIL)",
        "constraint_violations": sum(
            int(r.get("constraint_violations") or 0) for r in completed_rows
        ),
        "prevented_unsafe_actions": sum(
            int(r.get("prevented_unsafe_actions") or 0) for r in completed_rows
        ),
        "avg_mcp_tool_calls": (
            round(statistics.mean(tool_calls), 2) if tool_calls else 0.0
        ),
        "avg_llm_requests": (
            round(statistics.mean(llm_reqs), 2) if llm_reqs else 0.0
        ),
        "avg_latency_ms": (
            round(statistics.mean(latencies), 1) if latencies else 0.0
        ),
        "median_latency_ms": (
            round(statistics.median(latencies), 1) if latencies else 0.0
        ),
        "p95_latency_ms": round(compute_p95(latencies), 1) if latencies else 0.0,
        "total_execution_time_seconds": round(total_duration_seconds, 2),
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "estimated_list_price_cost_usd": estimate_list_cost_usd(total_in, total_out),
        "actual_billed_cost_usd": 0.0,
        "pricing_note": (
            "Estimated list-price cost uses Google AI Gemini Flash-Lite paid-tier "
            "rates ($0.30/1M input, $2.50/1M output); actual free-tier usage is $0.00."
        ),
    }
