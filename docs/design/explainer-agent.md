# Explainer Agent

| | |
|---|---|
| Author | Chloe (SWE-C), Gate 1 run |
| Status | Draft |
| Last updated | 2026-12-15 |
| Related | [Denial matcher](denial-matcher.md), [Extraction service](extraction-service.md) |

## Problem

For each denied line the matcher finds, a biller needs a plain-English explanation and the next step. An LLM writes
that prose well, but it must not decide what the denial is, it must not act on anything, and it must always stop.

## Decision

- **Plain Python loop** (`remitwatch/agent/loop.py`), no agent framework. One step is one model call.
- **The matcher decides; the model explains.** `denial_tasks()` builds one task per matched denial. Group code, CARC,
  RARCs and category are copied from the task into the proposal by code. Any code the model writes is ignored. Plain
  code checks the final answer: valid JSON, the explanation names `GROUP-CARC` and every RARC, and `fix.action`
  equals `CATEGORY_TO_FIX[category]`. The model gets one repair turn, and a second bad answer ends as `model_error`.
- **Citations resolve or the answer is rejected.** A `remittance_span` citation names a span path
  (`L1.adj1.carc`, 1-based indexes). Code looks the span up in the extracted remittance, requires `quote == span.text`
  and checks `span.verify(page)`, then stores the span itself. At least one such citation is required. A
  `reference_table` quote must be part of the table label.
- **Exactly two read tools**: `get_claim_context` (allowlisted keys only, with no patient ref, name, DOB, member id
  or NPI) and `lookup_reason_code`. No write tool exists. A request for any other name opens the breaker before
  anything runs.
- **Budgets are checked before every call**: 6 steps, 20000 tokens per denial (so at most 20000 plus one call),
  4096 output tokens per call. These were raised from 8000/1024 because thinking on claude-opus-5-5 cannot be
  turned off and counts toward `max_tokens` (Tech Lead ruling I2, DECISIONS.md). The breaker opens on a second identical call, on 2 consecutive tool errors, or on a
  disallowed tool. A run-level breaker skips the remaining denials after 3 consecutive non-completed denials or once
  the run passes 180k tokens. The loop never raises.
- **Proposals are inert and idempotent.** `status` is the literal `pending_approval`. The key is
  `sha256(claim|line|group|carc|instructions_version)`. `ProposalStore` keeps one record per key, also across a
  reopened JSONL file, and writes only `redact.redact_obj` output (D10).
- **Fixtures are scripted (D5).** `golden_client` calls the two tools, then answers only from the tool results it
  was sent. Six `RUNAWAY_SCRIPTS` drive the #3 eval set (`evals/cases/runaway.json`). Its limits live in the case
  file, not in the budget, so loosening the budget makes the eval fail (mutation test). Spans opened by the
  runaway eval carry `eval_set="runaway"`, so they can be told apart from the real denials in the run trace.

## Trade-offs

- The golden script makes fixture `explain_pass_rate` a test of the loop and the checks, not of model quality (R5).
- Requiring the matcher's code as a substring is strict, so a correct paraphrase without `CO-197` is rejected.
- A denial whose CARC has no category in the table can never complete, because no fix can be checked. The golden
  set has none.
- Span presence is unit-tested by replacing `tracing.span` with a test double. The real trace file is checked only on
  `gate1-integration`.

## Rejected

- Agent frameworks: they hide the loop that the budgets must bound.
- Letting the model return group, CARC or category, even for code to cross-check: it adds a path for the model's
  view to leak into a proposal.
- Asking the model for character offsets: it names a span path, and code supplies the offsets.
- Unbounded repair retries: one repair turn keeps case 6 bounded.
