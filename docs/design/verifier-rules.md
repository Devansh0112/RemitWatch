# Verifier rules, result assembly and routing

| | |
|---|---|
| Author | Chloe (SWE-C), verifier build |
| Status | Draft |
| Last updated | 2026-12-17 |
| Related | [Verifier](../verifier.md), [Extraction service](extraction-service.md) |

## Problem

The cross-field rules (R-ORDER, R-SWAP, R-CONTRACTUAL, R-BALANCE, R-TOTALS, R-COVERAGE, R-DENIED-CARC) must catch a real
value in the wrong field without holding any of the 50 golden claims, and every claim must get exactly one
deterministic `VerifierResult` that routes the whole remittance to matching or to biller review.

## Decision

- **Rules read the reply, not the assembled remittance** (`verifier/cross_field.py`, `verifier/totals.py`). The reply
  still holds a value the schema would drop, and its line order gives the `lines.N` paths. Money goes through the
  shared `values.parse_money` into Decimal. A value that does not parse is skipped; SCHEMA or SPAN-MISMATCH reports it
  (`test_unparseable_value_skipped_by_rules_is_reported_by_schema_or_span_mismatch`).
- **R-TOTALS keeps check_totals' behaviour on an unreadable line amount and still fires** (expected null). That keeps
  the moved test meaning what its name says, and the claim is in review either way.
- **Finding shape.** `found` is the reply text as is. `expected` is the 2-dp amount that would make the rule pass
  (the ceiling for R-ORDER/R-SWAP, `billed - non-PR` for R-CONTRACTUAL, `billed - adjustments` for R-BALANCE, the
  line sum for R-TOTALS). `source_span` is the value's quote located with the strict occurrence rule, else null.
- **core.verify** builds one `RuleInput` (remit_date via `date.fromisoformat`, payer via `payer_by_name`, assembly
  problems with line-in-review problems as `lines.<line_number>.<loc>`), runs every rule in sorted id order, adds
  SCHEMA for each problem no SPAN-/CODE- finding covers (equal, prefix or extension on dotted boundaries), then dedupes
  and sorts. A claim with no remittance and no problem still gets a SCHEMA finding, so "remittance iff pass" holds.
- **Coverage context** (`verifier/context.py`) keeps service date and (payer_id, start, end) only. A claim whose
  patient is missing has no context, so R-COVERAGE reports `no coverage record`.
- **Review queue** keys on unique sorted rule ids, reloads its file so a rerun adds nothing, refuses pass results,
  and redacts field/found/expected/span text with `redact_text` before writing (span offsets kept, text redacted).
- **Routing** calls `trace.traced_verify` so the `verify_checks` span opens in one place; review returns no
  remittance, so matching and the explainer never see it.

## Trade-offs

Reading the reply means rules and assembly can disagree on line numbering if assembly ever reorders lines; both use
reply order today. A swap of paid and allowed on a line with a PR adjustment fires R-CONTRACTUAL and R-BALANCE as
well as R-ORDER, which the eval cases have to allow.
R-TOTALS keeps check_totals' rule that a reply with one null total is held only when the page prints a "total" word;
the other total is then not proven. Every golden page prints one and the matcher does not read totals.

## Rejected

- Rules over `ExtractedRemittance`: it is None whenever a header value fails, so every rule would go silent.
- Skipping R-TOTALS on an unreadable line amount (PLAN's general skip rule): it would change E12's moved semantics.
- Full sorted rule-id list with repeats in the idempotency key: the trace uses unique ids, and one key format is simpler.
