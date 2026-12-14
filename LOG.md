# LOG

## 2026-12-10: Golden dataset

- **Shipped:** seeded golden set: 30 claims and remittances, 8 planted denials (one per category), 52 traps, an expected.json answer key, 9 integrity tests. `make data && make test` passes.
- **Stuck on:** Synthea needed Java plus sudo, so I used a seeded SYN- generator instead. make wasn't installed. X12 says CARC 18 goes with OA, not CO, so the duplicate is OA-18.
- **Tomorrow:** extraction service (render 3 messy plain-text EOBs first, carried over from today's stretch), then the first eval scorer against expected.json.

## 2026-12-13: Golden set to 50 claims

- **Shipped:** golden set grown from 30 to 50 claims (41 paid, 1 partially paid, 8 denied, 9 denied lines). Claims 31-50 come from a separate seed so 1-30 are byte-identical. Added 7 near-misses (look like a planted denial, but paid) and more PR / CO-45 / alert traps. 11 integrity tests pass.
- **Decided:** RARCs stay on the remittance line, not on the adjustment (matches X12: remark codes sit beside adjustments, not inside them). The matcher pairs a line's supplemental RARCs with its denial; alert RARCs never explain one.
- **Decided:** Remittance now carries `payer_id` and `remit_date` (required), so the matcher can compute appeal deadlines from the 835 alone. `remit_date` is derived from claim_no, not the RNG, so no other value moved. 12 tests pass.
- **Next:** shared schema (plain models + Extracted[T] layer with source spans).

## 2026-12-14: Remittance schema

- **Shipped:** remittance schema: versioned reference tables, plain models, extraction layer with proof on every value, per-line review routing, and the design doc.
- **Decided:** review is per line, not per EOB (only header or source problems send the whole EOB). Reviewer-entered values carry staff ID and time. High-level design docs carry no tech stack.
- **Next:** extraction service and matcher, in parallel.
