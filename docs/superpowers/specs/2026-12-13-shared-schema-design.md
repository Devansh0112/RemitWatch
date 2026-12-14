# RemitWatch shared schema: design

Date: 2026-12-13
Status: ready for approval. All open questions resolved.

## Intent

One schema module that two builds use in parallel afterward:

1. **Extraction service:** messy EOB text → typed remittance with a source span on
   every extracted value.
2. **Deterministic matcher:** finds denials with no LLM, reading plain values only.

The schema exists so those two builds can't drift apart, and so every value an AI
extracts can be checked mechanically against the document it came from. RemitWatch
is a trust layer for AI claim-denial tools: a value without proof of where it came
from is the failure we're guarding against.

Synthetic data only.

## Goals

- Plain models the matcher reads: `Remittance`, `RemitLine`, `Adjustment`
  (835 side) and `Claim`, `ClaimLine` (837 side). These already exist in
  `remitwatch/models.py` and are extended, not replaced.
- An extraction layer: `Span`, `Extracted[T]`, and mirror models whose
  `to_plain()` returns the plain models.
- Reference tables (CARC, RARC, payer) behind one `ReferenceData` interface.
- Tests: (a) all 50 golden records load into the plain models, (b) an
  extracted remittance round-trips to the plain model.

## Non-goals

- The extraction service and the matcher themselves.
- Postgres. The reference interface keeps it possible later; nothing is built for it now.
- Line matching by line control number or CPT + date + amount. `line_number`
  (position) stays a simplification for now (see "Deferred").
- Patient-facing EOBs. They often print no CARC or RARC codes, only plain-language
  notes ("see note A"). The extraction service targets provider-facing remittances
  (835s and the paper remittances a billing office reads). A patient EOB without
  codes is rejected with a reason, never half-processed.
- Official X12 code descriptions and effective dates. Fields exist, values are
  short labels in our own words and empty dates until loaded from the X12 lists.

## Anti-goals (would make this a failure even if it works)

- The matcher ever reading a span, or needing the extraction layer to run.
- An extracted value that came from the text but has no span, passing validation.
- An AI-produced label deciding a matcher rule (e.g. the extractor labeling a RARC
  "alert").
- Patient names or demographics on any claim, remittance, or extraction model.
- Money as float anywhere.
- A value that wasn't printed being treated as zero. `None` (not printed) and
  `0.00` (printed as zero) are different facts.

## Constraints (already decided)

- Matcher reads plain values, never spans. Spans are for audit and proof.
- Money is `Decimal` (max 12 digits, 2 places), serialized as a string.
- Minimum necessary: claims and remittances reference patients by `patient_ref`
  only. Names live only in `patients.json` / `Patient`, which neither build uses.
- Group codes: CO, PR, OA, PI, CR. CARC, optional RARCs, amount.
- Alert RARCs never explain a denial on their own.
- Appeal window is set per payer.
- Golden data is never hand-edited: change `scripts/generate_golden.py`, then
  `make data && make test`.

## Approaches considered

### Where RARCs live
- **A. On the line, beside adjustments (picked).** Matches X12: CAS (adjustments)
  and LQ (remarks) are siblings under a service line, with no stated link between
  them. Pairing a remark to a denial is a matcher rule, not a document fact.
- B. Inside each adjustment. The extractor would have to invent a link the
  document doesn't state, which no span could prove.
- C. Both. Two places to check that can disagree.

### Remittance header
- **Required `payer_id` and `remit_date` (picked, already done).** Every real 835
  states both; the appeal deadline needs both.
- Optional fields: the matcher would have to handle a remittance with no deadline.
- Look up through the claim: couples the matcher to claims, and still no date.

### Extraction layer shape
- **1. Hand-written mirror models with `Extracted[T]` per field (picked).** Typed;
  a value read from text without a span fails validation. Matches how commercial
  document-AI services return fields (value + raw text + location, nested).
  Cost: each model exists twice; a drift test guards it.
- 2. Generated mirrors via `create_model`. Same data, but invisible to the editor
  and type checker; not worth it for ~4 models.
- 3. Plain model + side table of `{path: Span}`. Least code, but nothing enforces
  a span per value, and a mistyped path fails silently.

### Fields the EOB doesn't print
Real remittances leave some fields out: the allowed amount is often blank or "—" on
denied lines, and the payer claim control number is often absent.
- 1. Reject the document. Real remittances fail over fields the matcher doesn't use.
- **2. Explicit `None` for "not printed" on the fields that really go missing
  (picked).** Everything the matcher depends on stays required. Starting strict and
  loosening only with evidence is the cheap direction: making a field optional later
  breaks nothing, making it required later breaks stored data and callers.
- 3. `Derived[T]`, a filled-in value plus the reason. Reintroduces values the
  document never stated, which is what RemitWatch exists to prevent.

### Reference tables
- **A. JSON data files shipped in the package, loaded through typed models behind a
  `ReferenceData` interface (picked).** Code lists are data, owned and updated on
  a different cadence from code; each file maps to a Postgres table later.
- B. Python constants. Simplest, but every code-list update is a code change.

## Design

### Module layout

| File | Holds |
|---|---|
| `remitwatch/models.py` | Plain models (existing, changed as below). |
| `remitwatch/extraction.py` | `Span`, `Extracted[T]`, `ExtractedRemittance`, `ExtractedRemitLine`, `ExtractedAdjustment`. |
| `remitwatch/reference.py` | Table row models, `ReferenceData`, `load_reference_data()`, `UnknownCode`. |
| `remitwatch/refdata/carc.json`, `rarc.json`, `payers.json` | The tables. Shipped as package data (`importlib.resources`), not under top-level `data/`, so they exist after install. |

### Plain model changes (`models.py`)

- `GroupCode` gains `"CR"`.
- `RemitLine.rarcs: list[RarcCode]`: codes only, as on a real 835. The `Rarc`
  model (code + kind) is removed; `kind` comes from the RARC table. Storing it in
  both places would let them disagree.
- `Remittance` keeps `payer_id` and `remit_date` (added already).
- Not-printed fields become nullable: `RemitLine.allowed_amount: Money | None` and
  `Remittance.payer_claim_control_number: str | None`. Every other field stays
  required. The golden data always has both, so it is unaffected.
- `CARC_CATEGORY` moves into `carc.json`. `DenialCategory` and `ClaimStatus` stay
  as `Literal` types in `models.py` (they are part of the answer key's shape).
- **Per-line review.** `Remittance.lines_in_review: list[int] = []` holds the line
  numbers sent to review. `lines` holds only ready lines. A validator requires
  `lines` or `lines_in_review` to be non-empty, and no line number may appear in
  both. Golden data never has lines in review, so it is unaffected (the field is
  omitted from the generated JSON or written as `[]`; the builder picks, keeping
  regeneration byte-identical for 1-50 apart from that).
- `ClaimStatus` gains `"waiting_on_review"`: the matcher's status for a claim with
  any line in review. The answer key never uses it.
- Names: `ClaimLine` = 837 billed line, `RemitLine` = 835 line. Unchanged.
- Loading a remittance does **not** check codes against the tables. The schema
  records what the document says; an unknown code is the matcher's problem (it
  gets `UnknownCode` from a lookup). This keeps malformed real-world 835s loadable,
  same as the existing balancing rule.

### Extraction layer (`extraction.py`)

```python
class Span(BaseModel):           # where a value came from in the source text
    kind: Literal["span"] = "span"
    start: int                   # >= 0, character offset
    end: int                     # exclusive, > start
    text: str                    # exact characters, len(text) == end - start
    def verify(self, source: str) -> bool:  # source[start:end] == text

class ReviewerEntry(BaseModel):  # value typed in by a person during review
    kind: Literal["reviewer"] = "reviewer"
    reviewer_id: str             # staff ID, never a name
    entered_at: datetime         # timezone-aware
    note: str | None = None      # optional reason, e.g. "code on page 2"

class Extracted(BaseModel, Generic[T]):
    value: T                     # normalized ("$1,450.00" -> Decimal("1450.00"))
    proof: Span | ReviewerEntry  # discriminated on `kind`
```

**Reviewer-entered values (decided 2026-12-14).** When a person fixes a line in
review, the values they type have no span. They get a `ReviewerEntry` proof
instead, so every value still says where it came from. `verify(source)` checks
only `Span` proofs and skips `ReviewerEntry` ones. A helper counts how many values
on a remittance came from a reviewer, for audit and for review-rate reporting.
Once a reviewed line validates, it moves from `lines_in_review` to `lines`.
`to_plain()` drops all proofs the same way, so the matcher can't tell the
difference and doesn't need to.

Mirror models, one per plain 835 model:

| Plain field | Extracted model field | Why |
|---|---|---|
| `Remittance.claim_id` | `Extracted[str]` | Printed (account / claim number). |
| `Remittance.payer_id` | `Extracted[str]` | Span text is the payer name as printed ("Northwind Health"); value is the normalized id via the payer table's names. |
| `Remittance.remit_date` | `Extracted[date]` | Printed. |
| `Remittance.payer_claim_control_number` | `Extracted[str] \| None` | Printed when present; `None` = not printed. |
| `RemitLine.line_number` | plain `int` | Not in the text: the line's position. |
| `RemitLine.cpt`, `billed_amount`, `paid_amount` | `Extracted[...]` | Printed. |
| `RemitLine.allowed_amount` | `Extracted[Money] \| None` | Often blank on denied lines; `None` = not printed. |
| `RemitLine.adjustments` | `list[ExtractedAdjustment]` | |
| `RemitLine.rarcs` | `list[Extracted[RarcCode]]` | Code only; kind is a lookup, never extracted. |
| `Adjustment.group_code`, `carc`, `amount` | `Extracted[...]` | Printed. |

**What `source` is (builder's call, from the review):** the exact Python `str` the
extraction service was given to read, after any PDF-to-text / OCR / cleanup. Never
the raw file. Span offsets are Python string indices (code points). The hash is
SHA-256 of `source.encode("utf-8")`, computed only through a shared
`source_hash(text)` helper in `extraction.py` so both builds compute it the same way.

`ExtractedRemittance` also carries `source_sha256: str`, the SHA-256 of the
source text the spans point into, so a span can only be verified against the exact
document it was made from. It is dropped by `to_plain()`.

Rules:
- Every field read from the text is `Extracted[T]` and required, except the two
  not-printed fields above, which are `Extracted[T] | None`. A value is either
  proven by a span or openly missing, never invented.
- **`None` is never zero.** No code may default a missing amount to `0.00`. Any
  calculation that needs `allowed_amount` must handle `None` explicitly.
- **Review is per line, and names the problems.** `ExtractedRemittance` has
  `lines: list[ExtractedRemitLine]` (ready) and
  `lines_in_review: list[LineInReview]`, where
  `LineInReview(line_number: int, problems: list[str])`. A line goes to review when
  it fails validation (a required field missing, e.g. `adjustments.0.carc`) or one
  of its spans fails `verify`. The extraction service builds each line separately
  and turns its validation errors into `problems`. `to_plain()` maps
  `lines_in_review` to the plain list of line numbers; the problems stay in the
  extraction layer for the review queue. Review rates can be tracked per payer (a
  jump usually means a payer changed its EOB layout).
- **Header problems send the whole EOB to review.** If `claim_id`, `payer_id` or
  `remit_date` is missing, any header span fails, or `source_sha256` doesn't match,
  there is no remittance: the whole document goes to review with its problems.
- A shared helper `apply_verification(extracted, source)` runs `verify`, moves
  lines with failing spans into `lines_in_review` with their failing paths as
  problems, and reports header failures, so both services route the same way. A field not read
  from the text (`line_number`) is plain, with a comment saying where it comes from.
- **`assemble(header, lines, source)` is the extraction service's only entry point.**
  It accepts Span proofs only: a reviewer proof on a line sends that line to review
  (`<path>: reviewer entry not allowed from extraction`), in the header it sends the
  whole EOB to review. A line that is not an object, has no valid `line_number`, or
  repeats a line number becomes a header problem; it never raises.
  Duplicate line numbers are rejected by both `Remittance` and `ExtractedRemittance`
  (within `lines`, within `lines_in_review`, and across them).
- **`resolve_review(extracted, line, source)` is the reviewers' only entry point**
  and the only place a reviewer proof may enter. It checks the source hash and that
  every Span proof in the reviewed line verifies, raising `ValueError` otherwise.
- `to_plain()` on each mirror model returns the plain model, dropping spans.
  Plain-model validation still runs, so an extracted value that breaks a plain rule
  fails there too.
- `ExtractedRemittance.verify(source)`: checks `source_sha256` matches and every
  span's `verify(source)` passes. Returns the list of failing field paths (empty
  = all good) rather than raising, so a caller can report every problem at once.
  Checking that `span.text` normalizes to `value` is the extraction service's job
  (it owns normalization), not the schema's.

### Reference tables (`reference.py` + `refdata/`)

Each file: `{"version": "<YYYY-MM-DD>", "rows": [...]}`, validated on load
(`extra="forbid"`, unique keys). A bad file fails at load, never mid-match.

| Table | Row fields |
|---|---|
| CARC | `code`, `label`, `category: DenialCategory | None`, `valid_from: date | None`, `valid_to: date | None` |
| RARC | `code`, `kind: "alert" | "supplemental"`, `label`, `valid_from`, `valid_to` |
| Payer | `payer_id`, `names: list[str]` (as printed on EOBs), `appeal_window_days`, `timely_filing_days` |

Initial rows: every code in the golden set (CARC 1, 2, 3, 11, 16, 18, 27, 29, 45,
50, 97, 197; RARC M80, N290, MA01, MA18) and the three payers. Timely-filing days
move from the generator's `FILING_LIMIT_DAYS` into `payers.json` (ACME 180,
BLUEPEAK 90, NORTHWIND 365); the generator reads them from the table so there is one
source. Appeal windows are invented for the synthetic payers.

Interface:

```python
ref = load_reference_data()                 # validates all three files once
ref.carc("97", on=remit_date)  -> CarcInfo
ref.rarc("M80", on=remit_date) -> RarcInfo
ref.payer("PAYER-NORTHWIND")   -> PayerInfo
ref.payer_by_name("Northwind Health") -> PayerInfo
ref.versions                   -> {"carc": "...", "rarc": "...", "payers": "..."}
```

- Unknown code, or a code outside its valid dates on `on`, raises `UnknownCode`.
  Empty `valid_from` / `valid_to` mean "no limit known". Both ends are inclusive
  (X12 stop dates are). Callers pass `on=remit_date` (builder's call, from the review).
- `payer_by_name` matches a printed name ignoring case and collapsing whitespace;
  otherwise exact. `payers.json` lists every printed form it should accept. Loading
  rejects a name (after that folding) listed under two payers. Normalization of
  variants beyond that is the extractor's job (builder's call, from the review).
- `ReferenceData` is passed into the matcher as an argument, never read from a
  global, so the matcher stays a pure function and tests can pass a small fake table.
- Each file's `version` lets a matcher result record which tables produced it.

### Golden data changes

Regenerate via the generator (never hand-edit):
- `remittances.json`: `rarcs` becomes a list of codes.
- The generator gets `kind` from the RARC table where it needs it (answer key:
  supplemental RARCs only) and filing limits from the payer table.
- `expected.json`, `claims.json`, `patients.json`: unchanged.
- Integrity tests that read `x.kind` look it up in the RARC table instead.
- README notes the new RARC shape.

### Tests (`tests/test_schema.py`)

1. All 50 golden claims, remittances, and the answer key load into the plain models.
2. Round-trip: a small hand-written EOB text for one golden claim with a denial and
   a supplemental RARC (CLM-0019), its `ExtractedRemittance` with spans found by
   locating each value in that text; `to_plain()` equals the golden `Remittance`,
   and `verify(source)` returns no failures.
3. Not printed: an EOB text with no allowed amount on a denied line extracts with
   `allowed_amount=None`, round-trips to a plain line with `allowed_amount=None`
   (not `0.00`).
3a. Per-line review: a two-line EOB based on CLM-0008 whose line 2 has no CARC
   ends with line 1 ready and line 2 in review with a problem naming the CARC;
   `to_plain()` gives one line and `lines_in_review == [2]`. A line whose span
   doesn't match the source is moved to review by `apply_verification`. A missing
   `payer_id` or a wrong `source_sha256` sends the whole EOB to review. A plain
   remittance with no lines and no lines in review fails validation.
4. A span that doesn't match the source, or the wrong `source_sha256`, is reported
   by `verify`.
5. An extracted field with no proof fails validation.
5a. Reviewer entries: a CARC filled in with a `ReviewerEntry` validates,
    `verify(source)` skips it, the reviewer count is 1, the reviewed line moves
    from review to ready, and `to_plain()` gives the same plain line as a span-proven
    one would. A `ReviewerEntry` with a naive datetime fails validation.
6. Drift: each mirror model has exactly the plain model's field names
   (plus `source_sha256` on the remittance).
7. Reference: all three files load; every CARC, RARC, and payer in the golden set is
   in the tables; MA01 and MA18 are alerts, M80 and N290 supplemental; an unknown
   code raises `UnknownCode`; a code outside its valid dates raises `UnknownCode`
   (using a small fake table).

## Deferred (decided to do later, not forgotten)

- Line matching by line control number (`REF*6R`) or CPT + date + amount.
- Loading official X12 descriptions and effective dates into the tables.
- Span extras real systems use: confidence, page, several text pieces per value.
- Postgres.

## Left to the builder

- Exact helper names and error messages.
- How the round-trip test's EOB text is laid out (any plausible plain-text EOB).
- Labels in the code tables (short, our own words).
