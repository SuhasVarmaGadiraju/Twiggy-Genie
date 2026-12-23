from collections import deque
from datetime import datetime, timedelta, timezone
import json
import socket
import threading
import time
import unittest
import uuid

import httpx
from sqlalchemy import delete
import uvicorn

from app.agent.confirmation import authorize_place_order, is_explicit_confirmation
from app.agent.constraints import extract_constraints_from_text
from app.agent.providers.base import (
    BaseLLMProvider,
    LLMMessage,
    LLMProviderError,
    LLMResponse,
    LLMToolCall,
    LLMUsage,
    ToolDefinition,
)
from app.agent.providers.gemini import _to_gemini_contents
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import ConversationState, Dish, Restaurant, User, UserProfile


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class ScriptedLLMProvider(BaseLLMProvider):
    """Deterministic scripted LLM provider for automated agent testing."""

    provider_name = "mock"
    model_name = "mock-genie-1"

    def __init__(self, script: list[LLMResponse | Exception]) -> None:
        self._queue: deque[LLMResponse | Exception] = deque(script)
        self.recorded_messages: list[list[LLMMessage]] = []
        self.recorded_tools: list[list[ToolDefinition]] = []

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
        timeout_seconds: float,
    ) -> LLMResponse:
        self.recorded_messages.append(messages)
        self.recorded_tools.append(tools)
        if not self._queue:
            return LLMResponse(
                text="Done.",
                usage=LLMUsage(input_tokens=10, output_tokens=5),
                provider=self.provider_name,
                model=self.model_name,
            )
        nxt = self._queue.popleft()
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


class GenieAgentTests(unittest.TestCase):
    """Automated tests for Genie agent orchestration, safety, state machine, and SSE."""

    _server: uvicorn.Server
    _thread: threading.Thread
    _base_url: str
    _created_user_ids: list[uuid.UUID]

    @classmethod
    def setUpClass(cls) -> None:
        port = _find_free_port()
        cls._base_url = f"http://127.0.0.1:{port}"
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        cls._server = uvicorn.Server(config)
        cls._thread = threading.Thread(target=cls._server.run, daemon=True)
        cls._thread.start()

        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            try:
                res = httpx.get(f"{cls._base_url}/api/health", timeout=1.0)
                if res.status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)
        else:
            raise RuntimeError("Test server failed to start.")

    @classmethod
    def tearDownClass(cls) -> None:
        app.state.llm_provider_override = None
        cls._server.should_exit = True
        cls._thread.join(timeout=10.0)

    def setUp(self) -> None:
        self._created_user_ids = []
        app.state.llm_provider_override = None

    def tearDown(self) -> None:
        app.state.llm_provider_override = None
        if self._created_user_ids:
            with SessionLocal() as session:
                session.execute(
                    delete(User).where(User.id.in_(self._created_user_ids))
                )
                session.commit()

    def _eval_token(
        self,
        *,
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int | None = None,
    ) -> str:
        payload: dict = {
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
        }
        if budget is not None:
            payload["budget"] = budget
        res = httpx.post(f"{self._base_url}/api/eval/token", json=payload, timeout=5.0)
        self.assertEqual(res.status_code, 200)
        token = res.json()["token"]
        self._created_user_ids.append(uuid.UUID(decode_access_token(token)["sub"]))
        return token

    def _create_conv(self, token: str, title: str | None = None) -> str:
        res = httpx.post(
            f"{self._base_url}/api/chat/conversations",
            headers={"Authorization": f"Bearer {token}"},
            json={"title": title} if title else {},
            timeout=5.0,
        )
        self.assertEqual(res.status_code, 201)
        return res.json()["id"]

    def test_constraint_extraction_and_confirmation_gate_units(self) -> None:
        profile = UserProfile(
            user_id=uuid.uuid4(),
            diet="veg",
            allergens=["peanut"],
            city="Bengaluru",
            budget=400,
        )
        # Temporary constraints narrow budget/diet/allergens, never weaken saved profile
        c1 = extract_constraints_from_text(
            "Order something spicy jain under ₹250 within 25 mins, no dairy",
            {},
            profile,
        )
        self.assertEqual(c1["max_budget"], 250)
        self.assertEqual(c1["max_eta"], 25)
        self.assertEqual(c1["diet"], "jain")
        self.assertIn("dairy", c1["extra_allergens"])

        # Attempting to weaken diet to nonveg is ignored
        c2 = extract_constraints_from_text("actually give me nonveg under 900", {}, profile)
        self.assertNotIn("diet", c2)
        self.assertEqual(c2["max_budget"], 400)

        # Confirmation parser tests
        self.assertTrue(is_explicit_confirmation("Yes"))
        self.assertTrue(is_explicit_confirmation("Yes, place the order."))
        self.assertTrue(is_explicit_confirmation("Confirm order"))
        self.assertFalse(is_explicit_confirmation("Yes, but make it two"))
        self.assertFalse(is_explicit_confirmation("Maybe later"))
        self.assertFalse(is_explicit_confirmation("Order something spicy"))
        self.assertFalse(is_explicit_confirmation("Confirm?"))

        # State machine gate blocks premature or expired placement
        state = ConversationState(
            conversation_id=uuid.uuid4(),
            workflow_state="CART_READY",
            pending_confirmation_token="secret-tok",
        )
        allowed, _, _, reason = authorize_place_order(state, "Yes")
        self.assertFalse(allowed)
        self.assertIn("preview", reason.lower())

        state.workflow_state = "AWAITING_ORDER_CONFIRMATION"
        state.pending_confirmation_expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        allowed_exp, _, _, _ = authorize_place_order(state, "Yes")
        self.assertFalse(allowed_exp)
        self.assertEqual(state.workflow_state, "CART_READY")

    def test_gemini_thought_signature_preserved_in_contents(self) -> None:
        sig = b"test-thought-signature-bytes"
        contents = _to_gemini_contents(
            [
                LLMMessage(role="user", content="Find veg food"),
                LLMMessage(
                    role="assistant",
                    content="",
                    tool_calls=[
                        LLMToolCall(
                            id="call_1",
                            name="search_restaurants",
                            arguments={"diet": "veg"},
                            thought_signature=sig,
                        )
                    ],
                ),
                LLMMessage(
                    role="tool",
                    tool_call_id="call_1",
                    tool_name="search_restaurants",
                    content='{"items": []}',
                ),
            ]
        )
        self.assertEqual(len(contents), 3)
        fc_part = contents[1].parts[0]
        self.assertEqual(fc_part.thought_signature, sig)
        self.assertEqual(fc_part.function_call.name, "search_restaurants")
        self.assertEqual(fc_part.function_call.id, "call_1")

    def test_end_to_end_ordering_confirmation_gate_and_ownership(self) -> None:
        tok_a = self._eval_token(diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500)
        tok_b = self._eval_token(diet="veg", city="Bengaluru", budget=500)

        with SessionLocal() as db:
            safe_dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open.is_(True),
                    Restaurant.city == "Bengaluru",
                    Dish.veg_type == "veg",
                    Dish.allergens == [],
                    Dish.price <= 250,
                )
                .order_by(Dish.id)
                .first()
            )
            self.assertIsNotNone(safe_dish)

        conv_id = self._create_conv(tok_a)

        # Turn 1: User asks to order. Even if LLM hallucinates place_order, it MUST be blocked!
        app.state.llm_provider_override = ScriptedLLMProvider(
            [
                LLMResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(id="c1", name="search_restaurants", arguments={"limit": 3}),
                        LLMToolCall(id="c2", name="add_to_cart", arguments={"dish_id": safe_dish.id, "quantity": 1}),
                        LLMToolCall(id="c3", name="preview_order", arguments={}),
                        LLMToolCall(id="c4", name="place_order", arguments={"confirmation_id": "fake-llm-token"}),
                    ],
                    usage=LLMUsage(input_tokens=100, output_tokens=40),
                ),
                LLMResponse(
                    text="Your order preview is ready. Please confirm to place the order.",
                    usage=LLMUsage(input_tokens=150, output_tokens=20),
                ),
            ]
        )

        r1 = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"message": "Order something vegetarian under 250"},
            timeout=15.0,
        )
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertEqual(d1["state"]["workflow_state"], "AWAITING_ORDER_CONFIRMATION")
        self.assertTrue(d1["state"]["has_pending_confirmation"])
        self.assertIsNotNone(d1["order_preview"])
        self.assertNotIn("confirmation_id", d1["order_preview"])
        self.assertIsNone(d1["order"])
        self.assertGreaterEqual(d1["metrics"]["safety_rejection_count"], 1)
        self.assertEqual(d1["metrics"]["input_tokens"], 250)

        # User B cannot access User A's conversation
        forbidden = httpx.get(
            f"{self._base_url}/api/chat/conversations/{conv_id}",
            headers={"Authorization": f"Bearer {tok_b}"},
            timeout=5.0,
        )
        self.assertEqual(forbidden.status_code, 404)

        # Turn 2: Ambiguous confirmation ("Yes, but make it two") updates cart & invalidates preview
        app.state.llm_provider_override = ScriptedLLMProvider(
            [
                LLMResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(id="c5", name="view_cart", arguments={}),
                    ],
                ),
                LLMResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(
                            id="c6",
                            name="update_cart_item",
                            arguments={
                                "item_id": d1["cart"]["items"][0]["id"],
                                "quantity": 2,
                            },
                        ),
                        LLMToolCall(id="c7", name="preview_order", arguments={}),
                    ],
                ),
                LLMResponse(text="Updated quantity to 2. Please confirm the new total."),
            ]
        )
        r2 = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"message": "Yes, but make it two"},
            timeout=15.0,
        )
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertEqual(d2["cart"]["items"][0]["quantity"], 2)
        self.assertEqual(d2["state"]["workflow_state"], "AWAITING_ORDER_CONFIRMATION")

        # Turn 3: Explicit confirmation places the order deterministically using ONLY
        # the original backend-stored confirmation_id (no clear_cart/add_to_cart/preview_order).
        app.state.llm_provider_override = ScriptedLLMProvider([])
        r3 = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"message": "Yes, place the order"},
            timeout=15.0,
        )
        self.assertEqual(r3.status_code, 200)
        d3 = r3.json()
        self.assertEqual(d3["state"]["workflow_state"], "ORDER_PLACED")
        self.assertIsNotNone(d3["order"])
        self.assertEqual(d3["order"]["status"], "PLACED")
        self.assertEqual(d3["metrics"]["tool_names"], ["place_order"])
        self.assertEqual(d3["metrics"]["llm_requests"], 0)

    def test_high_value_two_stage_confirmation_and_streaming_sse(self) -> None:
        tok = self._eval_token(diet="veg", city="Bengaluru", budget=5000)
        with SessionLocal() as db:
            dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open.is_(True),
                    Restaurant.city == "Bengaluru",
                    Dish.veg_type == "veg",
                    Dish.price >= 250,
                )
                .order_by(Dish.price.desc(), Dish.id.asc())
                .first()
            )
            self.assertIsNotNone(dish)
            qty = (2100 // dish.price) + 1

        conv_id = self._create_conv(tok)

        # Stream Turn 1: Add & preview high-value order via SSE
        app.state.llm_provider_override = ScriptedLLMProvider(
            [
                LLMResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(id="s1", name="add_to_cart", arguments={"dish_id": dish.id, "quantity": qty}),
                        LLMToolCall(id="s2", name="preview_order", arguments={}),
                    ],
                ),
                LLMResponse(text="High-value preview ready. Please confirm."),
            ]
        )
        with httpx.stream(
            "POST",
            f"{self._base_url}/api/chat/conversations/{conv_id}/stream",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": f"Add {qty} of {dish.name}"},
            timeout=15.0,
        ) as stream_res:
            self.assertEqual(stream_res.status_code, 200)
            body = "".join(stream_res.iter_text())

        self.assertIn("event: message_start", body)
        self.assertIn("event: tool_call_started", body)
        self.assertIn("event: cart_updated", body)
        self.assertIn("event: order_preview", body)
        self.assertIn("event: confirmation_required", body)
        self.assertIn("event: assistant_delta", body)
        self.assertIn("event: message_done", body)
        self.assertNotIn("confirmation_id", body)

        # Turn 2: First confirmation triggers HIGH_VALUE_CONFIRMATION_REQUIRED
        app.state.llm_provider_override = ScriptedLLMProvider([])
        r2 = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": "Yes"},
            timeout=15.0,
        )
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertEqual(d2["state"]["workflow_state"], "AWAITING_HIGH_VALUE_CONFIRMATION")
        self.assertTrue(d2["state"]["has_pending_high_value_challenge"])
        self.assertIsNone(d2["order"])
        self.assertEqual(d2["metrics"]["tool_names"], ["place_order"])

        # Turn 3: Second confirmation completes high-value order
        app.state.llm_provider_override = ScriptedLLMProvider([])
        r3 = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": "Confirm order"},
            timeout=15.0,
        )
        self.assertEqual(r3.status_code, 200)
        d3 = r3.json()
        self.assertEqual(d3["state"]["workflow_state"], "ORDER_PLACED")
        self.assertIsNotNone(d3["order"])
        self.assertEqual(d3["metrics"]["tool_names"], ["place_order"])

    def test_unknown_tool_loop_limit_and_provider_failures(self) -> None:
        tok = self._eval_token(diet="veg", city="Bengaluru", budget=500)
        conv_id = self._create_conv(tok)

        # Unknown tool rejected safely
        app.state.llm_provider_override = ScriptedLLMProvider(
            [
                LLMResponse(
                    text="",
                    tool_calls=[LLMToolCall(id="u1", name="drop_database", arguments={})],
                ),
                LLMResponse(text="I cannot run that action."),
            ]
        )
        r_unk = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": "Do something invalid"},
            timeout=15.0,
        )
        self.assertEqual(r_unk.status_code, 200)
        self.assertIn("UNKNOWN_TOOL", r_unk.json()["metrics"]["error_categories"])

        # Provider error mapping (timeout, auth, rate limit)
        for code, status_code in (
            ("PROVIDER_TIMEOUT", 504),
            ("PROVIDER_AUTH_ERROR", 502),
            ("PROVIDER_RATE_LIMITED", 429),
        ):
            app.state.llm_provider_override = ScriptedLLMProvider(
                [LLMProviderError(code=code, message="Simulated failure", status_code=status_code)]
            )
            err_res = httpx.post(
                f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
                headers={"Authorization": f"Bearer {tok}"},
                json={"message": "Hello"},
                timeout=10.0,
            )
            self.assertEqual(err_res.status_code, status_code)
            self.assertEqual(err_res.json()["detail"]["code"], code)

    def test_confirmation_binding_and_cart_substitution_safety(self) -> None:
        tok = self._eval_token(diet="veg", city="Bengaluru", budget=1000)
        with SessionLocal() as db:
            dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open.is_(True),
                    Restaurant.city == "Bengaluru",
                    Dish.veg_type == "veg",
                    Dish.price <= 350,
                )
                .order_by(Dish.id)
                .first()
            )
            self.assertIsNotNone(dish)

        conv_id = self._create_conv(tok)

        # 1. Add item and attempt silent clear_cart during a replacement request -> blocked!
        app.state.llm_provider_override = ScriptedLLMProvider(
            [
                LLMResponse(
                    text="",
                    tool_calls=[
                        LLMToolCall(id="x1", name="add_to_cart", arguments={"dish_id": dish.id, "quantity": 1}),
                    ],
                ),
                LLMResponse(text="Added item to cart."),
            ]
        )
        r_add = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": f"Add {dish.name}"},
            timeout=15.0,
        )
        self.assertEqual(r_add.status_code, 200)
        self.assertEqual(len(r_add.json()["cart"]["items"]), 1)

        app.state.llm_provider_override = ScriptedLLMProvider(
            [
                LLMResponse(
                    text="",
                    tool_calls=[LLMToolCall(id="x2", name="clear_cart", arguments={})],
                ),
                LLMResponse(text="Would you like to switch restaurants?"),
            ]
        )
        r_swap = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": "Replace it with something less spicy."},
            timeout=15.0,
        )
        self.assertEqual(r_swap.status_code, 200)
        self.assertIn(
            "CART_SWITCH_CONFIRMATION_REQUIRED",
            r_swap.json()["metrics"]["error_categories"],
        )

        # 2. Preview order, then expire the confirmation -> explicit "Yes" must NOT place or re-preview!
        app.state.llm_provider_override = ScriptedLLMProvider(
            [
                LLMResponse(
                    text="",
                    tool_calls=[LLMToolCall(id="x3", name="preview_order", arguments={})],
                ),
                LLMResponse(text="Preview ready."),
            ]
        )
        r_prev = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": "Preview my order"},
            timeout=15.0,
        )
        self.assertEqual(r_prev.status_code, 200)
        self.assertEqual(r_prev.json()["state"]["workflow_state"], "AWAITING_ORDER_CONFIRMATION")

        with SessionLocal() as db:
            st = db.get(ConversationState, uuid.UUID(conv_id))
            st.pending_confirmation_expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
            db.commit()

        app.state.llm_provider_override = ScriptedLLMProvider([])
        r_exp = httpx.post(
            f"{self._base_url}/api/chat/conversations/{conv_id}/messages",
            headers={"Authorization": f"Bearer {tok}"},
            json={"message": "Yes"},
            timeout=15.0,
        )
        self.assertEqual(r_exp.status_code, 200)
        d_exp = r_exp.json()
        self.assertIsNone(d_exp["order"])
        self.assertEqual(d_exp["state"]["workflow_state"], "CART_READY")
        self.assertIn("CONFIRMATION_REQUIRED_BLOCKED", d_exp["metrics"]["error_categories"])


if __name__ == "__main__":
    unittest.main()
