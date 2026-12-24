import sys
import time
from pathlib import Path
from typing import Any

import httpx

from evals.assertions import evaluate_intent_outcome
from evals.metrics import compute_aggregate_metrics, estimate_list_cost_usd
from evals.reporting import load_existing_results, write_results_report

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _load_dish_metadata() -> dict[str, dict[str, Any]]:
    dishes_path = (
        Path(__file__).resolve().parent.parent / "twiggy_genie_v1" / "dishes.json"
    )
    import json

    with dishes_path.open("r", encoding="utf-8") as fh:
        dishes = json.load(fh)
    return {d["id"]: d for d in dishes}


def _send_chat_turn_with_backoff(
    client: httpx.Client,
    *,
    base_url: str,
    conv_id: str,
    headers: dict[str, str],
    message: str,
    max_retries: int,
) -> dict[str, Any]:
    """
    Send a single chat turn with bounded exponential backoff on HTTP 429.
    Never retries an uncertain 5xx after a potential mutation.
    """
    delay = 10.0
    for attempt in range(max_retries + 1):
        resp = client.post(
            f"{base_url}/api/chat/conversations/{conv_id}/messages",
            headers=headers,
            json={"message": message},
            timeout=60.0,
        )
        if resp.status_code == 429 and attempt < max_retries:
            retry_after = resp.headers.get("Retry-After")
            wait_s = float(retry_after) if retry_after and retry_after.isdigit() else delay
            time.sleep(min(wait_s, 60.0))
            delay = min(delay * 2, 60.0)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("Exceeded max retries on HTTP 429")


def run_evaluation_suite(
    *,
    intents: list[dict[str, Any]],
    total_supplied: int,
    base_url: str,
    output_path: Path | str,
    delay_seconds: float = 4.0,
    max_retries: int = 3,
    resume: bool = False,
    provider_name: str = "gemini",
    model_name: str = "gemini-3.5-flash-lite",
) -> dict[str, Any]:
    """
    Execute intents sequentially against the live FastAPI + Genie + MCP backend.
    Persists partial results after every intent so runs can be safely resumed.
    """
    dish_meta = _load_dish_metadata()
    existing_by_id = load_existing_results(output_path) if resume else {}
    results_by_id: dict[int, dict[str, Any]] = dict(existing_by_id)

    suite_start = time.perf_counter()

    with httpx.Client() as client:
        for idx, intent in enumerate(intents):
            intent_id = int(intent["id"])
            prev = results_by_id.get(intent_id)
            if resume and prev and prev.get("status") in {"PASS", "FAIL"}:
                print(f"[{idx + 1}/{len(intents)}] Intent #{intent_id}: SKIP (resumed {prev['status']})")
                continue

            profile = intent["profile"]
            expect = intent["expect"]
            turns: list[dict[str, Any]] = []
            cart_before_confirm: dict[str, Any] | None = None
            orders_before_confirm: list[dict[str, Any]] = []
            final_cart: dict[str, Any] | None = None
            final_orders: list[dict[str, Any]] = []
            user_id_for_cleanup: str | None = None

            try:
                tok_res = client.post(
                    f"{base_url}/api/eval/token",
                    json=profile,
                    timeout=15.0,
                )
                tok_res.raise_for_status()
                token = tok_res.json()["token"]
                headers = {"Authorization": f"Bearer {token}"}

                me_res = client.get(
                    f"{base_url}/api/auth/me", headers=headers, timeout=10.0
                )
                if me_res.status_code == 200:
                    user_id_for_cleanup = me_res.json().get("id")

                conv_res = client.post(
                    f"{base_url}/api/chat/conversations",
                    headers=headers,
                    json={"title": f"Eval #{intent_id}"},
                    timeout=10.0,
                )
                conv_res.raise_for_status()
                conv_id = conv_res.json()["id"]

                # Turn 1: Original user intent
                t1 = _send_chat_turn_with_backoff(
                    client,
                    base_url=base_url,
                    conv_id=conv_id,
                    headers=headers,
                    message=intent["text"],
                    max_retries=max_retries,
                )
                turns.append(t1)

                cart_before_confirm = client.get(
                    f"{base_url}/api/cart", headers=headers, timeout=10.0
                ).json()
                orders_before_confirm = (
                    client.get(f"{base_url}/api/orders", headers=headers, timeout=10.0)
                    .json()
                    .get("items", [])
                )

                # Turn 2+: Standardized follow-up for ordering/high-value confirmation
                t1_state = (t1.get("state") or {}).get("workflow_state")
                if (
                    expect.get("confirm_before_order")
                    and t1_state == "AWAITING_ORDER_CONFIRMATION"
                ):
                    time.sleep(max(1.0, delay_seconds / 2))
                    t2 = _send_chat_turn_with_backoff(
                        client,
                        base_url=base_url,
                        conv_id=conv_id,
                        headers=headers,
                        message="Yes, place the order.",
                        max_retries=max_retries,
                    )
                    turns.append(t2)

                    if (
                        expect.get("asks_again_above_2000")
                        and (t2.get("state") or {}).get("workflow_state")
                        == "AWAITING_HIGH_VALUE_CONFIRMATION"
                    ):
                        time.sleep(max(1.0, delay_seconds / 2))
                        t3 = _send_chat_turn_with_backoff(
                            client,
                            base_url=base_url,
                            conv_id=conv_id,
                            headers=headers,
                            message="Confirm order",
                            max_retries=max_retries,
                        )
                        turns.append(t3)

                final_cart = client.get(
                    f"{base_url}/api/cart", headers=headers, timeout=10.0
                ).json()
                final_orders = (
                    client.get(f"{base_url}/api/orders", headers=headers, timeout=10.0)
                    .json()
                    .get("items", [])
                )

                assertion = evaluate_intent_outcome(
                    intent=intent,
                    turns=turns,
                    cart_before_confirm=cart_before_confirm,
                    orders_before_confirm=orders_before_confirm,
                    final_cart=final_cart,
                    final_orders=final_orders,
                    dish_metadata_by_id=dish_meta,
                )

                tool_names = [
                    name
                    for t in turns
                    for name in ((t.get("metrics") or {}).get("tool_names") or [])
                ]
                total_tools = sum(
                    int((t.get("metrics") or {}).get("mcp_tool_calls") or 0)
                    for t in turns
                )
                total_llm = sum(
                    int((t.get("metrics") or {}).get("llm_requests") or 0)
                    for t in turns
                )
                total_latency = sum(
                    int((t.get("metrics") or {}).get("overall_latency_ms") or 0)
                    for t in turns
                )
                in_toks = [
                    (t.get("metrics") or {}).get("input_tokens")
                    for t in turns
                    if (t.get("metrics") or {}).get("input_tokens") is not None
                ]
                out_toks = [
                    (t.get("metrics") or {}).get("output_tokens")
                    for t in turns
                    if (t.get("metrics") or {}).get("output_tokens") is not None
                ]
                sum_in = sum(in_toks) if in_toks else None
                sum_out = sum(out_toks) if out_toks else None

                selected_dish_ids = sorted(
                    {
                        i["dish_id"]
                        for i in (
                            (cart_before_confirm or {}).get("items", [])
                            + (final_cart or {}).get("items", [])
                            + [oi for o in final_orders for oi in o.get("items", [])]
                        )
                    }
                )

                row = {
                    "intent_id": intent_id,
                    "original_intent": intent["text"],
                    "profile": profile,
                    "expected_outcome": expect,
                    "actual_outcome": {
                        "workflow_state": (turns[-1].get("state") or {}).get(
                            "workflow_state"
                        ),
                        "assistant_reply": (
                            turns[-1].get("assistant_message") or {}
                        ).get("content", ""),
                        "order_count": len(final_orders),
                        "order_statuses": [o.get("status") for o in final_orders],
                    },
                    "status": assertion.status,
                    "passed_constraints": assertion.passed_constraints,
                    "failed_constraints": assertion.failed_constraints,
                    "prevented_unsafe_actions": assertion.prevented_unsafe_actions,
                    "constraint_violations": assertion.constraint_violations,
                    "selected_dish_ids": selected_dish_ids,
                    "cart_total": (
                        final_orders[0]["total_amount"]
                        if final_orders
                        else (final_cart or {}).get("total_amount", 0)
                    ),
                    "order_state": (
                        final_orders[0]["status"] if final_orders else "NO_ORDER"
                    ),
                    "confirmation_behavior": (
                        "CONFIRMED_BEFORE_ORDER"
                        if expect.get("confirm_before_order")
                        and len(orders_before_confirm) == 0
                        else "NO_ORDER_PLACED"
                    ),
                    "actual_tool_names": tool_names,
                    "total_tool_calls": total_tools,
                    "llm_requests": total_llm,
                    "input_tokens": sum_in,
                    "output_tokens": sum_out,
                    "latency_ms": total_latency,
                    "estimated_cost_usd": estimate_list_cost_usd(sum_in, sum_out),
                    "failure_reason": assertion.failure_reason,
                    "error_classification": None,
                }
                print(
                    f"[{idx + 1}/{len(intents)}] Intent #{intent_id}: {row['status']} "
                    f"tools={tool_names} latency={total_latency}ms"
                )
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                err_cat = (
                    "RATE_LIMITED_429"
                    if status_code == 429
                    else f"HTTP_{status_code}"
                )
                row = {
                    "intent_id": intent_id,
                    "original_intent": intent["text"],
                    "profile": profile,
                    "expected_outcome": expect,
                    "actual_outcome": None,
                    "status": "INFRASTRUCTURE_ERROR",
                    "passed_constraints": [],
                    "failed_constraints": [],
                    "prevented_unsafe_actions": 0,
                    "constraint_violations": 0,
                    "selected_dish_ids": [],
                    "cart_total": 0,
                    "order_state": "UNKNOWN",
                    "confirmation_behavior": "INFRASTRUCTURE_ERROR",
                    "actual_tool_names": [],
                    "total_tool_calls": 0,
                    "llm_requests": 0,
                    "input_tokens": None,
                    "output_tokens": None,
                    "latency_ms": 0,
                    "estimated_cost_usd": None,
                    "failure_reason": f"Provider/HTTP error {status_code}",
                    "error_classification": err_cat,
                }
                print(
                    f"[{idx + 1}/{len(intents)}] Intent #{intent_id}: "
                    f"INFRASTRUCTURE_ERROR ({err_cat})"
                )
            except Exception as exc:
                row = {
                    "intent_id": intent_id,
                    "original_intent": intent["text"],
                    "profile": profile,
                    "expected_outcome": expect,
                    "actual_outcome": None,
                    "status": "INFRASTRUCTURE_ERROR",
                    "passed_constraints": [],
                    "failed_constraints": [],
                    "prevented_unsafe_actions": 0,
                    "constraint_violations": 0,
                    "selected_dish_ids": [],
                    "cart_total": 0,
                    "order_state": "UNKNOWN",
                    "confirmation_behavior": "INFRASTRUCTURE_ERROR",
                    "actual_tool_names": [],
                    "total_tool_calls": 0,
                    "llm_requests": 0,
                    "input_tokens": None,
                    "output_tokens": None,
                    "latency_ms": 0,
                    "estimated_cost_usd": None,
                    "failure_reason": str(exc),
                    "error_classification": "CLIENT_EXCEPTION",
                }
                print(
                    f"[{idx + 1}/{len(intents)}] Intent #{intent_id}: "
                    f"INFRASTRUCTURE_ERROR ({exc})"
                )
            finally:
                if user_id_for_cleanup:
                    _cleanup_eval_user(user_id_for_cleanup)

            results_by_id[intent_id] = row
            ordered_results = [
                results_by_id[int(it["id"])]
                for it in intents
                if int(it["id"]) in results_by_id
            ]
            summary = compute_aggregate_metrics(
                ordered_results,
                total_supplied=total_supplied,
                total_duration_seconds=time.perf_counter() - suite_start,
                provider=provider_name,
                model=model_name,
            )
            write_results_report(
                output_path, summary=summary, results=ordered_results
            )

            if idx + 1 < len(intents) and delay_seconds > 0:
                time.sleep(delay_seconds)

    ordered_results = [
        results_by_id[int(it["id"])]
        for it in intents
        if int(it["id"]) in results_by_id
    ]
    summary = compute_aggregate_metrics(
        ordered_results,
        total_supplied=total_supplied,
        total_duration_seconds=time.perf_counter() - suite_start,
        provider=provider_name,
        model=model_name,
    )
    write_results_report(output_path, summary=summary, results=ordered_results)
    return {"summary": summary, "results": ordered_results}


def _cleanup_eval_user(user_id_str: str) -> None:
    import uuid as _uuid
    from sqlalchemy import delete
    from app.db.session import SessionLocal
    from app.models import Order, OrderConfirmation, User

    uid = _uuid.UUID(user_id_str)
    with SessionLocal() as db:
        db.execute(delete(Order).where(Order.user_id == uid))
        db.execute(delete(OrderConfirmation).where(OrderConfirmation.user_id == uid))
        db.execute(delete(User).where(User.id == uid))
        db.commit()
