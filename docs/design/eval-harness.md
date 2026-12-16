# Eval harness and Gate 1 (WP-B)

## Problem
Gate 1 needs one command that scores the whole pipeline (extraction, matching, explainer, PHI, runaway
agent) against the golden set, records every run, and refuses to call a model unless approved for that day.

## Decision
- `make eval` runs `scripts/run_eval.py` in fixture mode: recorded Opus replies through the same
  `extract()` and `match_remittance()` the product uses, then `remitwatch.agent` (explainer), the PHI scan
  and PHI cases, and the runaway cases. `remitwatch/evalrun/gate.py` applies the D6 thresholds.
- One client seam (`remitwatch/llm/types.py`). Every client is `MeteredClient(RedactingClient(inner))`,
  fixture and live, so the redaction path that ships is the one under test.
- Replay is keyed on `(purpose, case_id)`, never on prompt text (D3), so redacting the outbound prompt
  leaves recorded replies usable. A test changes every prompt and checks extraction is unchanged.
- The answer keys (`oracle.json`, `expected.json`) are read only in `score_run`, after every stage that
  could be influenced by them; a test spies on file reads to hold this.
- A stage backed by code that is not built yet (`NotImplementedError` / `ImportError`) scores `None`; any
  other stage error also scores `None` and is listed in the differences. The gate fails on any `None` in
  both modes, and fails any run over fewer than the 50 golden cases. A stub can never produce a PASS.
- `evals/history.csv` is append-only, one row per run, header written once. Free text written by a run
  (differences, wrong values) is redacted, written to the run dir, and PHI-scanned before the gate.
- Live mode needs `--live`, `EVAL_LIVE_APPROVED=<today>` and a "y" at a TTY prompt. The cost ceiling is
  printed first and all checks run before `anthropic` is importable. Prices come from
  [the official pricing page](https://platform.claude.com/docs/en/about-claude/pricing) via
  `remitwatch/llm/prices.json`; with no sourced price the cost is blank (`price_unsourced`) and live refuses.

## Trade-offs
- Fixture explain scores test the loop and checks against a scripted client (D5), not model quality.
- Saved extraction results in `data/eobs/runs/` predate later extractor fixes (CLM-0012), so replay
  compares against `extract()` over the saved raw reply, not the saved structured result.
- The cost ceiling is a loose upper bound (input tokens <= characters sent, full output budgets).
- `run_pipeline` gained two optional keyword arguments (`run_id`, `trace_file`) beyond PLAN 3.5, so the
  CLI can name `traces/<run_id>.jsonl` before the run and the PHI scan can read it.

## Rejected
- Keying replay on page text: breaks the moment the prompt is redacted.
- Treating a stubbed stage as "skipped" (pass by default): a broken integration could pass the gate.
- Reading the answer key once at start-up for convenience: invites leakage into earlier stages.
- A requirements file or an exporter package: pyproject is the only manifest; tracing writes JSONL itself.
