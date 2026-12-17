# Verifier eval, routing wiring and the VERIFIER GATE (Ben, SWE-B)

## Problem
The verifier must send every hallucinated (#1) and wrong-meaning (#2) value to biller review, and pass the
50 golden claims and legal-but-unusual remittances. That needs cases with one known defect each, a pipeline
that actually routes on the verdict, and a gate that fails when either side slips.

## Decision
- `evals/cases/verifier.json`: 38 cases (13 #1, 14 #2, 11 traps). Each takes one golden extraction (the
  oracle reply plus the rendered page) and applies one declared op: `set_value`, `set_quoted`, `swap`, `drop`,
  `add_line` (H10 only), `edit_page`, `shift_span` (after assembly), `set_context` (OD3: the claim's date, not
  the extraction). Then `extract()` with a static reader, then `core.verify`. No reader client, no LLM.
- `edit_page` rewrites the printed text at a quote's span and recounts the occurrence of every quote on that
  line, so #2 cases and traps stay grounded and only the meaning is wrong. A trap may list several edits that
  together make one consistent, legal remittance (T2 deductible zero-pay, T4 allowed == billed).
- Pass rule (V7-AC3, Derrick's ruling): status matches, the expected ids are present, and any other id is in
  the case's `allowed_extra_rule_ids` (findings the defect necessarily causes, e.g. the line-balance finding after a swap).
  Outcomes keep rule ids only, never values, so they can go into findings and latest.md.
- `pipeline.py` calls `routing.route_case` once per claim. Review skips match and the explainer and lands in
  `<out>/review_queue.jsonl`; a review counts as held (OD2). A false hold is a review whose extraction scores
  all right. History gets the 4 verifier columns; line 1 was migrated once and `pending_text` refuses any
  other header.
- VERIFIER GATE: golden 50/50, 0 false holds, GATE 1 PASS (fixture), #1 and #2 all caught (>= 8 each), traps
  all pass (>= 4), phi 0, no scan error, cost 0. On a replay, drift must be 0 and GATE 1 is reported only (OD8).
  `run_eval.py` exits 0 only when both gates pass. GATE 1 thresholds are unchanged.

## Trade-offs
- A verifier stub (`NotImplementedError`) falls back to the extraction result so Gate 1 tests stay green
  on a stub branch, and the VERIFIER GATE fails with "verifier not run". Any other routing error fails closed.
- Tests that need the real verifier skip on a stub branch and run on verifier-integration.

## Rejected
- Hand-written mutated JSON per case: hard to review and drifts from the oracle. The ops are 1-2 lines each.
- Mutating the page for coverage cases (OD3), and a separate verifier history file (OD5).
- A swap-and-order check hard-coded in the judge: rule-id literals belong to the verifier package only;
  no #2 case allows both ids, so the subset rule already fails that case.
