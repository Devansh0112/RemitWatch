# Verifier

Chloe (SWE-C), with sections from Arjun (SWE-A) and Ben (SWE-B). Draft, 2026-12-18. Related: [Extraction service](design/extraction-service.md), [Denial matcher](design/denial-matcher.md), [Rules design](design/verifier-rules.md).

## Problem

A model can invent a value (failure mode 1) or put a real value in the wrong field (mode 2: valid schema, wrong meaning). Before this build the checks for both were spread over three parts of extraction, so each held a claim its own way, and a value in the wrong field that still balances, such as a PR adjustment read as CO, passed every check.

## Decision

One stage, the verifier, decides. Extraction builds values and reports what it could not build; it never holds a claim. The verifier is plain code (no model call): every rule reads the model's reply values plus the page and returns findings. Any finding sends the whole remittance to biller review. It sits between extraction and matching, as one call in the pipeline: extract, then verify, then match only on pass. A review claim skips matching and the explainer and is added to a review queue, which is a file and not a tool. The proof viewer and the accuracy report do not call the verifier yet, so they show extraction-only results.

## Rules

| Rule id | Fires when (money is exact to the cent unless stated) | Field |
|---|---|---|
| SPAN-MISSING, SPAN-NOT-FOUND, SPAN-MISMATCH, SPAN-OFFSET, SPAN-ADJ-LINE | blank quote or a label not `L<digits>` (MISSING); a valid citation not found as a whole token at its occurrence (NOT-FOUND, strict; only totals are value-only); the value disagrees with its quote, MMDDYY never proves a remit date (MISMATCH, also every unreadable value); a stored span off the page or a page hash that differs (OFFSET); one adjustment's parts cited on different lines (ADJ-LINE) | the value, `lines.N.<field>` |
| CODE-CARC, CODE-RARC, CODE-GROUP, CODE-PAYER | the code is not in its versioned table on the remit date (inclusive windows); with no readable remit date the date window is not checked, but a code in no row of its table is still reported; exact lookup, `found` is the code byte for byte, no near match | the code, `payer_id` |
| R-ORDER | paid > allowed; when allowed is null, paid > billed | `lines.N.paid_amount` |
| R-SWAP | allowed > billed (equal is legal; skipped when allowed is null) | `lines.N.allowed_amount` |
| R-CONTRACTUAL | \|(billed - allowed) - sum of non-PR adjustments\| > 0.01, the only tolerance | `lines.N.allowed_amount` |
| R-BALANCE | billed != paid + every adjustment | `lines.N.paid_amount` |
| R-DENIED-CARC | paid = 0, billed > 0 and no adjustment | `lines.N.adjustments` |
| R-TOTALS | the page prints totals but the reply has none, a total fails its value-only proof, or the lines do not add up to it | `claim.total_*`, `claim.totals` |
| R-COVERAGE | the claim record's service date is in no coverage window of the remittance payer, unless the line is paid 0 with CARC 27 ([A1](#a1-reason-codes-and-group-codes)) | `lines.N` (`lines` if none) |
| EXTRACT-FAILED, DUP-CLAIM, SCHEMA | the page failed, the claim is missing or has no reply; the claim is reported twice; an assembly problem no SPAN/CODE finding covers | `*`, `claim_id`, the path |

R-SWAP reads only (allowed, billed) and R-ORDER reads paid against allowed, or against billed only when allowed is null, so one swap never fires both. R-CONTRACTUAL counts every non-PR group (CO, OA, PI, CR) as contractual adjustment, Devansh's decision of Dec 18; only PR, the patient's share, is left out ([A1](#a1-reason-codes-and-group-codes)). So the 6 golden denied lines that print allowed 0.00 (a CO or OA denial equal to billed) pass; the 3 with no allowed skip it. The reason code table labels CARC 27 "Service after coverage ended" (category eligibility); CLM-0027 is that denial and passes.

Codes and spans read the model's reply before the schema drops anything, so `1977` or group `XX` is reported as CODE-*, not as a regex error. Group codes (CO, CR, OA, PI, PR) have their own table, versioned apart from the other reference tables so recorded explain requests replay unchanged.

## Inventory

| E# | Before (file) | Disposition | Rule id |
|---|---|---|---|
| E1, E2 | extraction service: reply shape, no claims | KEPT in extraction (page failure) | EXTRACT-FAILED |
| E3 | extraction service: duplicate claim id | MOVED | DUP-CLAIM |
| E4 | value builder: quote not found | MOVED (quote search kept to build the span) | SPAN-NOT-FOUND, SPAN-MISSING |
| E5, E6 | value builder: value agrees with quote; adjustment parts on one line | MOVED | SPAN-MISMATCH, SPAN-ADJ-LINE |
| E7 | value builder: unknown payer | MOVED (lookup kept to fill payer_id) | CODE-PAYER |
| E8, E9, E10 | extraction: schema and structure | KEPT (every field schema-validated) | SCHEMA |
| E11 | extraction: span verification | MOVED | SPAN-OFFSET |
| E12 | extraction checks: totals | MOVED, same semantics | R-TOTALS |
| E13, E14 | extraction checks: CARC/RARC lookup; line balance | MOVED (balance stays exact) | CODE-CARC, CODE-RARC, R-BALANCE |
| E15, E16, E17, E18 | matcher: unknown code/payer; agent citations; golden test | KEPT (defence in depth, outside the verifier) | none |

## Contract and trade-offs

A result names the claim, a fingerprint of the source page, the verifier version, a status and the findings; status is `pass` only when there are no findings, which are deduped and sorted by field, rule id and found value. A finding carries what was expected, what was found (extracted text as is; R-DENIED-CARC says expected at least one CARC, found none) and the located span, if any. The same input gives the same output, byte for byte. A queue entry is keyed by the claim, the page fingerprint, the verifier version and the rule ids, so a retry stores one entry; field, found, expected and span text are redacted first.

The trace step for verification carries only ids, versions, status and counts: never a finding's field, found, expected or span text.

Trade-offs: whole-remittance review (OD1) puts more items in review than per-line holds, in exchange for one simple route. Coverage uses the claim record's service date (OD3), not a date read from the page, so extraction and the $0 recordings are unchanged. Rejected: a model judging matches (non-negotiable 1), per-line review, and keeping the checks in extraction next to new ones (two implementations per rule).

## Eval set and gate

The verifier eval set holds 39 cases, each one golden extraction with one declared mutation: 13 for #1 (invented amount, quote or code; missing, shifted or wrong-line span; unknown CARC, RARC, group code or payer), 15 for #2 (billed/allowed and paid/allowed swaps, paid from the billed column, dropped line or CARC, contractual off by 0.02, PR read as CO, totals and balance off by 0.01, service date outside coverage, OD3) and 11 traps that must pass (zero pay with a valid CARC or a PR-1 deductible, contractual within 1 cent either way, allowed == billed, allowed not printed, coverage start and end days, CLM-0027 CO-27, repeated 0.00 occurrences).

A #1/#2 case passes when its status is `review`, its expected rule ids are present and every other id is on its list of allowed extras; a trap passes when its status is `pass`. With R-SWAP removed from the registry, W1 fails and the gate fails.

The eval run prints `verifier golden pass`, `verifier new false holds`, `verifier #1 caught`, `verifier #2 caught`, `verifier traps passed` and `VERIFIER GATE: PASS|FAIL (...)`, exits non-zero on FAIL, and adds the four verifier columns to the eval history. GATE 1 thresholds are unchanged.

Result (fixture, integration): golden 50/50, 0 new false holds, #1 13/13, #2 15/15, traps 11/11, GATE 1 PASS, VERIFIER GATE: PASS. Live recording replay ($0, reported only, OD8): verifier golden 50/50, 0 false holds; both gates fail closed on the one known missing recorded explain reply (CLM-0027).

## Appendix

### A1. Reason codes and group codes

X12 maintains the claim adjustment reason code list, each code with its description and dates ([X12 reason codes](https://x12.org/codes/claim-adjustment-reason-codes)), and the group codes, where PR is the patient's responsibility ([X12 group codes](https://x12.org/codes/claim-adjustment-group-codes)). RemitWatch reads both from its own versioned tables.
