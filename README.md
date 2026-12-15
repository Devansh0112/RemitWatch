# RemitWatch

RemitWatch is a trust layer for AI claim-denial tools. It reconciles healthcare claims (837) against the payer's remittances (835 and EOBs), finds the denials, and proves where every value came from.

**Synthetic data only.** No real patients, providers or payers appear anywhere in this repo.

## Why

AI tools that read EOBs can return clean, confident JSON with values that were never on the page. RemitWatch makes every extracted value carry a span, the exact characters it was read from, so plain code can check it against the source. Denials are then found by a deterministic matcher with no LLM in the loop.

The full problem statement, the market today and where RemitWatch fits are in [Health Insurance Claim Denials: The Problem and Possible Solutions](docs/problem-and-solutions.md).

## How it fits together

| Part | What it does | Status |
|---|---|---|
| Golden dataset | 50 synthetic claims and remittances with an answer key. Every tool is scored against it. | Done |
| Shared schema | Plain models, the extraction layer with spans, and reference tables for codes and payers. | In design |
| Extraction service | Messy EOB text in, typed remittance with source spans out. | Not started |
| Deterministic matcher | Reads plain values and finds denials. No LLM. | Not started |

## Golden dataset

50 claims and 50 remittances. 41 paid, 1 partially paid, 8 denied (9 denied lines). There is one planted denial per category (prior auth, medical necessity, timely filing, duplicate, bundling, missing info, coding mismatch, eligibility).

It also plants traps that a careless tool will score as denials. These include the CO-45 contract discount, patient responsibility (PR-1, PR-2, PR-3), alert remark codes on paid claims, and 7 near-misses that look like a planted denial but were paid.

See [data/golden/README.md](data/golden/README.md) for every planted case and how a biller would fix it.

The data is generated from a fixed seed by `scripts/generate_golden.py`. Never edit the JSON by hand. A test regenerates it and fails on any difference.

## Quickstart

Needs Python 3.11 or newer.

```bash
make venv
```

```bash
make data
```

```bash
make test
```

## Repo layout

```
remitwatch/models.py        shared data models (claims, remittances, answer key)
scripts/generate_golden.py  builds the golden dataset from a fixed seed
data/golden/                the golden dataset and its README
tests/                      integrity tests for the golden data
docs/problem-and-solutions.md  problem statement, market and vision
docs/design/                design documents
docs/superpowers/specs/     build specs
LOG.md                      daily build log
site/                       landing page (Next.js), deployed on Vercel with Root Directory = site
```

## Design

The design of the remittance schema is in [docs/design/remittance-schema.md](docs/design/remittance-schema.md). It covers the thought process and system design, without a tech stack. A low-level design with the tech stack comes later. The build spec used to implement it is in [docs/superpowers/specs/](docs/superpowers/specs/2026-12-13-shared-schema-design.md).

Decisions so far.

- The matcher reads plain values and never reads spans. Spans exist for audit and proof.
- Money is always `Decimal`, never float.
- Claims and remittances reference patients by ID only. No names or demographics.
- Remark codes (RARCs) sit on the remittance line, beside the adjustments. That matches X12.
- Every remittance carries its payer and date, so appeal deadlines can be computed from the remittance alone.
- Code meanings and payer rules live in versioned reference tables, not in the data.

## Stack

Python, Pydantic v2 and pytest. FastAPI and Postgres come later.
