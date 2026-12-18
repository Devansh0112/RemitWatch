"""Run the Gate 1 eval: fixture replay by default, live only behind three gates.

  python scripts/run_eval.py [--live | --replay DIR [--allow-drift]] [--cases CLM-0001,...] [--history PATH]
                             [--out DIR] [--trace PATH]

A live run records every model call to evals/recordings/<run_id>/ (calls.jsonl + manifest.json);
--replay DIR re-runs extraction AND the explainer from that recording at $0, never touching the network.

Inputs (pages, recorded replies, answer keys) come from this repo; outputs (history, out dir, traces,
evals/latest.md) are written relative to the current directory. Exit 0 when GATE 1 and the VERIFIER GATE both
PASS, 1 on any FAIL, 2 refused/usage.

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
from remitwatch.evalrun import pipeline, report  # noqa: E402
from remitwatch.extractor.locate import label_lines  # noqa: E402
from remitwatch.extractor.readers import SYSTEM_PROMPT  # noqa: E402
from remitwatch.llm import live  # noqa: E402
from remitwatch.llm.replay import RecordedReplayClient  # noqa: E402
from remitwatch.llm.usage import load_prices  # noqa: E402

EOBS = ROOT / "data" / "eobs"
EXTRACT_MAX_OUTPUT = 16000  # LLMPageReader max_tokens
GOLDEN_CASES = 50
# Expected-cost inputs (Elena's ruling in .agents/DECISIONS.md): the recorded live extraction run cost about
# $1.20 for the 50 pages (D7); an explain denial is expected at ~8k input + ~3k output tokens; the golden set
# has 9 denied lines (BACKLOG P2-5 AC1). A partial run scales both by cases/50.
RECORDED_EXTRACTION_USD = Decimal("1.20")
EXPECTED_DENIALS = 9
EXPECTED_EXPLAIN_TOKENS = (8000, 3000)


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


def expected_cost(case_ids: list[str], model: str) -> Decimal | None:
    """A planning estimate, not a bound (the bound is cost_ceiling)."""
    price = load_prices().get("models", {}).get(model)
    if not price or price.get("input_per_mtok") is None or price.get("output_per_mtok") is None:
        return None
    share = Decimal(len(case_ids)) / GOLDEN_CASES
    tin, tout = EXPECTED_EXPLAIN_TOKENS
    per_denial = (Decimal(tin) * Decimal(str(price["input_per_mtok"]))
                  + Decimal(tout) * Decimal(str(price["output_per_mtok"]))) / Decimal(1_000_000)
    return RECORDED_EXTRACTION_USD * share + per_denial * EXPECTED_DENIALS * share


def _refuse(why: str) -> int:
    print(f"live run refused: {why}", file=sys.stderr)
    return 2


def _live_gates(case_ids: list[str], model: str) -> int | None:
    ceiling = cost_ceiling(case_ids, model)
    if ceiling is None:
        print("live cost ceiling: unknown (price_unsourced)")
        return _refuse("no sourced price for the model, so the cost ceiling is unknown")
    print(f"live cost ceiling (hard bound): ${ceiling:.2f} ({len(case_ids)} cases, {model})")
    expected = expected_cost(case_ids, model)
    print(f"live cost expected: ~${expected:.2f} (recorded extraction run + estimated explainer)")
    # env approval + TTY + "y", asked once per process; it also unlocks AnthropicClient for this run
    reason = live.confirm(f"Run live Gate 1 (est. <= ${ceiling:.2f}, expected ~${expected:.2f})? [y/N] ")
    if reason is not None:
        return _refuse(reason)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--cases", help="comma-separated claim ids (a partial run cannot pass the gate)")
    parser.add_argument("--history", type=Path, default=Path("evals/history.csv"))
    parser.add_argument("--out", type=Path, default=Path("evals/out"))
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--replay", type=Path, help="replay a recorded live run (evals/recordings/<run_id>)")
    parser.add_argument("--allow-drift", action="store_true",
                        help="with --replay: replay calls whose request changed (run is not gate-eligible)")
    args = parser.parse_args(argv)
    tracing.install_log_redaction()  # non-negotiable 5: PHI is redacted before any log line is emitted
    if args.replay is not None and args.live:
        print("usage error: --replay and --live are exclusive", file=sys.stderr)
        return 2
    if args.allow_drift and args.replay is None:
        print("usage error: --allow-drift needs --replay", file=sys.stderr)
        return 2
    if args.replay is not None and not (args.replay / "calls.jsonl").is_file():
        print(f"usage error: no calls.jsonl in {args.replay}", file=sys.stderr)
        return 2

    case_ids = [c.strip() for c in args.cases.split(",") if c.strip()] if args.cases else \
        sorted(p.stem for p in EOBS.glob("CLM-*.txt"))
    unknown = [c for c in case_ids if not (EOBS / f"{c}.txt").is_file()]
    if unknown or not case_ids:
        print(f"usage error: unknown case ids {unknown}", file=sys.stderr)
        return 2
    mode = "live" if args.live else ("replay" if args.replay is not None else "fixture")
    model = "claude-opus-5-5"
    if args.replay is not None:  # fail closed, clearly, on a recording that cannot be read
        try:
            RecordedReplayClient(args.replay / "calls.jsonl")
        except ValueError as exc:
            print(f"usage error: recording unreadable: {exc}", file=sys.stderr)
            return 2
    if args.live:
        refused = _live_gates(case_ids, model)
        if refused is not None:
            return refused

    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{mode}"
    trace_file = tracing.configure_tracing(args.trace or Path("traces") / f"{run_id}.jsonl")
    try:
        result = pipeline.run_pipeline(
            mode, case_ids=case_ids if args.cases else None, model=model, out_dir=args.out, run_id=run_id,
            trace_file=trace_file, record_dir=Path("evals/recordings") if args.live else None,
            replay_dir=args.replay, allow_drift=args.allow_drift)
    finally:
        tracing.shutdown_tracing()

    # the trace is complete now: scan it with latest.md and the history row, then write exactly what was scanned
    result = pipeline.finalize_run(result, latest_path=Path("evals/latest.md"), history_path=args.history)
    if result.recording is not None:
        print(f"recording: {result.recording}")  # replay it with: make eval REPLAY=<this dir>
    for line in report.stdout_lines(result):
        print(line)
    return 0 if result.gate.passed and result.verifier_gate.passed else 1


if __name__ == "__main__":
    sys.exit(main())
