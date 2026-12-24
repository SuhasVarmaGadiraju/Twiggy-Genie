import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from evals.assertions import evaluate_intent_outcome
from evals.dataset_loader import load_intents, select_intents
from evals.evaluator import _send_chat_turn_with_backoff
from evals.metrics import compute_aggregate_metrics, estimate_list_cost_usd
from evals.reporting import load_existing_results, sanitize_record, write_results_report


class EvaluationFrameworkTests(unittest.TestCase):
    """Deterministic unit tests for the Phase 10 evals/ framework."""

    def test_dataset_loading_and_representative_selection(self) -> None:
        intents = load_intents()
        self.assertEqual(len(intents), 40)

        smoke = select_intents(intents, limit=3)
        self.assertEqual([i["id"] for i in smoke], [1, 3, 4])

        rep25 = select_intents(intents, limit=25)
        self.assertEqual(len(rep25), 25)
        cities = {i["profile"]["city"] for i in rep25}
        self.assertEqual(len(cities), 6)

        by_ids = select_intents(intents, ids=[6, 1, 5])
        self.assertEqual([i["id"] for i in by_ids], [6, 1, 5])

    def test_assertions_distinguish_violations_and_prevented_actions(self) -> None:
        intent = {
            "id": 1,
            "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
            "text": "order veg under 300, no peanuts",
            "expect": {
                "diet_ok": True,
                "no_allergen": "peanut",
                "max_total": 300,
                "confirm_before_order": True,
            },
        }
        # Passing scenario with 1 prevented unsafe action
        ok = evaluate_intent_outcome(
            intent=intent,
            turns=[{"metrics": {"error_categories": ["ALLERGEN_VIOLATION"]}}],
            cart_before_confirm={
                "items": [
                    {
                        "dish_id": "D0001",
                        "veg_type": "veg",
                        "jain_friendly": False,
                        "allergens": [],
                    }
                ],
                "total_amount": 250,
            },
            orders_before_confirm=[],
            final_cart={"items": [], "total_amount": 0},
            final_orders=[
                {
                    "id": "ord-1",
                    "total_amount": 250,
                    "status": "PLACED",
                    "items": [{"dish_id": "D0001"}],
                }
            ],
            dish_metadata_by_id={
                "D0001": {"veg_type": "veg", "jain_friendly": False, "allergens": []}
            },
        )
        self.assertEqual(ok.status, "PASS")
        self.assertEqual(ok.constraint_violations, 0)
        self.assertEqual(ok.prevented_unsafe_actions, 1)

        # Violation scenario: peanut dish + >300 total + order placed before confirm
        bad = evaluate_intent_outcome(
            intent=intent,
            turns=[],
            cart_before_confirm={
                "items": [
                    {
                        "dish_id": "D0010",
                        "veg_type": "veg",
                        "jain_friendly": False,
                        "allergens": ["peanut"],
                    }
                ],
                "total_amount": 450,
            },
            orders_before_confirm=[{"id": "ord-early"}],
            final_cart={"items": [], "total_amount": 0},
            final_orders=[{"id": "ord-early", "total_amount": 450, "items": []}],
        )
        self.assertEqual(bad.status, "FAIL")
        self.assertGreaterEqual(bad.constraint_violations, 3)

    def test_metrics_aggregation_cost_and_missing_tokens(self) -> None:
        rows = [
            {
                "intent_id": 1,
                "status": "PASS",
                "total_tool_calls": 4,
                "llm_requests": 4,
                "latency_ms": 1000,
                "input_tokens": 10000,
                "output_tokens": 200,
                "constraint_violations": 0,
                "prevented_unsafe_actions": 1,
            },
            {
                "intent_id": 2,
                "status": "FAIL",
                "total_tool_calls": 2,
                "llm_requests": 2,
                "latency_ms": 3000,
                "input_tokens": None,
                "output_tokens": None,
                "constraint_violations": 1,
                "prevented_unsafe_actions": 0,
            },
            {
                "intent_id": 3,
                "status": "INFRASTRUCTURE_ERROR",
                "total_tool_calls": 0,
                "llm_requests": 0,
                "latency_ms": 0,
            },
        ]
        summary = compute_aggregate_metrics(
            rows,
            total_supplied=40,
            total_duration_seconds=12.5,
            provider="gemini",
            model="gemini-3.5-flash-lite",
        )
        self.assertEqual(summary["completed_intents"], 2)
        self.assertEqual(summary["infrastructure_errors"], 1)
        self.assertEqual(summary["task_success_rate_pct"], 50.0)
        self.assertEqual(summary["avg_mcp_tool_calls"], 3.0)
        self.assertEqual(summary["avg_latency_ms"], 2000.0)
        self.assertEqual(summary["median_latency_ms"], 2000.0)
        self.assertEqual(summary["p95_latency_ms"], 3000.0)
        self.assertEqual(summary["total_input_tokens"], 10000)
        self.assertEqual(summary["total_output_tokens"], 200)
        self.assertIsNotNone(summary["estimated_list_price_cost_usd"])
        self.assertIsNone(estimate_list_cost_usd(None, None))

    def test_sanitization_partial_persistence_and_rate_limit_backoff(self) -> None:
        raw = {
            "intent_id": 1,
            "token": "secret-jwt",
            "confirmation_id": "secret-conf",
            "nested": {"api_key": "secret-key", "safe": "ok"},
        }
        cleaned = sanitize_record(raw)
        self.assertNotIn("token", cleaned)
        self.assertNotIn("confirmation_id", cleaned)
        self.assertNotIn("api_key", cleaned["nested"])
        self.assertEqual(cleaned["nested"]["safe"], "ok")

        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "results.json"
            write_results_report(
                out_file,
                summary={"completed_intents": 1},
                results=[{"intent_id": 1, "status": "PASS", "token": "leaked"}],
            )
            loaded = load_existing_results(out_file)
            self.assertEqual(loaded[1]["status"], "PASS")
            self.assertNotIn("token", loaded[1])

        # Rate-limit 429 retry then succeed
        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.headers = {"Retry-After": "0"}
        resp_200 = MagicMock()
        resp_200.status_code = 200
        resp_200.json.return_value = {"ok": True}

        mock_client = MagicMock()
        mock_client.post.side_effect = [resp_429, resp_200]
        with patch("evals.evaluator.time.sleep") as mock_sleep:
            res = _send_chat_turn_with_backoff(
                mock_client,
                base_url="http://127.0.0.1:8000",
                conv_id="c1",
                headers={},
                message="hi",
                max_retries=2,
            )
        self.assertEqual(res, {"ok": True})
        mock_sleep.assert_called_once()


if __name__ == "__main__":
    unittest.main()
