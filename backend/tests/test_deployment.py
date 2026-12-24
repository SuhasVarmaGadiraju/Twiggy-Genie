import os
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app


class DeploymentConfigAndRoutingTests(unittest.TestCase):
    """Tests for Phase 11A production DB validation, readiness, and unified SPA+API+MCP routing."""

    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_production_database_validation_and_normalization(self) -> None:
        with self.assertRaises(RuntimeError):
            _ = Settings(app_env="production", production_database_url="").active_database_url

        for bad_url in (
            "sqlite:///./test.db",
            "postgresql://user:pass@localhost:5432/db",
            "postgresql+psycopg://user:pass@127.0.0.1:5432/db",
        ):
            with self.assertRaises(RuntimeError):
                _ = Settings(
                    app_env="production", production_database_url=bad_url
                ).active_database_url

        s = Settings(
            app_env="production",
            production_database_url="postgres://user:p%40ss@ep-pooler.neon.tech/neondb?sslmode=require",
            direct_database_url="postgresql://user:p%40ss@ep-direct.neon.tech/neondb?sslmode=require",
        )
        self.assertTrue(s.active_database_url.startswith("postgresql+psycopg://"))
        self.assertIn("ep-pooler.neon.tech", s.active_database_url)
        self.assertTrue(s.migration_database_url.startswith("postgresql+psycopg://"))
        self.assertIn("ep-direct.neon.tech", s.migration_database_url)

        with patch.dict(os.environ, {"PORT": "10000"}):
            self.assertEqual(s.internal_mcp_endpoint, "http://127.0.0.1:10000/mcp")

    def test_health_and_readiness_endpoints(self) -> None:
        h = self.client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["status"], "ok")

        r = self.client.get("/api/ready")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ready", "database": "ok"})

    def test_unified_spa_api_and_mcp_routing(self) -> None:
        dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if not (dist_dir / "index.html").is_file():
            self.skipTest("frontend/dist not built")

        # SPA root & client-side routes serve HTML
        for spa_path in ("/", "/login", "/register", "/orders", "/orders/123", "/profile"):
            res = self.client.get(spa_path)
            self.assertEqual(res.status_code, 200, spa_path)
            self.assertIn("text/html", res.headers.get("content-type", ""))
            self.assertIn('<div id="root"></div>', res.text)

        # Missing API route returns 404 JSON, never React HTML
        missing_api = self.client.get("/api/does-not-exist")
        self.assertEqual(missing_api.status_code, 404)
        self.assertEqual(missing_api.json(), {"detail": "Not Found"})

        # /mcp reaches real MCP auth middleware without redirects
        mcp_unauth = self.client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            follow_redirects=False,
        )
        self.assertEqual(mcp_unauth.status_code, 401)


if __name__ == "__main__":
    unittest.main()
