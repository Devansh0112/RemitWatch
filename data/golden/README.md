# Golden dataset

Ground truth that every RemitWatch eval scores against.

**Synthetic only.** Every name starts with `SYN-`, NPIs start with `0` (real NPIs
start with 1 or 2), and payers are invented. Handle it as if it were PHI anyway.

**Never edit these files by hand.** Change `scripts/generate_golden.py`, then run
`make data && make test`. The byte-identical test fails on any hand-edit.

## Files

| File | What it is |
|---|---|
| `patients.json` | 50 synthetic patients. The only file that holds names. |
| `claims.json` | 50 claims (837-like). Patients appear only as `patient_ref`. |
| `remittances.json` | 50 remittances (835-like), one per claim. |
| `expected.json` | Answer key: status per claim, denial + patient responsibility per line. |

Remittance `rarcs` are codes only; whether a remark is an alert comes from `remitwatch/refdata/rarc.json`.

Totals: 41 paid, 1 partially paid, 8 denied claims (9 denied lines).

Claims 1-30 are the original release; 31-50 were added later from a separate seed
(`EXTENSION_SEED`) so 1-30 stayed byte-identical.

## Planted denials (one per category)

| Claim | Code | Category | What happened | How a biller fixes it |
|---|---|---|---|---|
| CLM-0003 | CO-197 | prior_auth | Knee MRI (73721) billed with no prior authorization on file. | Ask the payer for retro-authorization if its policy allows, then resubmit with the auth number; otherwise appeal with records showing urgency. Going forward, get PA before scheduling imaging. |
| CLM-0006 | CO-50 | medical_necessity | Vitamin D test (82306) with only a routine-exam diagnosis (Z00.00). | If the chart documents a real indication (e.g. deficiency risk), correct the diagnosis and resubmit or appeal with notes. If not, write it off; the patient can't be billed under CO without a signed waiver. |
| CLM-0010 | CO-29 | timely_filing | Submitted 395 days after service; the payer's limit is 365. | Find proof the claim was filed on time (clearinghouse acceptance report) and appeal with it. Without proof, write it off. A corrected claim won't help. |
| CLM-0014 | OA-18 | duplicate | Exact copy of CLM-0013, which was already paid. | Do nothing beyond confirming CLM-0013 paid correctly. If a change was intended, send a replacement claim (frequency code 7), never a duplicate or an appeal. |
| CLM-0019 | CO-97 + M80 | bundling | Same-day office visit (99213) with no modifier 25, bundled into the already paid joint injection (20610, CLM-0018). | If the visit was significant and separately documented, submit a corrected claim with modifier 25. Otherwise accept the bundling. |
| CLM-0022 | CO-16 + N290 | missing_info | Rendering provider identifier missing (N290 names the gap). | Add the rendering provider NPI and resubmit as a new or corrected claim. CO-16 is unprocessable, so resubmit rather than appeal. |
| CLM-0025 | CO-11 | coding_mismatch | Chest X-ray (71046) billed with an ankle-sprain diagnosis (S93.401A). | Check the order and chart for the real reason (e.g. cough), fix the diagnosis code, and submit a corrected claim. |
| CLM-0027 | CO-27 | eligibility | PT-027's coverage ended 2025-06-30; service date was 2025-08-14. | Re-verify eligibility, find the patient's current coverage and bill that payer. If they had none, bill the patient. |

## Traps (must NOT be scored as denials)

- **CO-45** on every paid line: the contract discount (billed minus allowed). Never billable to anyone.
- **PR-1 / PR-2 / PR-3** (deductible, coinsurance, copay): the patient owes it. Send a statement, don't appeal. CLM-0009 stacks PR-1 + PR-2 on one line.
- **Alert RARCs** MA01 (CLM-0005, CLM-0030) and MA18 (CLM-0011): informational only, on fully paid claims.
- **Partially paid** CLM-0008: line 1 paid, line 2 denied CO-50. The claim status is `partially_paid`, not `denied`.

## Near-misses (look like a planted denial, but paid)

| Claim | Looks like | Why it's paid |
|---|---|---|
| CLM-0032 | CO-197 (CLM-0003) | Same MRI, but a prior auth number is on the claim. |
| CLM-0033 | CO-97 (CLM-0019) | Same-day E/M + injection, with modifier 25 on the E/M. |
| CLM-0034 | CO-27 (CLM-0027) | PT-027, but seen before coverage ended. |
| CLM-0035 | CO-29 (CLM-0010) | Filed 5 days inside the payer's filing limit. |
| CLM-0037 | CO-50 (CLM-0006) | Vitamin D with a deficiency diagnosis (E55.9). |
| CLM-0038 | CO-11 (CLM-0025) | Chest x-ray with a matching diagnosis (cough, R05.9). |
| CLM-0044 | OA-18 (CLM-0014) | Same patient and CPT as CLM-0031, different date of service. |

More alert-RARC traps: MA01 on CLM-0039 and CLM-0050, MA18 on CLM-0042.

## Code sources

CARC and RARC meanings checked against the X12 code lists on 2026-12-10:
https://x12.org/codes/claim-adjustment-reason-codes and
https://x12.org/codes/remittance-advice-remark-codes.
Note: X12 says CARC 18 is used with group **OA** (except in workers' comp), so the
duplicate is OA-18, not CO-18.
