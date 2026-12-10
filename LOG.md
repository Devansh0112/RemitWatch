# LOG

## 2026-12-10: Golden dataset

- **Shipped:** seeded golden set: 30 claims and remittances, 8 planted denials (one per category), 52 traps, an expected.json answer key, 9 integrity tests. `make data && make test` passes.
- **Stuck on:** Synthea needed Java plus sudo, so I used a seeded SYN- generator instead. make wasn't installed. X12 says CARC 18 goes with OA, not CO, so the duplicate is OA-18.
- **Tomorrow:** extraction service (render 3 messy plain-text EOBs first, carried over from today's stretch), then the first eval scorer against expected.json.
