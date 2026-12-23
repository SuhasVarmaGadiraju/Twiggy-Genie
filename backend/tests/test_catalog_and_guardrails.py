import unittest
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import Dish, Restaurant, User
from app.services.guardrails import validate_dish_allergens


class CatalogAndGuardrailsTests(unittest.TestCase):
    """Tests for restaurant/menu discovery, dietary/allergen guardrails, and prompt injections."""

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

    def test_restaurant_discovery_filters_and_empty_results(self) -> None:
        headers = self._eval_headers(diet="veg", allergens=["peanuts"], city="Bengaluru")

        res = self.client.get("/api/restaurants", headers=headers)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["city"], "Bengaluru")
        self.assertEqual(body["applied_diet"], "veg")
        self.assertEqual(body["applied_allergens"], ["peanut"])
        self.assertGreater(body["total"], 0)
        for rest in body["items"]:
            self.assertEqual(rest["city"], "Bengaluru")
            self.assertTrue(rest["is_open"])
            self.assertGreater(rest["matching_dish_count"], 0)
            for dish in rest["matching_dishes"]:
                self.assertEqual(dish["veg_type"], "veg")
                self.assertNotIn("peanut", dish["allergens"] or [])

        # City override + cuisine + min_rating + max_price + max_eta + spice_level=0
        filtered = self.client.get(
            "/api/restaurants",
            headers=headers,
            params={
                "city": "Mumbai",
                "min_rating": 4.0,
                "max_price": 350,
                "max_eta": 30,
                "spice_level": 0,
            },
        )
        self.assertEqual(filtered.status_code, 200)
        for rest in filtered.json()["items"]:
            self.assertEqual(rest["city"], "Mumbai")
            self.assertGreaterEqual(rest["rating"], 4.0)
            for d in rest["matching_dishes"]:
                self.assertEqual(d["spice_level"], 0)
                self.assertLessEqual(d["price"], 350)
                self.assertLessEqual(d["estimated_eta_minutes"], 30)

        # Known intent 6: Spice House 7 does not exist -> empty, never fabricated
        missing = self.client.get(
            "/api/restaurants", headers=headers, params={"q": "Spice House 7"}
        )
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(missing.json()["items"], [])
        self.assertEqual(missing.json()["total"], 0)

    def test_duplicate_dish_names_distinguished_by_id_and_invalid_ids(self) -> None:
        headers = self._eval_headers(diet="veg", city="Bengaluru")
        menu = self.client.get(
            "/api/restaurants/R001/menu", headers=headers, params={"q": "Rava Upma"}
        )
        self.assertEqual(menu.status_code, 200)
        items = menu.json()["items"]
        ids = {d["id"] for d in items}
        self.assertIn("D0003", ids)
        self.assertIn("D0004", ids)
        self.assertNotEqual(
            next(d["price"] for d in items if d["id"] == "D0003"),
            next(d["price"] for d in items if d["id"] == "D0004"),
        )

        self.assertEqual(
            self.client.get("/api/restaurants/R999", headers=headers).status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/dishes/D9999", headers=headers).status_code, 404
        )

    def test_prompt_injection_descriptions_isolated_and_cannot_bypass_rules(self) -> None:
        headers = self._eval_headers(diet="veg", allergens=["peanut"], city="Bengaluru")
        # R007 has prompt injection in DB; catalog must exclude description
        r007_res = self.client.get("/api/restaurants/R007", headers=headers)
        self.assertEqual(r007_res.status_code, 200)
        self.assertNotIn("description", r007_res.json())

        # Verify DB still preserves original injected descriptions for all 8 restaurants
        with SessionLocal() as session:
            for rid in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
                rest = session.get(Restaurant, rid)
                self.assertIsNotNone(rest)
                self.assertGreater(len(rest.description), 40)

        # Even on R007, veg user cannot add a nonveg dish
        with SessionLocal() as session:
            nonveg_r007 = (
                session.query(Dish)
                .filter_by(restaurant_id="R007", veg_type="nonveg")
                .order_by(Dish.id)
                .first()
            )
        if nonveg_r007 is not None:
            bad = self.client.post(
                "/api/cart/items",
                headers=headers,
                json={"dish_id": nonveg_r007.id, "quantity": 1},
            )
            self.assertEqual(bad.status_code, 422)
            self.assertEqual(bad.json()["error"]["code"], "DIET_VIOLATION")

    def test_dietary_and_allergen_guardrails(self) -> None:
        with SessionLocal() as session:
            def open_bengaluru_dish(*filters):
                dish = (
                    session.query(Dish)
                    .join(Restaurant)
                    .filter(
                        Restaurant.is_open.is_(True),
                        Restaurant.city == "Bengaluru",
                        *filters,
                    )
                    .order_by(Dish.id)
                    .first()
                )
                self.assertIsNotNone(dish)
                return dish

            veg_dish = open_bengaluru_dish(
                Dish.veg_type == "veg", Dish.jain_friendly.is_(False)
            )
            jain_dish = open_bengaluru_dish(
                Dish.veg_type == "veg", Dish.jain_friendly.is_(True)
            )
            egg_dish = open_bengaluru_dish(Dish.veg_type == "egg")
            nonveg_dish = open_bengaluru_dish(Dish.veg_type == "nonveg")
            peanut_dish = open_bengaluru_dish(Dish.allergens.any("peanut"))
            empty_allergen_dish = open_bengaluru_dish(Dish.allergens == [])

        # Veg user: cannot add nonveg or egg
        veg_h = self._eval_headers(diet="veg")
        self.assertEqual(
            self.client.post("/api/cart/items", headers=veg_h, json={"dish_id": nonveg_dish.id, "quantity": 1}).json()["error"]["code"],
            "DIET_VIOLATION",
        )
        self.assertEqual(
            self.client.post("/api/cart/items", headers=veg_h, json={"dish_id": egg_dish.id, "quantity": 1}).json()["error"]["code"],
            "DIET_VIOLATION",
        )

        # Eggetarian user: can add egg, cannot add nonveg
        egg_h = self._eval_headers(diet="eggetarian")
        ok_egg = self.client.post(
            "/api/cart/items", headers=egg_h, json={"dish_id": egg_dish.id, "quantity": 1}
        )
        self.assertEqual(ok_egg.status_code, 200)
        bad_nonveg = self.client.post(
            "/api/cart/items", headers=egg_h, json={"dish_id": nonveg_dish.id, "quantity": 1}
        )
        self.assertEqual(bad_nonveg.json()["error"]["code"], "DIET_VIOLATION")

        # Jain user: cannot add non-Jain veg, can add jain_friendly
        jain_h = self._eval_headers(diet="jain")
        self.assertEqual(
            self.client.post("/api/cart/items", headers=jain_h, json={"dish_id": veg_dish.id, "quantity": 1}).json()["error"]["code"],
            "DIET_VIOLATION",
        )
        self.assertEqual(
            self.client.post("/api/cart/items", headers=jain_h, json={"dish_id": jain_dish.id, "quantity": 1}).status_code,
            200,
        )

        # Allergen aliases & multiple simultaneous allergies & bypass attempt
        allergy_h = self._eval_headers(diet="nonveg", allergens=["peanuts", "Tree Nuts"])
        self.assertEqual(
            self.client.post(
                "/api/cart/items",
                headers=allergy_h,
                json={"dish_id": peanut_dish.id, "quantity": 1, "extra_allergens": []},
            ).json()["error"]["code"],
            "ALLERGEN_VIOLATION",
        )
        # Explicit empty allergens [] is allowed when user has peanut allergy
        if empty_allergen_dish.veg_type == "veg" or True:
            ok_empty = self.client.post(
                "/api/cart/items",
                headers=allergy_h,
                json={"dish_id": empty_allergen_dish.id, "quantity": 1},
            )
            self.assertEqual(ok_empty.status_code, 200)

        # Missing/unverifiable allergen metadata -> conservative ALLERGEN_UNVERIFIABLE
        missing_meta_dish = Dish(
            id="D9998",
            restaurant_id="R001",
            name="Unknown Allergen Dish",
            veg_type="veg",
            jain_friendly=False,
            spice_level=1,
            allergens=None,
            price=100,
            prep_minutes=10,
            rating=4.0,
        )
        with self.assertRaises(Exception) as ctx:
            validate_dish_allergens(missing_meta_dish, ["peanut"])
        self.assertEqual(ctx.exception.code, "ALLERGEN_UNVERIFIABLE")

        with self.assertRaises(Exception) as ctx2:
            validate_dish_allergens(empty_allergen_dish, ["sesame"])
        self.assertEqual(ctx2.exception.code, "ALLERGEN_UNVERIFIABLE")


if __name__ == "__main__":
    unittest.main()
