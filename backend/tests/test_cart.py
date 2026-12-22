import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import Dish, Restaurant, User


class CartAndBudgetTests(unittest.TestCase):
    """Tests for persistent cart, versioning, isolation, budget guardrails, and concurrency."""

    def setUp(self) -> None:
        self.client = TestClient(app)
        self._created_user_ids: list[uuid.UUID] = []

    def tearDown(self) -> None:
        if self._created_user_ids:
            with SessionLocal() as session:
                session.execute(
                    delete(User).where(User.id.in_(self._created_user_ids))
                )
                session.commit()

    def _eval_headers(
        self,
        *,
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
        budget: int | None = None,
    ) -> dict[str, str]:
        payload: dict = {
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
        }
        if budget is not None:
            payload["budget"] = budget
        res = self.client.post("/api/eval/token", json=payload)
        self.assertEqual(res.status_code, 200)
        token = res.json()["token"]
        self._created_user_ids.append(uuid.UUID(decode_access_token(token)["sub"]))
        return {"Authorization": f"Bearer {token}"}

    def test_cart_lifecycle_versioning_and_totals(self) -> None:
        headers = self._eval_headers(diet="veg", city="Bengaluru")

        # Empty cart
        empty = self.client.get("/api/cart", headers=headers)
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json()["items"], [])
        self.assertEqual(empty.json()["total_amount"], 0)
        self.assertEqual(empty.json()["version"], 1)

        # Add D0001 (Mysore Masala Dosa at R001, veg, price=343)
        add1 = self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        )
        self.assertEqual(add1.status_code, 200)
        b1 = add1.json()
        self.assertEqual(b1["version"], 2)
        self.assertEqual(len(b1["items"]), 1)
        self.assertEqual(b1["items"][0]["quantity"], 1)
        self.assertEqual(b1["total_amount"], b1["items"][0]["unit_price"])
        item_id = b1["items"][0]["id"]

        # Repeated addition increments quantity (1 + 1 = 2)
        add2 = self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        )
        self.assertEqual(add2.status_code, 200)
        self.assertEqual(add2.json()["items"][0]["quantity"], 2)
        self.assertEqual(add2.json()["version"], 3)

        # Set quantity ("make it three")
        patch = self.client.patch(
            f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 3}
        )
        self.assertEqual(patch.status_code, 200)
        self.assertEqual(patch.json()["items"][0]["quantity"], 3)
        self.assertEqual(patch.json()["version"], 4)

        # Remove item
        rem = self.client.delete(f"/api/cart/items/{item_id}", headers=headers)
        self.assertEqual(rem.status_code, 200)
        self.assertEqual(rem.json()["items"], [])
        self.assertEqual(rem.json()["total_amount"], 0)
        self.assertEqual(rem.json()["version"], 5)

        # Add and clear cart
        self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2}
        )
        clr = self.client.delete("/api/cart/items", headers=headers)
        self.assertEqual(clr.status_code, 200)
        self.assertEqual(clr.json()["items"], [])
        self.assertIsNone(clr.json()["restaurant"])

    def test_closed_restaurant_mixed_restaurant_and_invalid_quantities(self) -> None:
        headers = self._eval_headers(diet="nonveg", city="Bengaluru")

        # R013 is closed (is_open=False)
        with SessionLocal() as session:
            closed_dish = session.query(Dish).filter_by(restaurant_id="R013").first()
            r002_dish = session.query(Dish).filter_by(restaurant_id="R002").first()

        closed_res = self.client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": closed_dish.id, "quantity": 1},
        )
        self.assertEqual(closed_res.status_code, 409)
        self.assertEqual(closed_res.json()["error"]["code"], "RESTAURANT_CLOSED")

        # Invalid quantities
        for bad_qty in (0, -2, 999):
            q_res = self.client.post(
                "/api/cart/items",
                headers=headers,
                json={"dish_id": "D0001", "quantity": bad_qty},
            )
            self.assertEqual(q_res.status_code, 422)
            self.assertEqual(q_res.json()["error"]["code"], "INVALID_QUANTITY")

        # Mixed-restaurant conflict
        self.assertEqual(
            self.client.post(
                "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
            ).status_code,
            200,
        )
        conflict = self.client.post(
            "/api/cart/items",
            headers=headers,
            json={"dish_id": r002_dish.id, "quantity": 1},
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["error"]["code"], "CART_RESTAURANT_CONFLICT")

    def test_cross_user_cart_isolation(self) -> None:
        h1 = self._eval_headers(diet="veg", city="Bengaluru")
        h2 = self._eval_headers(diet="veg", city="Bengaluru")

        c1 = self.client.post(
            "/api/cart/items", headers=h1, json={"dish_id": "D0001", "quantity": 1}
        ).json()
        item_id = c1["items"][0]["id"]

        # User 2 cart is empty and cannot modify or delete User 1's item
        self.assertEqual(self.client.get("/api/cart", headers=h2).json()["items"], [])
        self.assertEqual(
            self.client.patch(
                f"/api/cart/items/{item_id}", headers=h2, json={"quantity": 2}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/cart/items/{item_id}", headers=h2
            ).status_code,
            404,
        )

    def test_budget_guardrails_and_concurrent_mutations(self) -> None:
        with SessionLocal() as session:
            d0001 = session.get(Dish, "D0001")
            unit_price = d0001.price  # 343

        # Exact budget boundary: 1 item allowed, 2nd exceeds
        headers = self._eval_headers(diet="veg", city="Bengaluru", budget=unit_price)
        ok = self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["remaining_budget"], 0)

        exceed = self.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1}
        )
        self.assertEqual(exceed.status_code, 422)
        self.assertEqual(exceed.json()["error"]["code"], "BUDGET_EXCEEDED")

        # Concurrent mutations with budget allowing only 1 item
        conc_headers = self._eval_headers(
            diet="veg", city="Bengaluru", budget=unit_price + 50
        )

        def _try_add(_idx: int) -> int:
            r = self.client.post(
                "/api/cart/items",
                headers=conc_headers,
                json={"dish_id": "D0001", "quantity": 1},
            )
            return r.status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(_try_add, range(4)))

        self.assertEqual(statuses.count(200), 1)
        self.assertEqual(statuses.count(422), 3)
        final_cart = self.client.get("/api/cart", headers=conc_headers).json()
        self.assertLessEqual(final_cart["total_amount"], unit_price + 50)
        self.assertEqual(final_cart["items"][0]["quantity"], 1)


if __name__ == "__main__":
    unittest.main()
