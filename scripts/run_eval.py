"""Run the Gate 1 eval: fixture replay by default, live only behind three gates.

  python scripts/run_eval.py [--live] [--cases CLM-0001,...] [--history PATH] [--out DIR] [--trace PATH]

Inputs (pages, recorded replies, answer keys) come from this repo; outputs (history, out dir, traces,
evals/latest.md) are written relative to the current directory. Exit 0 PASS, 1 FAIL, 2 refused/usage.

Live needs ALL of: --live, EVAL_LIVE_APPROVED=<today ISO date>, and a TTY prompt answered "y". The cost
ceiling is printed first, and every check runs before `anthropic` can be imported.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))  # this checkout's code, not whatever is pip-installed

from remitwatch import tracing  # noqa: E402
from remitwatch.agent.models import Budget  # noqa: E402
from remitwatch.evalrun import history, pipeline, report  # noqa: E402
from remitwatch.extractor.locate import label_lines  # noqa: E402
from remitwatch.extractor.readers import SYSTEM_PROMPT  # noqa: E402
from remitwatch.llm import live  # noqa: E402
from remitwatch.llm.usage import load_prices  # noqa: E402

EOBS = ROOT / "data" / "eobs"
EXTRACT_MAX_OUTPUT = 16000  # LLMPageReader max_tokens


def cost_ceiling(case_ids: list[str], model: str) -> Decimal | None:
    """Upper-bound estimate for one live run. Input tokens <= characters sent (the pages are ASCII);
    extraction output <= max_tokens per page; the explainer is bounded by the run-level token budget
    plus one per-task budget, all priced at the output rate. None if the model has no sourced price."""
    price = load_prices().get("models", {}).get(model)
    if not price or price.get("input_per_mtok") is None or price.get("output_per_mtok") is None:
        return None
    chars = sum(len(SYSTEM_PROMPT) + len(label_lines((EOBS / f"{c}.txt").read_text(encoding="utf-8"))) + 32
                for c in case_ids)
    b = Budget()
    out_tokens = len(case_ids) * EXTRACT_MAX_OUTPUT + b.run_max_tokens + b.max_tokens
    mtok = Decimal(1_000_000)
    return (Decimal(chars) * Decimal(str(price["input_per_mtok"]))
            + Decimal(out_tokens) * Decimal(str(price["output_per_mtok"]))) / mtok


def _refuse(why: str) -> int:
    print(f"live run refused: {why}", file=sys.stderr)
    return 2


def _live_gates(case_ids: list[str], model: str) -> int | None:
    ceiling = cost_ceiling(case_ids, model)
    if ceiling is None:
        print("live cost ceiling: unknown (price_unsourced)")
        return _refuse("no sourced price for the model, so the cost ceiling is unknown")
    print(f"live cost ceiling: ${ceiling:.2f} ({len(case_ids)} cases, {model})")
    if not live.live_approved():
        return _refuse(f"{live.APPROVAL_ENV} must equal today's date ({date.today().isoformat()})")
    if not sys.stdin.isatty():
        return _refuse("needs an interactive terminal to confirm")
    answer = input(f"Run live Gate 1 (est. <= ${ceiling:.2f})? [y/N] ")
    if answer.strip().lower() != "y":
        return _refuse("not confirmed")
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--cases", help="comma-separated claim ids (a partial run cannot pass the gate)")
    parser.add_argument("--history", type=Path, default=Path("evals/history.csv"))
    parser.add_argument("--out", type=Path, default=Path("evals/out"))
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args(argv)

    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()] if args.cases else \
        sorted(p.stem for p in EOBS.glob("CLM-*.txt"))
    unknown = [c for c in case_ids if not (EOBS / f"{c}.txt").is_file()]
    if unknown or not case_ids:
        print(f"usage error: unknown case ids {unknown}", file=sys.stderr)
        return 2
    mode = "live" if args.live else "fixture"
    model = "claude-opus-5-5"
    if args.live:
        refused = _live_gates(case_ids, model)
        if refused is not None:
            return refused

    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{mode}"
    trace_file = tracing.configure_tracing(args.trace or Path("traces") / f"{run_id}.jsonl")
    try:
        result = pipeline.run_pipeline(mode, case_ids=case_ids if args.cases else None, model=model,
                                       out_dir=args.out, run_id=run_id, trace_file=trace_file)
    finally:
        tracing.shutdown_tracing()

    for line in report.stdout_lines(result):
        print(line)
    latest = Path("evals/latest.md")
    latest.parent.mkdir(parents=True, exist_ok=True)
    latest.write_text(report.render_latest_md(result), encoding="utf-8")
    history.append_row(args.history, result)
    return 0 if result.gate.passed else 1


if __name__ == "__main__":
    sys.exit(main())
