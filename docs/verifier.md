# Verifier

Chloe (SWE-C), with sections from Arjun (SWE-A) and Ben (SWE-B). Draft, 2026-12-17. Related: [Extraction service](design/extraction-service.md), [Denial matcher](design/denial-matcher.md), [Rules design](design/verifier-rules.md).

## Problem

A model can invent a value (failure mode 1) or put a real value in the wrong field (mode 2: valid schema, wrong meaning). Before this build the checks for both were spread over extraction (`extractor/build.py`, `extractor/checks.py`, `extraction.py`), so each held a claim its own way, and a value in the wrong field that still balances, such as a PR adjustment read as CO, passed every check.

## Decision

One stage, `remitwatch/verifier/`, decides. Extraction builds values and reports what it could not build; it never holds a claim. The verifier is plain code (no model call): every rule reads the model's reply values plus the page and returns findings. Any finding sends the whole remittance to biller review. Where it sits (`evalrun/pipeline.py`, one call to `verifier/routing.route_case`): `extract` -> `verify_checks` span -> `match` on pass. A review claim skips matching and the explainer and is appended to `<out>/review_queue.jsonl`, a file and not a tool. `scripts/build_proof_viewer.py` and `scripts/run_accuracy.py` do not call the verifier yet, so they show extraction-only results.

## Rules

| Rule id | Fires when (money is Decimal; exact unless stated) | Field |
|---|---|---|
| SPAN-MISSING, SPAN-NOT-FOUND, SPAN-MISMATCH, SPAN-OFFSET, SPAN-ADJ-LINE | a value has no citation, its quote is not on the cited line, the value disagrees with its quote, an assembled span is off the page, or one adjustment's parts sit on different lines | the value |
| CODE-CARC, CODE-RARC, CODE-GROUP, CODE-PAYER | the code or payer is not in its versioned table for the remit date (no fuzzy match) | the code |
| R-ORDER | paid > allowed; when allowed is null, paid > billed | `lines.N.paid_amount` |
| R-SWAP | allowed > billed (equal is legal; skipped when allowed is null) | `lines.N.allowed_amount` |
| R-CONTRACTUAL | \|(billed - allowed) - sum of non-PR adjustments\| > 0.01, the only tolerance | `lines.N.allowed_amount` |
| R-BALANCE | billed != paid + every adjustment | `lines.N.paid_amount` |
| R-DENIED-CARC | paid = 0, billed > 0 and no adjustment | `lines.N.adjustments` |
| R-TOTALS | the page prints totals but the reply has none, a total fails its value-only proof, or the lines do not add up to it | `claim.total_*`, `claim.totals` |
| R-COVERAGE | the claim record's service date is in no coverage window of the remittance payer, unless the line is paid 0 with CARC 27 ([A1](#a1-reason-codes-and-group-codes)) | `lines.N` (`lines` if none) |
| EXTRACT-FAILED, DUP-CLAIM, SCHEMA | the page failed, the claim is missing or has no reply; the claim is reported twice; an assembly problem no SPAN/CODE finding covers | `*`, `claim_id`, the path |

R-SWAP reads only (allowed, billed) and R-ORDER reads paid against allowed, or against billed only when allowed is null, so one swap never fires both. R-CONTRACTUAL sums every non-PR group, so the 6 golden denied lines that print allowed 0.00 (a CO or OA denial equal to billed) pass; the 3 with no allowed skip it. `remitwatch/refdata/carc.json` labels CARC 27 "Service after coverage ended" (category eligibility); CLM-0027 is that denial and passes.

## Inventory

| E# | Before (file) | Disposition | Rule id |
|---|---|---|---|
| E1, E2 | service.py reply shape, no claims | KEPT in extraction (page failure) | EXTRACT-FAILED |
| E3 | service.py duplicate claim_id | MOVED | DUP-CLAIM |
| E4 | build.py quote not found | MOVED (find_quote kept to build the span) | SPAN-NOT-FOUND, SPAN-MISSING |
| E5, E6 | build.py value agrees with quote; adjustment parts on one line | MOVED | SPAN-MISMATCH, SPAN-ADJ-LINE |
| E7 | build.py unknown payer | MOVED (lookup kept to fill payer_id) | CODE-PAYER |
| E8, E9, E10 | extraction.py schema and structure | KEPT (every field schema-validated) | SCHEMA |
| E11 | extraction.py apply_verification | MOVED | SPAN-OFFSET |
| E12 | checks.py check_totals | MOVED, same semantics | R-TOTALS |
| E13, E14 | checks.py CARC/RARC lookup; line balance | MOVED (balance stays exact) | CODE-CARC, CODE-RARC, R-BALANCE |
| E15, E16, E17, E18 | matcher.py unknown code/payer; agent citations; golden test | KEPT (defence in depth, outside the verifier) | none |

## Contract and trade-offs

`VerifierResult{claim_id, source_sha256, verifier_version, status, findings}`; status is `pass` iff there are no findings, which are deduped and sorted by (field, rule_id, found). A finding carries `expected`, `found` (extracted text as is) and the located span or null. Same input gives byte-identical JSON. Queue entries are keyed by sha256(claim_id | source_sha256 | verifier_version | sorted rule ids), so a retry stores one entry; field, found, expected and span text are redacted first.

Trade-offs: whole-remittance review (OD1) puts more items in review than per-line holds, in exchange for one simple route. Coverage uses the claim record's service date (OD3), not a date read from the page, so extraction and the $0 recordings are unchanged. Rejected: a model judging matches (non-negotiable 1), per-line review, and keeping the checks in extraction next to new ones (two implementations per rule).

## Eval set and gate

Pending: Ben's verifier eval (27 cases: #1, #2 and traps) and the VERIFIER GATE result land with verifier/eval.

## Appendix

### A1. Reason codes and group codes

X12 maintains the claim adjustment reason code list, each code with its description and dates ([X12 reason codes](https://x12.org/codes/claim-adjustment-reason-codes)), and the group codes, where PR is the patient's responsibility ([X12 group codes](https://x12.org/codes/claim-adjustment-group-codes)). RemitWatch reads both from its own versioned tables in `remitwatch/refdata/`.
