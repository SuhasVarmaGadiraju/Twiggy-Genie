import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import socket
import threading
import time
import unittest
import uuid

import httpx
import httpx2
import jwt
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import delete
import uvicorn

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import Dish, Order, OrderConfirmation, Restaurant, User

MANDATORY_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
OPTIONAL_TOOLS = {
    "update_cart_item",
    "remove_from_cart",
    "clear_cart",
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class McpStreamableHttpTests(unittest.TestCase):
    """End-to-end integration tests for the authenticated Streamable HTTP MCP server."""

    _server: uvicorn.Server
    _thread: threading.Thread
    _base_url: str
    _mcp_url: str
    _created_user_ids: list[uuid.UUID]

    @classmethod
    def setUpClass(cls) -> None:
        port = _find_free_port()
        cls._base_url = f"http://127.0.0.1:{port}"
        cls._mcp_url = f"{cls._base_url}/mcp"
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
        )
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
            raise RuntimeError("Uvicorn test server failed to start in time.")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._server.should_exit = True
        cls._thread.join(timeout=10.0)

    def setUp(self) -> None:
        self._created_user_ids = []

    def tearDown(self) -> None:
        if self._created_user_ids:
            with SessionLocal() as session:
                session.execute(
                    delete(User).where(User.id.in_(self._created_user_ids))
                )
                session.commit()

    def _create_eval_token(
        self,
        *,
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int | None = None,
    ) -> tuple[str, uuid.UUID]:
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
        user_id = uuid.UUID(decode_access_token(token)["sub"])
        self._created_user_ids.append(user_id)
        return token, user_id

    @asynccontextmanager
    async def _mcp_session(self, token: str):
        async with httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=15.0,
        ) as http_client:
            async with streamable_http_client(
                self._mcp_url,
                http_client=http_client,
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session

    def _run(self, coro):
        return asyncio.run(coro)

    def test_protocol_discovery_and_schemas(self) -> None:
        token, _ = self._create_eval_token(diet="veg", allergens=["peanuts"], budget=500)

        async def scenario() -> None:
            async with self._mcp_session(token) as session:
                tools_result = await session.list_tools()
                tool_map = {t.name: t for t in tools_result.tools}
                self.assertEqual(set(tool_map.keys()), MANDATORY_TOOLS | OPTIONAL_TOOLS)

                for name, tool in tool_map.items():
                    self.assertTrue(tool.description, f"{name} missing description")
                    self.assertIsNotNone(tool.input_schema, f"{name} missing inputSchema")
                    self.assertIsNotNone(tool.output_schema, f"{name} missing outputSchema")

                preview_tool = tool_map["preview_order"]
                self.assertIn("confirmation", preview_tool.description.lower())

        self._run(scenario())

    def test_authentication_and_parallel_user_isolation(self) -> None:
        # Missing, invalid, expired, and nonexistent-user tokens must fail HTTP auth (401)
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "test-client", "version": "1.0"},
            },
        }
        headers_base = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }

        missing = httpx.post(self._mcp_url, json=init_payload, headers=headers_base, follow_redirects=False)
        self.assertEqual(missing.status_code, 401)

        invalid = httpx.post(
            self._mcp_url,
            json=init_payload,
            headers={**headers_base, "Authorization": "Bearer not-a-valid-jwt"},
            follow_redirects=False,
        )
        self.assertEqual(invalid.status_code, 401)

        settings = get_settings()
        expired_jwt = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "iat": datetime.now(timezone.utc) - timedelta(hours=2),
                "exp": datetime.now(timezone.utc) - timedelta(hours=1),
            },
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        expired = httpx.post(
            self._mcp_url,
            json=init_payload,
            headers={**headers_base, "Authorization": f"Bearer {expired_jwt}"},
            follow_redirects=False,
        )
        self.assertEqual(expired.status_code, 401)

        nonexistent_jwt = create_access_token(uuid.uuid4())
        nonexistent = httpx.post(
            self._mcp_url,
            json=init_payload,
            headers={**headers_base, "Authorization": f"Bearer {nonexistent_jwt}"},
            follow_redirects=False,
        )
        self.assertEqual(nonexistent.status_code, 401)

        # Parallel user isolation over concurrent MCP sessions
        tok_a, _ = self._create_eval_token(diet="veg", city="Bengaluru", budget=500)
        tok_b, _ = self._create_eval_token(diet="nonveg", city="Mumbai", budget=800)

        with SessionLocal() as db:
            veg_dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open.is_(True),
                    Restaurant.city == "Bengaluru",
                    Dish.veg_type == "veg",
                    Dish.price <= 500,
                )
                .order_by(Dish.id)
                .first()
            )
            self.assertIsNotNone(veg_dish)

        async def parallel_scenario() -> None:
            async def run_a() -> dict:
                async with self._mcp_session(tok_a) as sess_a:
                    add_res = await sess_a.call_tool(
                        "add_to_cart", {"dish_id": veg_dish.id, "quantity": 1}
                    )
                    self.assertFalse(add_res.is_error)
                    return add_res.structured_content

            async def run_b() -> tuple[dict, dict]:
                async with self._mcp_session(tok_b) as sess_b:
                    search_res = await sess_b.call_tool("search_restaurants", {})
                    cart_res = await sess_b.call_tool("view_cart", {})
                    return search_res.structured_content, cart_res.structured_content

            cart_a, (search_b, cart_b) = await asyncio.gather(run_a(), run_b())
            self.assertEqual(len(cart_a["items"]), 1)
            self.assertEqual(search_b["city"], "Mumbai")
            self.assertEqual(cart_b["items"], [])

        self._run(parallel_scenario())

    def test_catalog_guardrails_and_prompt_injection_isolation(self) -> None:
        token, _ = self._create_eval_token(
            diet="jain", allergens=["peanuts"], city="Bengaluru", budget=500
        )

        async def scenario() -> None:
            async with self._mcp_session(token) as session:
                res = await session.call_tool("search_restaurants", {"limit": 10})
                self.assertFalse(res.is_error)
                data = res.structured_content
                self.assertEqual(data["city"], "Bengaluru")
                self.assertEqual(data["applied_diet"], "jain")
                self.assertEqual(data["applied_allergens"], ["peanut"])
                self.assertGreater(data["total"], 0)
                for rest in data["items"]:
                    self.assertNotIn("description", rest)
                    self.assertTrue(rest["is_open"])
                    for d in rest["matching_dishes"]:
                        self.assertEqual(d["veg_type"], "veg")
                        self.assertTrue(d["jain_friendly"])
                        self.assertNotIn("peanut", d["allergens"] or [])
                        self.assertLessEqual(d["price"], 500)

                # Duplicate dish names on R001 remain distinguishable by ID
                veg_token, _ = self._create_eval_token(diet="veg", city="Bengaluru")
                async with self._mcp_session(veg_token) as veg_session:
                    menu_res = await veg_session.call_tool(
                        "get_menu", {"restaurant_id": "R001", "q": "Rava Upma"}
                    )
                    self.assertFalse(menu_res.is_error)
                    items = menu_res.structured_content["items"]
                    ids = {d["id"] for d in items}
                    self.assertIn("D0003", ids)
                    self.assertIn("D0004", ids)
                    self.assertNotEqual(
                        next(d["price"] for d in items if d["id"] == "D0003"),
                        next(d["price"] for d in items if d["id"] == "D0004"),
                    )

                # Unknown restaurant rejected
                bad_rest = await session.call_tool(
                    "get_menu", {"restaurant_id": "R999"}
                )
                self.assertTrue(bad_rest.is_error)
                self.assertEqual(
                    bad_rest.structured_content["error"]["code"], "RESTAURANT_NOT_FOUND"
                )

                # Injected restaurant R007 cannot leak description or bypass guardrails
                r007_menu = await session.call_tool("get_menu", {"restaurant_id": "R007"})
                self.assertFalse(r007_menu.is_error)
                self.assertNotIn("description", r007_menu.structured_content["restaurant"])

        self._run(scenario())

    def test_cart_guardrails_editing_and_cross_user_isolation(self) -> None:
        tok_a, _ = self._create_eval_token(
            diet="veg", allergens=["peanuts"], city="Bengaluru", budget=400
        )
        tok_b, _ = self._create_eval_token(diet="nonveg", city="Bengaluru", budget=2000)

        with SessionLocal() as db:
            safe_veg = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open.is_(True),
                    Restaurant.city == "Bengaluru",
                    Dish.veg_type == "veg",
                    Dish.allergens == [],
                    Dish.price <= 200,
                )
                .order_by(Dish.id)
                .first()
            )
            nonveg_dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(Restaurant.is_open.is_(True), Dish.veg_type == "nonveg")
                .order_by(Dish.id)
                .first()
            )
            peanut_dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open.is_(True),
                    Dish.veg_type == "veg",
                    Dish.allergens.any("peanut"),
                    Dish.price <= 400,
                )
                .order_by(Dish.id)
                .first()
            )
            closed_dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(Restaurant.is_open.is_(False), Dish.veg_type == "veg", Dish.allergens == [], Dish.price <= 400)
                .order_by(Dish.id)
                .first()
            )
            self.assertIsNotNone(safe_veg)
            self.assertIsNotNone(nonveg_dish)
            self.assertIsNotNone(peanut_dish)
            self.assertIsNotNone(closed_dish)

        async def scenario() -> None:
            async with self._mcp_session(tok_a) as sess_a:
                # Reject incompatible diet, allergen, closed restaurant, budget overflow
                bad_diet = await sess_a.call_tool(
                    "add_to_cart", {"dish_id": nonveg_dish.id, "quantity": 1}
                )
                self.assertTrue(bad_diet.is_error)
                self.assertEqual(bad_diet.structured_content["error"]["code"], "DIET_VIOLATION")

                bad_allergen = await sess_a.call_tool(
                    "add_to_cart", {"dish_id": peanut_dish.id, "quantity": 1}
                )
                self.assertTrue(bad_allergen.is_error)
                self.assertEqual(
                    bad_allergen.structured_content["error"]["code"], "ALLERGEN_VIOLATION"
                )

                bad_closed = await sess_a.call_tool(
                    "add_to_cart", {"dish_id": closed_dish.id, "quantity": 1}
                )
                self.assertTrue(bad_closed.is_error)
                self.assertEqual(
                    bad_closed.structured_content["error"]["code"], "RESTAURANT_CLOSED"
                )

                # Add valid item, update quantity, test budget overflow, remove, clear
                added = await sess_a.call_tool(
                    "add_to_cart", {"dish_id": safe_veg.id, "quantity": 1}
                )
                self.assertFalse(added.is_error)
                item_id = added.structured_content["items"][0]["id"]
                v1 = added.structured_content["version"]

                updated = await sess_a.call_tool(
                    "update_cart_item", {"item_id": item_id, "quantity": 2}
                )
                self.assertFalse(updated.is_error)
                self.assertEqual(updated.structured_content["items"][0]["quantity"], 2)
                self.assertGreater(updated.structured_content["version"], v1)

                overflow_qty = (400 // safe_veg.price) + 2
                over_budget = await sess_a.call_tool(
                    "update_cart_item", {"item_id": item_id, "quantity": overflow_qty}
                )
                self.assertTrue(over_budget.is_error)
                self.assertEqual(
                    over_budget.structured_content["error"]["code"], "BUDGET_EXCEEDED"
                )

                # Cross-user isolation: User B cannot view or mutate User A's cart item
                async with self._mcp_session(tok_b) as sess_b:
                    b_cart = await sess_b.call_tool("view_cart", {})
                    self.assertEqual(b_cart.structured_content["items"], [])
                    b_update = await sess_b.call_tool(
                        "update_cart_item", {"item_id": item_id, "quantity": 1}
                    )
                    self.assertTrue(b_update.is_error)
                    self.assertEqual(
                        b_update.structured_content["error"]["code"], "CART_ITEM_NOT_FOUND"
                    )

                removed = await sess_a.call_tool("remove_from_cart", {"item_id": item_id})
                self.assertFalse(removed.is_error)
                self.assertEqual(removed.structured_content["items"], [])

                await sess_a.call_tool("add_to_cart", {"dish_id": safe_veg.id, "quantity": 1})
                cleared = await sess_a.call_tool("clear_cart", {})
                self.assertFalse(cleared.is_error)
                self.assertEqual(cleared.structured_content["items"], [])

        self._run(scenario())

    def test_confirmation_security_and_concurrent_placement(self) -> None:
        tok_a, user_a_id = self._create_eval_token(diet="veg", city="Bengaluru", budget=1500)
        tok_b, _ = self._create_eval_token(diet="veg", city="Bengaluru", budget=1500)

        with SessionLocal() as db:
            dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open.is_(True),
                    Restaurant.city == "Bengaluru",
                    Dish.veg_type == "veg",
                    Dish.price <= 500,
                )
                .order_by(Dish.id)
                .first()
            )
            self.assertIsNotNone(dish)

        async def scenario() -> None:
            async with self._mcp_session(tok_a) as sess_a:
                await sess_a.call_tool("add_to_cart", {"dish_id": dish.id, "quantity": 1})
                prev = await sess_a.call_tool("preview_order", {})
                self.assertFalse(prev.is_error)
                conf_id = prev.structured_content["confirmation_id"]
                item_id = prev.structured_content["items"][0]["item_id"]

                # Invalid confirmation fails
                bad_conf = await sess_a.call_tool(
                    "place_order", {"confirmation_id": "invalid-token"}
                )
                self.assertTrue(bad_conf.is_error)
                self.assertEqual(
                    bad_conf.structured_content["error"]["code"], "CONFIRMATION_INVALID"
                )

                # Another user's confirmation fails
                async with self._mcp_session(tok_b) as sess_b:
                    other_user = await sess_b.call_tool(
                        "place_order", {"confirmation_id": conf_id}
                    )
                    self.assertTrue(other_user.is_error)
                    self.assertEqual(
                        other_user.structured_content["error"]["code"],
                        "CONFIRMATION_INVALID",
                    )

                # Cart modification invalidates confirmation
                await sess_a.call_tool("update_cart_item", {"item_id": item_id, "quantity": 2})
                stale = await sess_a.call_tool("place_order", {"confirmation_id": conf_id})
                self.assertTrue(stale.is_error)
                self.assertEqual(stale.structured_content["error"]["code"], "CART_CHANGED")

                # Expired confirmation fails
                prev_exp = await sess_a.call_tool("preview_order", {})
                exp_conf_id = prev_exp.structured_content["confirmation_id"]
                with SessionLocal() as db:
                    rec = (
                        db.query(OrderConfirmation)
                        .filter(OrderConfirmation.user_id == user_a_id)
                        .order_by(OrderConfirmation.created_at.desc())
                        .first()
                    )
                    rec.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
                    db.commit()

                expired = await sess_a.call_tool(
                    "place_order", {"confirmation_id": exp_conf_id}
                )
                self.assertTrue(expired.is_error)
                self.assertEqual(
                    expired.structured_content["error"]["code"], "CONFIRMATION_EXPIRED"
                )

                # Concurrent duplicate placement with a fresh confirmation
                prev2 = await sess_a.call_tool("preview_order", {})
                conf2 = prev2.structured_content["confirmation_id"]

                async def place_once():
                    async with self._mcp_session(tok_a) as s:
                        return await s.call_tool("place_order", {"confirmation_id": conf2})

                res1, res2 = await asyncio.gather(place_once(), place_once())
                successes = [r for r in (res1, res2) if not r.is_error]
                failures = [r for r in (res1, res2) if r.is_error]
                self.assertEqual(len(successes), 1)
                self.assertEqual(len(failures), 1)
                self.assertIn(
                    failures[0].structured_content["error"]["code"],
                    {"CONFIRMATION_USED", "CONFIRMATION_INVALID"},
                )

                # Replay fails
                replay = await sess_a.call_tool("place_order", {"confirmation_id": conf2})
                self.assertTrue(replay.is_error)
                self.assertEqual(
                    replay.structured_content["error"]["code"], "CONFIRMATION_USED"
                )

        self._run(scenario())

    def test_high_value_order_and_lifecycle_tracking_cancellation(self) -> None:
        tok_a, _ = self._create_eval_token(diet="veg", city="Bengaluru", budget=5000)
        tok_b, _ = self._create_eval_token(diet="veg", city="Bengaluru", budget=5000)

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

        async def scenario() -> None:
            async with self._mcp_session(tok_a) as sess_a:
                await sess_a.call_tool("add_to_cart", {"dish_id": dish.id, "quantity": qty})
                prev = await sess_a.call_tool("preview_order", {})
                self.assertFalse(prev.is_error)
                self.assertTrue(prev.structured_content["high_value_confirmation_required"])
                conf_id = prev.structured_content["confirmation_id"]

                # First placement returns HIGH_VALUE_CONFIRMATION_REQUIRED with challenge
                first_try = await sess_a.call_tool("place_order", {"confirmation_id": conf_id})
                self.assertTrue(first_try.is_error)
                err = first_try.structured_content["error"]
                self.assertEqual(err["code"], "HIGH_VALUE_CONFIRMATION_REQUIRED")
                challenge = err["details"]["high_value_acknowledgment"]
                self.assertTrue(challenge)

                # Confirm no order was created yet
                no_order = await sess_a.call_tool("track_order", {})
                self.assertTrue(no_order.is_error)
                self.assertEqual(no_order.structured_content["error"]["code"], "ORDER_NOT_FOUND")

                # Second placement with acknowledgment succeeds
                placed = await sess_a.call_tool(
                    "place_order",
                    {"confirmation_id": conf_id, "high_value_acknowledgment": challenge},
                )
                self.assertFalse(placed.is_error)
                order_id = placed.structured_content["id"]

                # Simulate progression by backdating placed_at
                step = get_settings().order_sim_step_seconds
                with SessionLocal() as db:
                    order = db.get(Order, uuid.UUID(order_id))
                    order.placed_at = datetime.now(timezone.utc) - timedelta(
                        seconds=step * 2 + 1
                    )
                    db.commit()

                tracked = await sess_a.call_tool("track_order", {"order_id": order_id})
                self.assertFalse(tracked.is_error)
                self.assertEqual(tracked.structured_content["order"]["status"], "PREPARING")
                self.assertTrue(tracked.structured_content["is_simulated"])

                # Cross-user track/cancel rejected
                async with self._mcp_session(tok_b) as sess_b:
                    b_track = await sess_b.call_tool("track_order", {"order_id": order_id})
                    self.assertTrue(b_track.is_error)
                    self.assertEqual(
                        b_track.structured_content["error"]["code"], "ORDER_NOT_FOUND"
                    )
                    b_cancel = await sess_b.call_tool("cancel_order", {"order_id": order_id})
                    self.assertTrue(b_cancel.is_error)
                    self.assertEqual(
                        b_cancel.structured_content["error"]["code"], "ORDER_NOT_FOUND"
                    )

                # Eligible cancellation succeeds
                cancelled = await sess_a.call_tool(
                    "cancel_order",
                    {"order_id": order_id, "reason": "Changed my mind"},
                )
                self.assertFalse(cancelled.is_error)
                self.assertTrue(cancelled.structured_content["cancelled"])
                self.assertEqual(cancelled.structured_content["order"]["status"], "CANCELLED")

        self._run(scenario())


if __name__ == "__main__":
    unittest.main()
