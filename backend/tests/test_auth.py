import unittest
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.allergens import normalize_allergens
from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.main import app
from app.models import User, UserProfile


class AuthAndProfileTests(unittest.TestCase):
    """Comprehensive isolated tests for M1 auth, profiles, and /api/eval/token."""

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

    def _register_user(
        self,
        email: str,
        password: str = "StrongPass123",
        name: str = "Test Customer",
        city: str = "Bengaluru",
        address: str | None = "12 MG Road, Bengaluru",
    ) -> dict:
        res = self.client.post(
            "/api/auth/register",
            json={
                "name": name,
                "email": email,
                "password": password,
                "city": city,
                "address": address,
            },
        )
        if res.status_code == 201:
            self._created_user_ids.append(uuid.UUID(res.json()["user"]["id"]))
        return res

    def test_register_normalizes_email_hashes_password_and_hides_hash(self) -> None:
        unique = uuid.uuid4().hex[:8]
        res = self._register_user(f"  Alice.{unique}@Example.COM  ")
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertIn("access_token", body)
        self.assertEqual(body["token_type"], "bearer")
        self.assertEqual(body["user"]["email"], f"alice.{unique}@example.com")
        self.assertNotIn("password_hash", body["user"])
        self.assertFalse(body["user"]["is_eval"])

        with SessionLocal() as session:
            user = session.get(User, uuid.UUID(body["user"]["id"]))
            self.assertIsNotNone(user)
            self.assertIsNotNone(user.password_hash)
            self.assertTrue(user.password_hash.startswith("$argon2"))
            self.assertNotEqual(user.password_hash, "StrongPass123")

    def test_duplicate_email_rejected_case_insensitively(self) -> None:
        unique = uuid.uuid4().hex[:8]
        res1 = self._register_user(f"dup.{unique}@example.com")
        self.assertEqual(res1.status_code, 201)

        res2 = self._register_user(f"DUP.{unique}@EXAMPLE.COM")
        self.assertEqual(res2.status_code, 409)

    def test_login_success_and_generic_error_on_invalid_credentials(self) -> None:
        unique = uuid.uuid4().hex[:8]
        email = f"login.{unique}@example.com"
        self.assertEqual(self._register_user(email, "CorrectPass9").status_code, 201)

        ok = self.client.post(
            "/api/auth/login",
            json={"email": f"  {email.upper()} ", "password": "CorrectPass9"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertIn("access_token", ok.json())

        bad_pw = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "WrongPassword9"},
        )
        missing_user = self.client.post(
            "/api/auth/login",
            json={"email": f"missing.{unique}@example.com", "password": "WrongPassword9"},
        )
        self.assertEqual(bad_pw.status_code, 401)
        self.assertEqual(missing_user.status_code, 401)
        self.assertEqual(bad_pw.json()["detail"], missing_user.json()["detail"])

    def test_auth_me_and_profile_retrieval_and_unauthorized(self) -> None:
        unauth_me = self.client.get("/api/auth/me")
        unauth_prof = self.client.get("/api/profile")
        self.assertEqual(unauth_me.status_code, 401)
        self.assertEqual(unauth_prof.status_code, 401)

        unique = uuid.uuid4().hex[:8]
        reg = self._register_user(f"me.{unique}@example.com", city="mumbai").json()
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        me_res = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["id"], reg["user"]["id"])
        self.assertNotIn("password_hash", me_res.json())

        prof_res = self.client.get("/api/profile", headers=headers)
        self.assertEqual(prof_res.status_code, 200)
        self.assertEqual(prof_res.json()["city"], "Mumbai")
        self.assertEqual(prof_res.json()["address"], "12 MG Road, Bengaluru")

    def test_profile_update_and_cross_user_isolation(self) -> None:
        u1 = uuid.uuid4().hex[:8]
        u2 = uuid.uuid4().hex[:8]
        r1 = self._register_user(f"u1.{u1}@example.com", city="Bengaluru").json()
        r2 = self._register_user(f"u2.{u2}@example.com", city="Delhi").json()

        h1 = {"Authorization": f"Bearer {r1['access_token']}"}
        h2 = {"Authorization": f"Bearer {r2['access_token']}"}

        patch_res = self.client.patch(
            "/api/profile",
            headers=h1,
            json={
                "diet": "eggetarian",
                "allergens": ["peanuts", "Tree Nuts"],
                "city": "Pune",
                "address": "45 FC Road, Pune",
                "budget": 600,
            },
        )
        self.assertEqual(patch_res.status_code, 200)
        p1 = patch_res.json()
        self.assertEqual(p1["diet"], "eggetarian")
        self.assertEqual(p1["allergens"], ["peanut", "tree_nut"])
        self.assertEqual(p1["city"], "Pune")
        self.assertEqual(p1["address"], "45 FC Road, Pune")
        self.assertEqual(p1["budget"], 600)

        p2 = self.client.get("/api/profile", headers=h2).json()
        self.assertEqual(p2["city"], "Delhi")
        self.assertEqual(p2["diet"], "veg")
        self.assertIsNone(p2["budget"])

    def test_invalid_and_expired_jwt_rejected(self) -> None:
        bad = self.client.get(
            "/api/profile",
            headers={"Authorization": "Bearer not.a.valid.jwt"},
        )
        self.assertEqual(bad.status_code, 401)

        settings = get_settings()
        expired_token = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        exp_res = self.client.get(
            "/api/profile",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        self.assertEqual(exp_res.status_code, 401)

    def test_invalid_city_budget_and_diet_rejected(self) -> None:
        unique = uuid.uuid4().hex[:8]
        reg = self._register_user(f"val.{unique}@example.com").json()
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        bad_city = self.client.patch(
            "/api/profile", headers=headers, json={"city": "Kolkata"}
        )
        bad_budget = self.client.patch(
            "/api/profile", headers=headers, json={"budget": -100}
        )
        bad_diet = self.client.patch(
            "/api/profile", headers=headers, json={"diet": "egg"}
        )
        self.assertEqual(bad_city.status_code, 422)
        self.assertEqual(bad_budget.status_code, 422)
        self.assertEqual(bad_diet.status_code, 422)

    def test_eval_token_contract_fresh_users_diets_and_auth_dependency(self) -> None:
        self.assertEqual(
            normalize_allergens(["peanuts", "PEANUT", "Tree Nuts"]),
            ["peanut", "tree_nut"],
        )

        tokens: list[str] = []
        user_ids: list[uuid.UUID] = []
        for diet in ("veg", "nonveg", "jain", "eggetarian"):
            res = self.client.post(
                "/api/eval/token",
                json={
                    "diet": diet,
                    "allergens": ["peanuts"],
                    "city": "Bengaluru",
                    "budget": 500,
                },
            )
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertEqual(list(body.keys()), ["token"])
            token = body["token"]
            tokens.append(token)

            claims = decode_access_token(token)
            uid = uuid.UUID(claims["sub"])
            user_ids.append(uid)
            self._created_user_ids.append(uid)

            prof = self.client.get(
                "/api/profile",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(prof.status_code, 200)
            self.assertEqual(prof.json()["diet"], diet)
            self.assertEqual(prof.json()["allergens"], ["peanut"])
            self.assertEqual(prof.json()["city"], "Bengaluru")
            self.assertEqual(prof.json()["budget"], 500)
            self.assertIsNone(prof.json()["address"])

        self.assertEqual(len(set(user_ids)), 4)

        # Two identical eval token requests create two distinct users
        r1 = self.client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
        )
        r2 = self.client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
        )
        u1 = uuid.UUID(decode_access_token(r1.json()["token"])["sub"])
        u2 = uuid.UUID(decode_access_token(r2.json()["token"])["sub"])
        self._created_user_ids.extend([u1, u2])
        self.assertNotEqual(u1, u2)


if __name__ == "__main__":
    unittest.main()
