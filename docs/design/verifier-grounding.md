# Verifier: consolidation, grounding, codes and the verify_checks span

| | |
|---|---|
| Author | Devansh (built by SWE-A, Verifier build) |
| Status | Draft |
| Last updated | 2026-12-17 |
| Code | `remitwatch/verifier/{spans,codes,trace}.py`, `remitwatch/extractor/build.py`, `remitwatch/extraction.py`, `remitwatch/reference.py`, `remitwatch/refdata/group_codes.json` |

## Problem

Before this build, hold decisions were spread over four places: `build.py` (quote found, value agrees, adjustment on one line, payer known), `assemble()` (re-verified every span), `extractor/checks.py` (codes, line balance, totals) and `service.py` (duplicate claim). Each rule needs exactly one home, the rules need the model's values before the schema drops them (an unknown CARC `1977` would otherwise only show up as a regex error), and the new stage must not leak page text into traces.

## Decision

- **Extraction builds, the verifier decides.** `build.py` still calls `find_quote` to make a Span and `payer_by_name` to fill `payer_id`. When it cannot build a value, it leaves the proof (or `payer_id`) out, and `assemble()` reports a schema problem. Nothing in `remitwatch/extractor` holds a claim because of a rule: the `agrees` call, the adjustment-line drop, every problem note, `apply_verification` and `extractor/checks.py` are gone. `service.extract()` builds every claim, duplicates included (DUP-CLAIM is decided in core).
- **Rules read the reply claim.** SPAN-MISSING, SPAN-NOT-FOUND, SPAN-MISMATCH, SPAN-ADJ-LINE and the four CODE-* rules walk `ReplyClaim` through one private iterator (`spans._fields`). Field paths are `lines.N.<field>`, where N is the 1-based line number in reply order (the number extraction gives the line). Only SPAN-OFFSET reads the assembled remittance (`ExtractedRemittance.verify`), and it maps the list index in each path to the line number. It also checks each stored value against its own span (the object the matcher reads), skipping payer_id and fields SPAN-MISMATCH already reports.
- **Strict field spans, value-only totals.** Field spans keep the strict occurrence rule (`find_quote(..., occurrence)`). Claim totals are not SPAN-* values: R-TOTALS (verifier/totals) keeps the CLM-0027 value-only proof.
- **SPAN-MISSING and SPAN-NOT-FOUND are exclusive.** MISSING means a blank quote or a label that is not exactly `L<digits>`. NOT-FOUND means a valid citation that `find_quote` cannot find. SPAN-MISMATCH skips a blank quote (MISSING covers it) and is the finding for every unreadable value, which the other rules skip.
- **Context outside the token.** `find_quote` does not glue `-` or `(` (so `CO-45` splits), so SPAN-MISMATCH also reads around the span: a money quote printed signed (`-25.00`, `25.00-`, `(25.00)`; `Span.signed_in`, shared with R-TOTALS) and an ID followed by `-<alnum>` (`CLM-0001-B`) do not ground the unsigned or shorter value. `find_quote` itself is unchanged.
- **Codes are exact.** CARC, RARC and group codes are looked up on `remit_date` (inclusive windows) and when `remit_date` is None (SPAN-MISMATCH reports it) only membership is checked: a code in no row of its table is still reported. The payer is checked even without a date. `found` is the extracted code byte for byte. `group_code` neither trims nor folds case, and there is no near-match function (a test greps for one).
- **Group-code table.** `refdata/group_codes.json` holds CO, CR, OA, PI and PR, version `2026-12-17`, exposed as `group_codes_version`. `ReferenceData.versions` is unchanged (Elena's ruling: recorded explain requests embed it). If a `ReferenceData` is built without the table, every group code is unknown (fail closed), never a pass. `GroupCodeInfo` mirrors `CarcInfo` (code, label, valid_from, valid_to).
- **verify_checks span.** `traced_verify` opens `verify_checks` (stage `verify`) as a child of the current span, calls `core.verify(..., rules=None)` and sets exactly `SPAN_ATTRS`. `rule_ids` is sorted unique ids. `rules_run` is 0 for EXTRACT-FAILED/DUP-CLAIM verdicts and the registry size otherwise. `span_attributes` raises if its keys ever drift from `SPAN_ATTRS`. A finding's field, found, expected and span text never reach a span.
- **PHI canary.** The tests plant the D9 canary in every Finding field, plus a bare canary surname that the redactor does not know. A mutation that leaks `found` into an attribute is caught by the scanner (checked by hand, see report), so the trace test checks the allowlist itself and does not rest on redaction.

## Trade-offs

- With consolidation alone, before routing is wired in, `extract()` lets a value that disagrees with its quote reach the matcher. Only the verifier holds it. `verifier/grounding` must not ship without `verifier/rules` and `verifier/eval`.
- `scripts/build_proof_viewer.py` and `scripts/run_accuracy.py` call `extract()` without `verify()`, so they now show unchecked remittances (parked, Derrick's ruling).
- One defect can produce more than one finding (`1977` off the page gives CODE-CARC and SPAN-NOT-FOUND). Each finding is a true statement, and status is review either way.
- `build.py` catches `LookupError` for the payer lookup so that `UnknownCode` does not appear in the extractor (V1-AC2 grep). The meaning is the same.
- The rule-id literal test reads string literals in `remitwatch/` and `scripts/` plus JSON under `evals/` and `refdata/`. Markdown, including the design notes, is out of its scope.

## Rejected

- **Keep `agrees` in build and also run SPAN-MISMATCH.** Two implementations of one rule, which PLAN section 1 forbids.
- **Read the assembled remittance for codes.** The schema Literal and regex reject `XX` and `1977` first, so CODE-* could never report them.
- **Case-folding or trimming group codes.** That is a guess, and V3 says report, never guess.
- **Putting finding counts per rule or field names in the span.** Field names can carry line and adjustment structure only, but the allowlist is simpler to prove when it holds ids and counts and nothing else.
