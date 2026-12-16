# Eval harness and Gate 1 (WP-B)

## Problem
Gate 1 needs one command that scores the whole pipeline (extraction, matching, explainer, PHI, runaway
agent) against the golden set, records every run, and refuses to call a model unless approved for that day.

## Decision
- `make eval` runs `scripts/run_eval.py` in fixture mode: recorded Opus replies through the same
  `extract()` and `match_remittance()` the product uses, then `remitwatch.agent` (explainer), the PHI scan
  and PHI cases, and the runaway cases. `remitwatch/evalrun/gate.py` applies the D6 thresholds.
- One client seam (`remitwatch/llm/types.py`). Every client that can send a request out of the process is
  `MeteredClient(RedactingClient(inner))`, fixture and live, so the redaction path that ships is the one under
  test. The in-process runaway stub (runaway_eval.py) is not wrapped: nothing leaves the process on that path.
- Replay is keyed on `(purpose, case_id)`, never on prompt text (D3), so redacting the outbound prompt
  leaves recorded replies usable. A test changes every prompt and checks extraction is unchanged.
- The answer keys (`oracle.json`, `expected.json`) are read only in `score_run`, after every stage that
  could be influenced by them; a test spies on file reads to hold this.
- A stage backed by code that is not built yet (`NotImplementedError` / `ImportError`) scores `None`; any
  other stage error also scores `None` and is listed in the differences. The gate fails on any `None` in
  both modes, and fails any run over fewer than the 50 golden cases. A stub can never produce a PASS.
- `evals/history.csv` is append-only, one row per run. Everything a run writes is final before it is
  scanned: findings and proposals before the in-run scan; then `finalize_run` scans latest.md, the whole
  history file and the finished trace, and writes exactly those bytes. A failed #8 case, a hit, or a scan
  that raises (fail closed: "phi scan error") fails the gate. Every denied line must end `pending_approval`.
- Live needs `--live`, `EVAL_LIVE_APPROVED=<today>` and a TTY "y" (asked in `remitwatch.llm.live`, so every
  live entry point needs both). Thinking blocks are sent back unchanged. Prices come from
  [the official pricing page](https://platform.claude.com/docs/en/about-claude/pricing) via
  `remitwatch/llm/prices.json`; with no sourced price the cost is blank (`price_unsourced`) and live refuses.

## Trade-offs
- Saved run results predate an extractor fix (CLM-0012): replay compares to `extract()` over the saved raw reply.
- Fixture explain tests the loop, not the model (D5). The cost ceiling is a loose bound; an "expected" line sits beside it.
- history.csv is scanned whole each run, so an old row with a hit would fail every later run until fixed.
- `run_pipeline` gained optional `run_id`/`trace_file` (EM-approved) so the CLI can name the trace first.

## Rejected
- Keying replay on page text: breaks the moment the prompt is redacted.
- Treating a stubbed stage as "skipped" (pass by default): a broken integration could pass the gate.
- Reading the answer key once at start-up for convenience: invites leakage into earlier stages.
- A requirements file or an exporter package: pyproject is the only manifest; tracing writes JSONL itself.
