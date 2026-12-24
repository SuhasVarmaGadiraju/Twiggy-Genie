import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from evals.dataset_loader import load_intents, select_intents
from evals.evaluator import run_evaluation_suite


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Twiggy Genie end-to-end AI evaluation benchmark."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Number of representative intents to run (e.g., 3, 25, 40).",
    )
    parser.add_argument(
        "--ids",
        type=str,
        default=None,
        help="Comma-separated intent IDs to run (e.g., 1,3,4).",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from an existing results.json file, skipping completed PASS/FAIL intents.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=4.0,
        help="Inter-intent delay in seconds to respect provider rate limits (default: 4.0).",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Maximum retries on HTTP 429 rate limits (default: 3).",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default="http://127.0.0.1:8000",
        help="Running Twiggy Genie backend URL (default: http://127.0.0.1:8000).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(Path(__file__).resolve().parent / "results.json"),
        help="Output JSON report path (default: evals/results.json).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    all_intents = load_intents()
    parsed_ids = (
        [int(x.strip()) for x in args.ids.split(",") if x.strip()]
        if args.ids
        else None
    )
    selected = select_intents(all_intents, limit=args.limit, ids=parsed_ids)

    report = run_evaluation_suite(
        intents=selected,
        total_supplied=len(all_intents),
        base_url=args.base_url.rstrip("/"),
        output_path=args.output,
        delay_seconds=args.delay,
        max_retries=args.max_retries,
        resume=args.resume,
    )
    print("\n=== EVALUATION SUMMARY ===")
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
