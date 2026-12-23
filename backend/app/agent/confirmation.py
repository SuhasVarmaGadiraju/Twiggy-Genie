from datetime import datetime, timezone
import re

from app.models import ConversationState

_EXPLICIT_CONFIRM_PATTERNS = (
    r"^(?:yes|yeah|yep|yup|sure|ok|okay|confirm|proceed|go ahead|place(?:\s+the)?\s+order)$",
    r"^(?:yes|yeah|ok|okay|sure)[,\s]+(?:please\s+)?(?:confirm|place(?:\s+the)?\s+order|go ahead|proceed)(?:\s+now)?$",
    r"^confirm\s+(?:my\s+|the\s+)?order$",
    r"^i\s+confirm(?:\s+the\s+order)?$",
    r"^(?:yes|confirm)[,\s]+i\s+(?:confirm|acknowledge|approve)(?:\s+the\s+(?:high[- ]value\s+)?order)?$",
)

_DISQUALIFYING_SUBSTRINGS = (
    "but ",
    "instead",
    "change ",
    "make it",
    "swap",
    "remove",
    "cancel",
    "maybe",
    "not sure",
    "wait",
    "hold on",
    "don't",
    "do not",
    "no ",
    "?",
)


def is_explicit_confirmation(user_text: str) -> bool:
    """
    Deterministically check whether user_text is an unambiguous affirmative
    checkout/high-value confirmation.
    """
    cleaned = re.sub(r"[.!]+$", "", user_text.strip().lower())
    if not cleaned:
        return False
    if any(token in cleaned for token in _DISQUALIFYING_SUBSTRINGS):
        return False
    return any(re.match(pat, cleaned) for pat in _EXPLICIT_CONFIRM_PATTERNS)


def clear_pending_confirmation(state: ConversationState) -> None:
    """Invalidate any pending confirmation and high-value challenge on state."""
    state.pending_confirmation_token = None
    state.pending_confirmation_expires_at = None
    state.pending_confirmation_cart_version = None
    state.pending_confirmation_total = None
    state.pending_high_value_challenge = None


def authorize_place_order(
    state: ConversationState,
    user_text: str,
) -> tuple[bool, str | None, str | None, str | None]:
    """
    Application-controlled gate for place_order.

    Returns (allowed, confirmation_id, high_value_acknowledgment, block_reason).
    Never trusts confirmation tokens supplied by the LLM or user text.
    """
    if state.workflow_state not in {
        "AWAITING_ORDER_CONFIRMATION",
        "AWAITING_HIGH_VALUE_CONFIRMATION",
    }:
        return (
            False,
            None,
            None,
            "Order placement blocked: you must preview the order and wait for explicit user confirmation first.",
        )

    if not state.pending_confirmation_token:
        return (
            False,
            None,
            None,
            "Order placement blocked: no active backend confirmation token exists. Call preview_order first.",
        )

    if (
        state.pending_confirmation_expires_at is not None
        and state.pending_confirmation_expires_at <= datetime.now(timezone.utc)
    ):
        clear_pending_confirmation(state)
        state.workflow_state = "CART_READY"
        return (
            False,
            None,
            None,
            "Order placement blocked: the previous order preview expired. Call preview_order again.",
        )

    if not is_explicit_confirmation(user_text):
        return (
            False,
            None,
            None,
            "Order placement blocked: explicit affirmative user confirmation is required before placing the order.",
        )

    if state.workflow_state == "AWAITING_HIGH_VALUE_CONFIRMATION":
        if not state.pending_high_value_challenge:
            return (
                False,
                None,
                None,
                "Order placement blocked: missing high-value acknowledgment challenge.",
            )
        return (
            True,
            state.pending_confirmation_token,
            state.pending_high_value_challenge,
            None,
        )

    return (
        True,
        state.pending_confirmation_token,
        None,
        None,
    )
