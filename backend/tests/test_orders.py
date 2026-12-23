import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.core.exceptions import CommerceError
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import (
    Cart,
    Dish,
    Order,
    OrderConfirmation,
    OrderStatusHistory,
    User,
    UserProfile,
)
from app.services import orders as order_service
from app.services.order_simulator import reconcile_order_status


class OrdersAndConfirmationTests(unittest.TestCase):
    """Comprehensive isolated tests for Phase 6 preview, confirmation, placement, simulator, and cancel."""

    def setUp(self) -> None:
        self.client = TestClient(app)
        self._created_user_ids: list[uuid.UUID] = []

    def tearDown(self) -> None:
        if self._created_user_ids:
            with SessionLocal() as session:
                # Delete orders first because Order.cart_id has RESTRICT FK to Cart
                session.execute(
                    delete(Order).where(Order.user_id.in_(self._created_user_ids))
                )
                session.execute(
                    delete(OrderConfirmation).where(
                        OrderConfirmation.user_id.in_(self._created_user_ids)
                    )
                )
                session.execute(
                    delete(User).where(User.id.in_(self._created_user_ids))
                )
                session.commit()

    def _eval_user(
        self,
        *,
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int | None = None,
    ) -> tuple[dict[str, str], uuid.UUID]:
        payload: dict = {"diet": diet, "allergens": allergens or [], "city": city}
        if budget is not None:
            payload["budget"] = budget
        res = self.client.post("/api/eval/token", json=payload)
        self.assertEqual(res.status_code, 200)
        token = res.json()["token"]
        uid = uuid.UUID(decode_access_token(token)["sub"])
        self._created_user_ids.append(uid)
        return {"Authorization": f"Bearer {token}"}, uid

    def test_preview_empty_cart_and_successful_preview_no_order_created(self) -> None:
        headers, uid = self._eval_user(diet="veg", city="Bengaluru")

        empty = self.client.post("/api/orders/preview", headers=headers)
        self.assertEqual(empty.status_code, 422)
        self.assertEqual(empty.json()["error"]["code"], "EMPTY_CART")

        self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2}
        )

        p1 = self.client.post("/api/orders/preview", headers=headers)
        p2 = self.client.post("/api/orders/preview", headers=headers)
        self.assertEqual(p1.status_code, 200)
        self.assertEqual(p2.status_code, 200)
        b1 = p1.json()
        self.assertEqual(b1["total_amount"], 686)  # 343 * 2
        self.assertFalse(b1["high_value_confirmation_required"])
        self.assertTrue(b1["confirmation_required"])
        self.assertNotEqual(b1["confirmation_id"], p2.json()["confirmation_id"])

        with SessionLocal() as session:
            order_count = session.scalar(
                select(func.count()).select_from(Order).where(Order.user_id == uid)
            )
            self.assertEqual(order_count, 0)

    def test_confirmation_validation_failures(self) -> None:
        headers, uid = self._eval_user(diet="veg", city="Bengaluru", budget=1500)
        other_headers, _ = self._eval_user(diet="veg", city="Bengaluru")

        # Missing / invalid confirmation ID
        self.assertEqual(
            self.client.post("/api/orders/place", headers=headers, json={}).status_code,
            422,
        )
        bad = self.client.post(
            "/api/orders/place", headers=headers, json={"confirmation_id": "bogus-id"}
        )
        self.assertEqual(bad.status_code, 422)
        self.assertEqual(bad.json()["error"]["code"], "CONFIRMATION_INVALID")

        # Add D0001 and preview
        cart = self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        ).json()
        item_id = cart["items"][0]["id"]
        conf_id = self.client.post("/api/orders/preview", headers=headers).json()[
            "confirmation_id"
        ]

        # Another user cannot use this confirmation
        other_try = self.client.post(
            "/api/orders/place",
            headers=other_headers,
            json={"confirmation_id": conf_id},
        )
        self.assertEqual(other_try.json()["error"]["code"], "CONFIRMATION_INVALID")

        # Modify quantity -> previous confirmation rejected
        self.client.patch(
            f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 2}
        )
        after_qty = self.client.post(
            "/api/orders/place", headers=headers, json={"confirmation_id": conf_id}
        )
        self.assertEqual(after_qty.status_code, 409)
        self.assertEqual(after_qty.json()["error"]["code"], "CART_CHANGED")

        # Clear cart -> previous confirmation rejected
        conf2 = self.client.post("/api/orders/preview", headers=headers).json()[
            "confirmation_id"
        ]
        self.client.delete("/api/cart/items", headers=headers)
        after_clear = self.client.post(
            "/api/orders/place", headers=headers, json={"confirmation_id": conf2}
        )
        self.assertEqual(after_clear.status_code, 409)
        self.assertEqual(after_clear.json()["error"]["code"], "CART_CHANGED")

        # Profile diet changed after preview -> CONFIRMATION_INVALIDATED
        self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        )
        conf3 = self.client.post("/api/orders/preview", headers=headers).json()[
            "confirmation_id"
        ]
        self.client.patch("/api/profile", headers=headers, json={"diet": "jain"})
        after_diet = self.client.post(
            "/api/orders/place", headers=headers, json={"confirmation_id": conf3}
        )
        self.assertEqual(after_diet.status_code, 422)
        self.assertEqual(after_diet.json()["error"]["code"], "DIET_VIOLATION")

        # Expired confirmation via injectable clock
        self.client.patch("/api/profile", headers=headers, json={"diet": "veg"})
        with SessionLocal() as session:
            user = session.get(User, uid)
            profile = session.query(UserProfile).filter_by(user_id=uid).one()
            t0 = datetime.now(timezone.utc)
            prev = order_service.preview_order(session, user, profile, now=t0)
            with self.assertRaises(CommerceError) as ctx:
                order_service.place_order(
                    session,
                    user,
                    profile,
                    prev.confirmation_id,
                    now=t0 + timedelta(minutes=10),
                )
            self.assertEqual(ctx.exception.code, "CONFIRMATION_EXPIRED")

    def test_place_order_snapshots_replay_and_concurrency(self) -> None:
        headers, uid = self._eval_user(diet="veg", city="Bengaluru")
        self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2}
        )
        conf_id = self.client.post("/api/orders/preview", headers=headers).json()[
            "confirmation_id"
        ]

        # Concurrent placement: exactly 1 succeeds, others get CONFIRMATION_USED
        def _try_place(_idx: int) -> tuple[int, str | None]:
            r = self.client.post(
                "/api/orders/place",
                headers=headers,
                json={"confirmation_id": conf_id},
            )
            code = r.json().get("error", {}).get("code") if r.status_code != 200 else None
            return r.status_code, code

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(_try_place, range(4)))

        statuses = [s for s, _ in results]
        self.assertEqual(statuses.count(200), 1)
        self.assertEqual(statuses.count(409), 3)

        # Cart is now empty & new active cart ready
        new_cart = self.client.get("/api/cart", headers=headers).json()
        self.assertEqual(new_cart["items"], [])

        with SessionLocal() as session:
            orders = session.scalars(select(Order).where(Order.user_id == uid)).all()
            self.assertEqual(len(orders), 1)
            self.assertEqual(orders[0].status, "PLACED")
            self.assertEqual(orders[0].total_amount, 686)

    def test_high_value_order_threshold_and_two_stage_acknowledgment(self) -> None:
        headers, _ = self._eval_user(diet="veg", city="Bengaluru", budget=5000)

        # D0001 is 343 -> qty 6 = 2058 (> 2000)
        self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 6}
        )
        prev = self.client.post("/api/orders/preview", headers=headers).json()
        self.assertTrue(prev["high_value_confirmation_required"])
        conf_id = prev["confirmation_id"]

        # First attempt without acknowledgment -> HIGH_VALUE_CONFIRMATION_REQUIRED
        stage1 = self.client.post(
            "/api/orders/place", headers=headers, json={"confirmation_id": conf_id}
        )
        self.assertEqual(stage1.status_code, 409)
        err = stage1.json()["error"]
        self.assertEqual(err["code"], "HIGH_VALUE_CONFIRMATION_REQUIRED")
        challenge = err["details"]["high_value_acknowledgment"]

        # Invalid acknowledgment rejected
        bad_ack = self.client.post(
            "/api/orders/place",
            headers=headers,
            json={
                "confirmation_id": conf_id,
                "high_value_acknowledgment": "wrong-challenge",
            },
        )
        self.assertEqual(bad_ack.status_code, 422)
        self.assertEqual(
            bad_ack.json()["error"]["code"], "HIGH_VALUE_CONFIRMATION_INVALID"
        )

        # Valid acknowledgment succeeds
        ok = self.client.post(
            "/api/orders/place",
            headers=headers,
            json={
                "confirmation_id": conf_id,
                "high_value_acknowledgment": challenge,
            },
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["total_amount"], 2058)
        self.assertEqual(ok.json()["status"], "PLACED")

    def test_simulator_lifecycle_restart_reconciliation_and_cancellation(self) -> None:
        headers, uid = self._eval_user(diet="veg", city="Bengaluru")
        other_headers, _ = self._eval_user(diet="veg", city="Bengaluru")

        self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        )
        conf_id = self.client.post("/api/orders/preview", headers=headers).json()[
            "confirmation_id"
        ]
        placed = self.client.post(
            "/api/orders/place", headers=headers, json={"confirmation_id": conf_id}
        ).json()
        order_id = uuid.UUID(placed["id"])

        # Isolation: other user cannot track or cancel
        self.assertEqual(
            self.client.get(
                f"/api/orders/{order_id}/track", headers=other_headers
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/api/orders/{order_id}/cancel", headers=other_headers
            ).status_code,
            404,
        )

        # Simulate restart catch-up from PLACED -> OUT_FOR_DELIVERY (3 * 5s = +15s)
        with SessionLocal() as session:
            order = session.get(Order, order_id)
            t_15 = order.placed_at + timedelta(seconds=15)
            reconcile_order_status(session, order, now=t_15, step_seconds=5)
            session.commit()
            session.refresh(order)
            self.assertEqual(order.status, "OUT_FOR_DELIVERY")
            hist = session.scalars(
                select(OrderStatusHistory)
                .where(OrderStatusHistory.order_id == order_id)
                .order_by(OrderStatusHistory.recorded_at.asc())
            ).all()
            self.assertEqual(
                [h.status for h in hist],
                ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"],
            )

            # Cannot cancel in OUT_FOR_DELIVERY
            user = session.get(User, uid)
            with self.assertRaises(CommerceError) as ctx:
                order_service.cancel_order(session, user, order_id, now=t_15)
            self.assertEqual(ctx.exception.code, "ORDER_NOT_CANCELLABLE")

            # Advance to DELIVERED (+20s) and verify terminal state
            t_25 = order.placed_at + timedelta(seconds=25)
            reconcile_order_status(session, order, now=t_25, step_seconds=5)
            session.commit()
            session.refresh(order)
            self.assertEqual(order.status, "DELIVERED")

        # Second order: test cancellation in PLACED state & verify it never advances
        self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        )
        conf2 = self.client.post("/api/orders/preview", headers=headers).json()[
            "confirmation_id"
        ]
        placed2 = self.client.post(
            "/api/orders/place", headers=headers, json={"confirmation_id": conf2}
        ).json()
        oid2 = placed2["id"]

        cancel_res = self.client.post(
            f"/api/orders/{oid2}/cancel",
            headers=headers,
            json={"reason": "Changed my mind"},
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.json()["order"]["status"], "CANCELLED")
        self.assertFalse(cancel_res.json()["order"]["cancellable"])

        # Repeated cancellation returns ORDER_ALREADY_CANCELLED
        again = self.client.post(f"/api/orders/{oid2}/cancel", headers=headers)
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["error"]["code"], "ORDER_ALREADY_CANCELLED")

        # Simulator never advances CANCELLED order
        with SessionLocal() as session:
            o2 = session.get(Order, uuid.UUID(oid2))
            reconcile_order_status(
                session,
                o2,
                now=o2.placed_at + timedelta(seconds=60),
                step_seconds=5,
            )
            session.commit()
            session.refresh(o2)
            self.assertEqual(o2.status, "CANCELLED")

        # Order history list & latest
        hist_list = self.client.get("/api/orders", headers=headers).json()
        self.assertEqual(hist_list["total"], 2)
        latest = self.client.get("/api/orders/latest", headers=headers).json()
        self.assertEqual(latest["id"], oid2)

    def test_order_tracking_sse_stream_and_ownership(self) -> None:
        headers_a, _ = self._eval_user(diet="veg", city="Bengaluru", budget=2000)
        headers_b, _ = self._eval_user(diet="veg", city="Bengaluru", budget=2000)
        dish_id = "D0001"

        self.client.post(
            "/api/cart/items",
            headers=headers_a,
            json={"dish_id": dish_id, "quantity": 1},
        )
        conf_id = self.client.post(
            "/api/orders/preview", headers=headers_a
        ).json()["confirmation_id"]
        order_id = self.client.post(
            "/api/orders/place",
            headers=headers_a,
            json={"confirmation_id": conf_id},
        ).json()["id"]

        # Another user cannot stream this order
        forbidden = self.client.get(
            f"/api/orders/{order_id}/stream", headers=headers_b
        )
        self.assertEqual(forbidden.status_code, 404)

        # Cancel order so stream emits terminal order_status + stream_end and closes cleanly
        self.client.post(f"/api/orders/{order_id}/cancel", headers=headers_a)
        with self.client.stream(
            "GET", f"/api/orders/{order_id}/stream", headers=headers_a
        ) as stream_res:
            self.assertEqual(stream_res.status_code, 200)
            body = "".join(stream_res.iter_text())
        self.assertIn("event: order_status", body)
        self.assertIn("event: stream_end", body)
        self.assertIn('"status":"CANCELLED"', body)


if __name__ == "__main__":
    unittest.main()
