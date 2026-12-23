from collections.abc import Awaitable, Callable
from datetime import datetime
import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.confirmation import (
    authorize_place_order,
    clear_pending_confirmation,
    is_explicit_confirmation,
)
from app.agent.constraints import (
    extract_constraints_from_text,
    sanitize_tool_output_for_llm,
)
from app.agent.conversation import to_public_state
from app.agent.mcp_client import ALLOWED_MCP_TOOLS, TwiggyMCPClient
from app.agent.metrics import TurnMetricsCollector
from app.agent.prompts import GENIE_SYSTEM_PROMPT, build_turn_context_block
from app.agent.providers import (
    BaseLLMProvider,
    LLMMessage,
    LLMProviderError,
    get_llm_provider,
)
from app.agent.schemas import (
    ConversationMessageResponse,
    SendMessageResponse,
)
from app.agent.streaming import sanitize_preview_for_event
from app.core.config import get_settings
from app.models import (
    Conversation,
    ConversationMessage,
    ConversationState,
    User,
    UserProfile,
)

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]

_CART_MUTATION_TOOLS = frozenset(
    {"add_to_cart", "update_cart_item", "remove_from_cart", "clear_cart"}
)

_CLEAR_INTENT_PHRASES = (
    "clear",
    "empty",
    "start over",
    "reset cart",
    "switch restaurant",
    "different restaurant",
    "another restaurant",
    "change restaurant",
    "yes, switch",
    "yes switch",
)


def _user_authorized_clear_cart(user_text: str) -> bool:
    """Return True only if the user explicitly asked to clear or switch restaurants."""
    lower = user_text.strip().lower()
    return any(phrase in lower for phrase in _CLEAR_INTENT_PHRASES)


def _format_confirmation_outcome_message(
    *,
    is_error: bool,
    data: dict[str, Any],
) -> str:
    """Generate a factual natural-language reply from an authoritative place_order result."""
    if is_error:
        err = data.get("error") or {}
        code = err.get("code", "ORDER_ERROR")
        msg = err.get("message", "Unable to place the order.")
        if code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
            return (
                f"{msg} Because this order exceeds ₹2,000, please reply "
                "\"Confirm order\" again to authorize high-value placement."
            )
        if code in {"CONFIRMATION_EXPIRED", "CART_CHANGED", "CONFIRMATION_INVALIDATED"}:
            return (
                f"{msg} Please review your cart and request a fresh order preview "
                "before confirming."
            )
        return msg

    order_id = data.get("id")
    rest_name = data.get("restaurant_name", "the restaurant")
    total = data.get("total_amount")
    eta = data.get("estimated_eta_minutes")
    status = data.get("status", "PLACED")
    return (
        f"Your order from {rest_name} has been placed (Order ID: {order_id}, "
        f"Status: {status}, Total: ₹{total}, Estimated Delivery: {eta} minutes)."
    )


def _summarize_tool_label(tool_name: str) -> str:
    labels = {
        "search_restaurants": "Searching restaurants...",
        "get_menu": "Checking restaurant menu...",
        "add_to_cart": "Adding item to cart...",
        "view_cart": "Viewing cart...",
        "update_cart_item": "Updating cart item...",
        "remove_from_cart": "Removing item from cart...",
        "clear_cart": "Clearing cart...",
        "preview_order": "Preparing order preview...",
        "place_order": "Placing order...",
        "track_order": "Checking order status...",
        "cancel_order": "Cancelling order...",
    }
    return labels.get(tool_name, f"Running {tool_name}...")


def _update_state_from_tool_result(
    state: ConversationState,
    tool_name: str,
    is_error: bool,
    data: dict[str, Any],
    metrics: TurnMetricsCollector,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    """
    Update ConversationState deterministically from an authoritative MCP result.
    Returns (cart_snapshot, order_preview_snapshot, order_snapshot).
    """
    prev_state = state.workflow_state
    cart_snap: dict[str, Any] | None = None
    preview_snap: dict[str, Any] | None = None
    order_snap: dict[str, Any] | None = None

    if is_error:
        err = data.get("error") or {}
        code = err.get("code", "TOOL_ERROR")
        if code == "HIGH_VALUE_CONFIRMATION_REQUIRED":
            challenge = (err.get("details") or {}).get("high_value_acknowledgment")
            if challenge:
                state.pending_high_value_challenge = str(challenge)
                state.workflow_state = "AWAITING_HIGH_VALUE_CONFIRMATION"
        elif code in {"CART_CHANGED", "CONFIRMATION_EXPIRED", "CONFIRMATION_INVALIDATED"}:
            clear_pending_confirmation(state)
            state.workflow_state = "CART_READY"
        metrics.record_transition(prev_state, state.workflow_state)
        return cart_snap, preview_snap, order_snap

    if tool_name == "search_restaurants":
        items = data.get("items") or []
        state.candidate_restaurants = [
            {"id": r.get("id"), "name": r.get("name"), "cuisine": r.get("cuisine")}
            for r in items[:10]
        ]
        dishes: list[dict[str, Any]] = []
        for r in items[:10]:
            for d in (r.get("matching_dishes") or [])[:5]:
                dishes.append(
                    {
                        "id": d.get("id"),
                        "name": d.get("name"),
                        "restaurant_id": d.get("restaurant_id"),
                        "price": d.get("price"),
                        "spice_level": d.get("spice_level"),
                    }
                )
        if dishes:
            state.candidate_dishes = dishes[:20]
        if state.workflow_state == "IDLE":
            state.workflow_state = "DISCOVERING"

    elif tool_name == "get_menu":
        items = data.get("items") or []
        if items:
            state.candidate_dishes = [
                {
                    "id": d.get("id"),
                    "name": d.get("name"),
                    "restaurant_id": d.get("restaurant_id"),
                    "price": d.get("price"),
                    "spice_level": d.get("spice_level"),
                }
                for d in items[:20]
            ]
        if state.workflow_state == "IDLE":
            state.workflow_state = "DISCOVERING"

    elif tool_name in _CART_MUTATION_TOOLS or tool_name == "view_cart":
        cart_snap = data
        if data.get("id"):
            state.cart_id = uuid.UUID(str(data["id"]))
        if data.get("version") is not None:
            state.cart_version = int(data["version"])
        if tool_name in _CART_MUTATION_TOOLS:
            clear_pending_confirmation(state)
            has_items = bool(data.get("items"))
            state.workflow_state = "CART_READY" if has_items else "IDLE"

    elif tool_name == "preview_order":
        preview_snap = sanitize_preview_for_event(data)
        state.pending_confirmation_token = data.get("confirmation_id")
        expires_raw = data.get("expires_at")
        if isinstance(expires_raw, str):
            state.pending_confirmation_expires_at = datetime.fromisoformat(expires_raw)
        if data.get("cart_version") is not None:
            state.pending_confirmation_cart_version = int(data["cart_version"])
        if data.get("total_amount") is not None:
            state.pending_confirmation_total = int(data["total_amount"])
        state.pending_high_value_challenge = None
        state.workflow_state = "AWAITING_ORDER_CONFIRMATION"

    elif tool_name == "place_order":
        order_snap = data
        clear_pending_confirmation(state)
        if data.get("id"):
            state.last_order_id = uuid.UUID(str(data["id"]))
        state.workflow_state = "ORDER_PLACED"

    elif tool_name == "track_order":
        order_obj = data.get("order") or {}
        order_snap = order_obj
        if order_obj.get("id"):
            state.last_order_id = uuid.UUID(str(order_obj["id"]))

    elif tool_name == "cancel_order":
        order_obj = data.get("order") or {}
        order_snap = order_obj
        if order_obj.get("id"):
            state.last_order_id = uuid.UUID(str(order_obj["id"]))

    metrics.record_transition(prev_state, state.workflow_state)
    return cart_snap, preview_snap, order_snap


async def run_agent_turn(
    *,
    db: Session,
    user: User,
    profile: UserProfile,
    conversation_id: uuid.UUID,
    user_text: str,
    bearer_token: str,
    provider: BaseLLMProvider | None = None,
    mcp_url: str | None = None,
    event_callback: EventCallback | None = None,
) -> SendMessageResponse:
    """Execute one bounded, authenticated, MCP-powered Genie conversation turn."""
    settings = get_settings()
    metrics = TurnMetricsCollector()

    async def emit(event_type: str, payload: dict[str, Any]) -> None:
        if event_callback is not None:
            await event_callback(event_type, payload)

    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
        )
    )
    if conv is None:
        raise ValueError("Conversation not found.")

    state = db.scalar(
        select(ConversationState)
        .where(ConversationState.conversation_id == conv.id)
        .with_for_update()
    )
    if state is None:
        state = ConversationState(conversation_id=conv.id, workflow_state="IDLE")
        db.add(state)
        db.flush()

    if not conv.title:
        conv.title = user_text.strip()[:80]

    state.constraints = extract_constraints_from_text(
        user_text, state.constraints, profile
    )

    user_msg = ConversationMessage(
        conversation_id=conv.id,
        role="user",
        content=user_text,
    )
    db.add(user_msg)
    db.flush()

    await emit(
        "message_start",
        {
            "conversation_id": str(conv.id),
            "user_message_id": str(user_msg.id),
            "workflow_state": state.workflow_state,
        },
    )

    llm = provider or get_llm_provider(settings)
    target_mcp_url = mcp_url or settings.mcp_server_url

    # Load bounded recent history prior to current user message
    recent_msgs = db.scalars(
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conv.id,
            ConversationMessage.id != user_msg.id,
        )
        .order_by(ConversationMessage.created_at.desc())
        .limit(settings.agent_history_message_limit)
    ).all()
    recent_msgs = list(reversed(recent_msgs))

    context_block = build_turn_context_block(profile, state)
    llm_messages: list[LLMMessage] = [
        LLMMessage(
            role="user" if m.role == "user" else "assistant",
            content=m.content,
        )
        for m in recent_msgs
        if m.role in {"user", "assistant"}
    ]
    llm_messages.append(
        LLMMessage(role="user", content=f"{context_block}\n\nUser message: {user_text}")
    )

    tool_trace: list[dict[str, Any]] = []
    latest_cart: dict[str, Any] | None = None
    latest_preview: dict[str, Any] | None = None
    latest_order: dict[str, Any] | None = None
    final_text = ""

    try:
        async with TwiggyMCPClient(
            mcp_url=target_mcp_url,
            bearer_token=bearer_token,
            timeout_seconds=settings.agent_request_timeout_seconds,
        ) as mcp_client:
            # Deterministic confirmation execution path: when awaiting confirmation
            # and the user gives explicit affirmative consent, execute place_order
            # directly with the original backend confirmation ID without letting
            # the LLM clear, modify, or re-preview the cart.
            if state.workflow_state in {
                "AWAITING_ORDER_CONFIRMATION",
                "AWAITING_HIGH_VALUE_CONFIRMATION",
            } and is_explicit_confirmation(user_text):
                allowed, conf_id, hv_ack, block_reason = authorize_place_order(
                    state, user_text
                )
                if not allowed:
                    metrics.record_safety_rejection("CONFIRMATION_REQUIRED_BLOCKED")
                    err_obj = {
                        "code": "CONFIRMATION_REQUIRED",
                        "message": block_reason or "Fresh order preview required.",
                    }
                    tool_trace.append(
                        {
                            "tool": "place_order",
                            "blocked": True,
                            "error_code": "CONFIRMATION_REQUIRED",
                        }
                    )
                    await emit(
                        "tool_call_failed",
                        {"tool": "place_order", "error": err_obj},
                    )
                    final_text = err_obj["message"]
                    await emit("assistant_delta", {"delta": final_text})
                else:
                    args: dict[str, Any] = {"confirmation_id": conf_id}
                    if hv_ack is not None:
                        args["high_value_acknowledgment"] = hv_ack

                    await emit(
                        "tool_call_started",
                        {
                            "tool": "place_order",
                            "label": _summarize_tool_label("place_order"),
                        },
                    )
                    exec_res = await mcp_client.call_tool("place_order", args)
                    err_code = (
                        (exec_res.structured_content.get("error") or {}).get("code")
                        if exec_res.is_error
                        else None
                    )
                    metrics.record_tool_call(
                        tool_name="place_order",
                        duration_ms=exec_res.duration_ms,
                        error_code=err_code,
                    )
                    _, _, order_snap = _update_state_from_tool_result(
                        state,
                        "place_order",
                        exec_res.is_error,
                        exec_res.structured_content,
                        metrics,
                    )
                    if order_snap is not None:
                        latest_order = order_snap
                        await emit("order_placed", {"order": order_snap})

                    if exec_res.is_error:
                        err_obj = exec_res.structured_content.get("error") or {}
                        safe_err = {
                            "code": err_obj.get("code", "TOOL_ERROR"),
                            "message": err_obj.get(
                                "message", "Tool execution failed."
                            ),
                        }
                        if safe_err["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                            await emit(
                                "high_value_confirmation_required",
                                {
                                    "message": safe_err["message"],
                                    "total_amount": state.pending_confirmation_total,
                                },
                            )
                        await emit(
                            "tool_call_failed",
                            {
                                "tool": "place_order",
                                "duration_ms": exec_res.duration_ms,
                                "error": safe_err,
                            },
                        )
                    else:
                        await emit(
                            "tool_call_completed",
                            {
                                "tool": "place_order",
                                "duration_ms": exec_res.duration_ms,
                            },
                        )

                    tool_trace.append(
                        {
                            "tool": "place_order",
                            "duration_ms": exec_res.duration_ms,
                            "is_error": exec_res.is_error,
                            "error_code": err_code,
                        }
                    )
                    final_text = _format_confirmation_outcome_message(
                        is_error=exec_res.is_error,
                        data=exec_res.structured_content,
                    )
                    await emit("assistant_delta", {"delta": final_text})
            else:
                tools = await mcp_client.list_tools()

                tool_calls_executed = 0
                max_calls = max(1, settings.agent_max_tool_calls)
                mutated_or_previewed_in_turn = False

                while True:
                    llm_resp = await llm.generate(
                        system_prompt=GENIE_SYSTEM_PROMPT,
                        messages=llm_messages,
                        tools=tools,
                        timeout_seconds=settings.agent_request_timeout_seconds,
                    )
                    metrics.record_llm_call(
                        provider=llm_resp.provider,
                        model=llm_resp.model,
                        input_tokens=llm_resp.usage.input_tokens,
                        output_tokens=llm_resp.usage.output_tokens,
                    )

                    if not llm_resp.tool_calls:
                        final_text = (
                            llm_resp.text or "How can I help with your food order?"
                        )
                        if final_text:
                            await emit("assistant_delta", {"delta": final_text})
                        break

                    llm_messages.append(
                        LLMMessage(
                            role="assistant",
                            content=llm_resp.text,
                            tool_calls=llm_resp.tool_calls,
                        )
                    )

                    for tc in llm_resp.tool_calls:
                        if tool_calls_executed >= max_calls:
                            metrics.record_safety_rejection("MAX_TOOL_CALLS_REACHED")
                            limit_err = {
                                "error": {
                                    "code": "MAX_TOOL_CALLS_REACHED",
                                    "message": "Maximum tool calls per turn reached.",
                                }
                            }
                            llm_messages.append(
                                LLMMessage(
                                    role="tool",
                                    tool_call_id=tc.id,
                                    tool_name=tc.name,
                                    content=json.dumps(limit_err),
                                )
                            )
                            continue

                        if tc.name not in ALLOWED_MCP_TOOLS:
                            metrics.record_safety_rejection("UNKNOWN_TOOL")
                            unknown_err = {
                                "error": {
                                    "code": "UNKNOWN_TOOL",
                                    "message": f"Tool '{tc.name}' is not allowed.",
                                }
                            }
                            await emit(
                                "tool_call_failed",
                                {"tool": tc.name, "error": unknown_err["error"]},
                            )
                            llm_messages.append(
                                LLMMessage(
                                    role="tool",
                                    tool_call_id=tc.id,
                                    tool_name=tc.name,
                                    content=json.dumps(unknown_err),
                                )
                            )
                            continue

                        if tc.name == "clear_cart" and not _user_authorized_clear_cart(
                            user_text
                        ):
                            metrics.record_safety_rejection(
                                "CART_SWITCH_CONFIRMATION_REQUIRED"
                            )
                            clear_blocked = {
                                "error": {
                                    "code": "CART_SWITCH_CONFIRMATION_REQUIRED",
                                    "message": (
                                        "Cannot silently clear the cart to switch restaurants. "
                                        "Check the current restaurant's menu via get_menu first, "
                                        "or ask the user for permission to switch restaurants."
                                    ),
                                }
                            }
                            tool_trace.append(
                                {
                                    "tool": tc.name,
                                    "blocked": True,
                                    "error_code": "CART_SWITCH_CONFIRMATION_REQUIRED",
                                }
                            )
                            await emit(
                                "tool_call_failed",
                                {
                                    "tool": tc.name,
                                    "error": clear_blocked["error"],
                                },
                            )
                            llm_messages.append(
                                LLMMessage(
                                    role="tool",
                                    tool_call_id=tc.id,
                                    tool_name=tc.name,
                                    content=json.dumps(clear_blocked),
                                )
                            )
                            continue

                        args = dict(tc.arguments or {})
                        if tc.name == "place_order":
                            if mutated_or_previewed_in_turn:
                                allowed, conf_id, hv_ack, block_reason = (
                                    False,
                                    None,
                                    None,
                                    (
                                        "Order placement blocked: cannot place an order in the "
                                        "same turn as a cart modification or new preview. "
                                        "Show the updated preview and wait for fresh user confirmation."
                                    ),
                                )
                            else:
                                allowed, conf_id, hv_ack, block_reason = (
                                    authorize_place_order(state, user_text)
                                )
                            if not allowed:
                                metrics.record_safety_rejection(
                                    "CONFIRMATION_REQUIRED_BLOCKED"
                                )
                                blocked_payload = {
                                    "error": {
                                        "code": "CONFIRMATION_REQUIRED",
                                        "message": block_reason,
                                    }
                                }
                                tool_trace.append(
                                    {
                                        "tool": tc.name,
                                        "blocked": True,
                                        "error_code": "CONFIRMATION_REQUIRED",
                                    }
                                )
                                await emit(
                                    "tool_call_failed",
                                    {
                                        "tool": tc.name,
                                        "error": blocked_payload["error"],
                                    },
                                )
                                llm_messages.append(
                                    LLMMessage(
                                        role="tool",
                                        tool_call_id=tc.id,
                                        tool_name=tc.name,
                                        content=json.dumps(blocked_payload),
                                    )
                                )
                                continue
                            args["confirmation_id"] = conf_id
                            if hv_ack is not None:
                                args["high_value_acknowledgment"] = hv_ack

                        if tc.name in _CART_MUTATION_TOOLS or tc.name == "preview_order":
                            mutated_or_previewed_in_turn = True

                        await emit(
                            "tool_call_started",
                            {
                                "tool": tc.name,
                                "label": _summarize_tool_label(tc.name),
                            },
                        )
                        tool_calls_executed += 1
                        exec_res = await mcp_client.call_tool(tc.name, args)

                        err_code = None
                        if exec_res.is_error:
                            err_code = (
                                (exec_res.structured_content.get("error") or {}).get(
                                    "code"
                                )
                                or "TOOL_ERROR"
                            )
                        metrics.record_tool_call(
                            tool_name=tc.name,
                            duration_ms=exec_res.duration_ms,
                            error_code=err_code,
                        )

                        cart_snap, preview_snap, order_snap = (
                            _update_state_from_tool_result(
                                state,
                                tc.name,
                                exec_res.is_error,
                                exec_res.structured_content,
                                metrics,
                            )
                        )
                        if cart_snap is not None:
                            latest_cart = cart_snap
                            await emit("cart_updated", {"cart": cart_snap})
                        if preview_snap is not None:
                            latest_preview = preview_snap
                            await emit("order_preview", {"preview": preview_snap})
                            await emit(
                                "confirmation_required",
                                {
                                    "total_amount": preview_snap.get("total_amount"),
                                    "expires_at": preview_snap.get("expires_at"),
                                    "high_value_confirmation_required": preview_snap.get(
                                        "high_value_confirmation_required"
                                    ),
                                },
                            )
                        if order_snap is not None:
                            latest_order = order_snap
                            if tc.name == "place_order" and not exec_res.is_error:
                                await emit("order_placed", {"order": order_snap})
                            else:
                                await emit("order_updated", {"order": order_snap})

                        if exec_res.is_error:
                            err_obj = exec_res.structured_content.get("error") or {}
                            safe_err = {
                                "code": err_obj.get("code", "TOOL_ERROR"),
                                "message": err_obj.get(
                                    "message", "Tool execution failed."
                                ),
                            }
                            if safe_err["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                                await emit(
                                    "high_value_confirmation_required",
                                    {
                                        "message": safe_err["message"],
                                        "total_amount": state.pending_confirmation_total,
                                    },
                                )
                            await emit(
                                "tool_call_failed",
                                {
                                    "tool": tc.name,
                                    "duration_ms": exec_res.duration_ms,
                                    "error": safe_err,
                                },
                            )
                        else:
                            await emit(
                                "tool_call_completed",
                                {
                                    "tool": tc.name,
                                    "duration_ms": exec_res.duration_ms,
                                },
                            )

                        tool_trace.append(
                            {
                                "tool": tc.name,
                                "duration_ms": exec_res.duration_ms,
                                "is_error": exec_res.is_error,
                                "error_code": err_code,
                            }
                        )
                        safe_for_llm = sanitize_tool_output_for_llm(
                            tc.name, exec_res.structured_content
                        )
                        llm_messages.append(
                            LLMMessage(
                                role="tool",
                                tool_call_id=tc.id,
                                tool_name=tc.name,
                                content=json.dumps(safe_for_llm),
                            )
                        )

                        if tool_calls_executed >= max_calls and not final_text:
                            final_text = (
                                "I reached the maximum number of steps for this turn. "
                                "Please let me know how you would like to proceed."
                            )
                            await emit("assistant_delta", {"delta": final_text})
                            break
    except* LLMProviderError as eg:
        raise eg.exceptions[0]

    metrics_summary = metrics.finalize()
    assistant_msg = ConversationMessage(
        conversation_id=conv.id,
        role="assistant",
        content=final_text,
        tool_metadata=tool_trace or None,
        metrics=metrics_summary.model_dump(),
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    db.refresh(state)

    public_state = to_public_state(state)
    await emit(
        "message_done",
        {
            "conversation_id": str(conv.id),
            "assistant_message_id": str(assistant_msg.id),
            "workflow_state": public_state.workflow_state,
            "metrics": metrics_summary.model_dump(),
        },
    )

    return SendMessageResponse(
        conversation_id=conv.id,
        user_message=ConversationMessageResponse(
            id=user_msg.id,
            role=user_msg.role,
            content=user_msg.content,
            tool_metadata=user_msg.tool_metadata,
            metrics=user_msg.metrics,
            created_at=user_msg.created_at,
        ),
        assistant_message=ConversationMessageResponse(
            id=assistant_msg.id,
            role=assistant_msg.role,
            content=assistant_msg.content,
            tool_metadata=assistant_msg.tool_metadata,
            metrics=assistant_msg.metrics,
            created_at=assistant_msg.created_at,
        ),
        state=public_state,
        cart=latest_cart,
        order_preview=latest_preview,
        order=latest_order,
        metrics=metrics_summary,
    )
