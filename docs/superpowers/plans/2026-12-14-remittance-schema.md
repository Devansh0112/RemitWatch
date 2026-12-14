# Remittance Schema Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the schema shared by the extraction service and the denial matcher: reference tables, plain models, the extraction layer with proof on every value, and per-line review routing.

**Architecture:** Three modules in the `remitwatch` package. `reference.py` loads versioned code and payer tables shipped as package data. `models.py` holds the plain models the matcher reads. `extraction.py` mirrors the 835 models with `Extracted[T]` (value + proof), verifies spans against the source text, and routes failing lines to review. The golden dataset is regenerated to the new remittance shape.

**Tech Stack:** Python 3.11+, Pydantic v2 (installed 2.14), pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-13-shared-schema-design.md` (build spec) and `docs/design/remittance-schema.md` (design doc). Read both.

## Global Constraints

- Work on a new branch `schema-build` off `main`. Do not push.
- Run tests with `.venv/bin/python -m pytest -q`. Regenerate golden data with `make data PY=.venv/bin/python`. Never hand-edit `data/golden/*.json`.
- Every model subclasses the existing `_Strict` base (`extra="forbid"`).
- Money is the existing `Money` type (`Decimal`, max 12 digits, 2 decimal places). Never float.
- No patient names or demographics on any claim, remittance or extraction model.
- `models.py` must not import `reference.py` or `extraction.py` (no import cycles).
- Reference table `version` for all three files: `"2026-12-14"`.
- Every commit message ends with the line `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Money with too many decimals** (`"150.005"`) must be refused in both the plain and the extracted models, not rounded. Test in Task 2 and Task 3.
2. **Malformed spans** (end not after start, text length not matching end minus start, negative start) must fail validation, not fail later during verify. Test in Task 3.
3. **Non-ASCII text in an EOB** (an em dash in a column, an accented name) must not shift span offsets. Offsets are Python string indices. Test in Task 4.
4. **A line number both ready and in review** must be refused by the plain and extracted remittance. Test in Task 2.
5. **Payer names printed with odd case or spacing** (`"  NORTHWIND   health "`) must resolve, and the same folded name under two payers must be refused at load. Test in Task 1.

---

### Task 1: Reference tables

**Files:**
- Create: `remitwatch/reference.py`
- Create: `remitwatch/refdata/carc.json`, `remitwatch/refdata/rarc.json`, `remitwatch/refdata/payers.json`
- Modify: `pyproject.toml` (add `[tool.setuptools.package-data]` `remitwatch = ["refdata/*.json"]`)
- Test: `tests/test_reference.py`

**Interfaces:**
- Consumes: `DenialCategory` from `remitwatch.models`.
- Produces:
  - `class UnknownCode(LookupError)`
  - `CarcInfo(code: str, label: str, category: DenialCategory | None, valid_from: date | None = None, valid_to: date | None = None)`
  - `RarcInfo(code: str, kind: Literal["alert", "supplemental"], label: str, valid_from: date | None = None, valid_to: date | None = None)`
  - `PayerInfo(payer_id: str, names: list[str] (min 1), appeal_window_days: int (>= 1), timely_filing_days: int (>= 1))`
  - `CarcTable`, `RarcTable`, `PayerTable`, each `(version: str matching ^\d{4}-\d{2}-\d{2}$, rows: list[...])`. Validators reject duplicate `code` / `payer_id`. `PayerTable` also rejects a folded name listed under two payers.
  - `ReferenceData(carc: CarcTable, rarc: RarcTable, payers: PayerTable)` with methods `carc(code: str, *, on: date) -> CarcInfo`, `rarc(code: str, *, on: date) -> RarcInfo`, `payer(payer_id: str) -> PayerInfo`, `payer_by_name(name: str) -> PayerInfo`, and property `versions -> dict[str, str]` keyed `"carc"`, `"rarc"`, `"payers"`.
  - `load_reference_data() -> ReferenceData`, reading `importlib.resources.files("remitwatch") / "refdata"`.
  - Name folding: `" ".join(name.split()).casefold()`.
  - Date window: inclusive on both ends. `None` means no limit. Outside the window or unknown code raises `UnknownCode`.

**Table contents** (labels are short, our own words):

| CARC | category | label |
|---|---|---|
| 1 | null | Deductible |
| 2 | null | Coinsurance |
| 3 | null | Copay |
| 11 | coding_mismatch | Diagnosis does not support the procedure |
| 16 | missing_info | Claim is missing information needed to process it |
| 18 | duplicate | Duplicate claim or service |
| 27 | eligibility | Service after coverage ended |
| 29 | timely_filing | Filing deadline has passed |
| 45 | null | Charge exceeds the contracted amount |
| 50 | medical_necessity | Payer does not consider it medically necessary |
| 97 | bundling | Paid as part of another service |
| 197 | prior_auth | Prior authorization missing |

| RARC | kind | label |
|---|---|---|
| M80 | supplemental | Not covered when done with another service the same day |
| N290 | supplemental | Rendering provider identifier missing or invalid |
| MA01 | alert | Notice of appeal rights |
| MA18 | alert | Claim forwarded to the patient's supplemental insurer |

| payer_id | names | appeal_window_days | timely_filing_days |
|---|---|---|---|
| PAYER-ACME | ["Acme Health Plan"] | 120 | 180 |
| PAYER-BLUEPEAK | ["BluePeak Insurance"] | 60 | 90 |
| PAYER-NORTHWIND | ["Northwind Health"] | 180 | 365 |

All `valid_from` / `valid_to` are null in the shipped files.

- [ ] **Step 1: Create branch**

Run: `git switch -c schema-build`

- [ ] **Step 2: Write the failing tests in `tests/test_reference.py`**

```python
D = date(2025, 6, 16)

def test_tables_load_with_versions():
    assert load_reference_data().versions == {"carc": "2026-12-14", "rarc": "2026-12-14", "payers": "2026-12-14"}

def test_tables_ship_in_package():
    assert (resources.files("remitwatch") / "refdata" / "carc.json").is_file()

def test_rarc_kinds():
    ref = load_reference_data()
    assert [ref.rarc(c, on=D).kind for c in ["MA01", "MA18", "M80", "N290"]] == ["alert", "alert", "supplemental", "supplemental"]

def test_carc_categories():
    ref = load_reference_data()
    assert ref.carc("97", on=D).category == "bundling"
    assert ref.carc("45", on=D).category is None
    assert {c: ref.carc(c, on=D).category for c in ["197","50","29","27","18","16","11"]} == {
        "197": "prior_auth", "50": "medical_necessity", "29": "timely_filing",
        "27": "eligibility", "18": "duplicate", "16": "missing_info", "11": "coding_mismatch"}

def test_payers():
    ref = load_reference_data()
    assert [ref.payer(p).timely_filing_days for p in ["PAYER-ACME", "PAYER-BLUEPEAK", "PAYER-NORTHWIND"]] == [180, 90, 365]
    assert ref.payer_by_name("  NORTHWIND   health ").payer_id == "PAYER-NORTHWIND"

def test_unknown_lookups_raise():
    ref = load_reference_data()
    for call in [lambda: ref.carc("999", on=D), lambda: ref.rarc("N999", on=D),
                 lambda: ref.payer("PAYER-NOPE"), lambda: ref.payer_by_name("Nobody")]:
        with pytest.raises(UnknownCode):
            call()

def test_valid_dates_are_inclusive():  # fake table
    row = CarcInfo(code="900", label="x", category=None, valid_from=date(2020, 1, 1), valid_to=date(2020, 12, 31))
    ref = ReferenceData(carc=CarcTable(version="2026-12-14", rows=[row]),
                        rarc=RarcTable(version="2026-12-14", rows=[]),
                        payers=PayerTable(version="2026-12-14", rows=[]))
    assert ref.carc("900", on=date(2020, 12, 31)).code == "900"
    assert ref.carc("900", on=date(2020, 1, 1)).code == "900"
    for d in [date(2019, 12, 31), date(2021, 1, 1)]:
        with pytest.raises(UnknownCode):
            ref.carc("900", on=d)

def test_duplicate_code_rejected():
    row = CarcInfo(code="97", label="x", category="bundling")
    with pytest.raises(ValidationError):
        CarcTable(version="2026-12-14", rows=[row, row])

def test_same_payer_name_under_two_payers_rejected():
    with pytest.raises(ValidationError):
        PayerTable(version="2026-12-14", rows=[
            PayerInfo(payer_id="A", names=["Acme Health"], appeal_window_days=1, timely_filing_days=1),
            PayerInfo(payer_id="B", names=[" ACME  health"], appeal_window_days=1, timely_filing_days=1)])
```

- [ ] **Step 3: Run to see them fail**

Run: `.venv/bin/python -m pytest tests/test_reference.py -q`
Expected: FAIL, `ModuleNotFoundError: remitwatch.reference`

- [ ] **Step 4: Implement `remitwatch/reference.py`, the three JSON files and the `pyproject.toml` package-data entry**

JSON files have the shape `{"version": "2026-12-14", "rows": [...]}`, keys sorted, two-space indent, trailing newline.

- [ ] **Step 5: Run to see them pass**

Run: `.venv/bin/python -m pytest -q`
Expected: all tests pass (12 existing + 9 new).

- [ ] **Step 6: Commit**

```bash
git add remitwatch/reference.py remitwatch/refdata pyproject.toml tests/test_reference.py
git commit -m "Add versioned reference tables for codes and payers"
```

---

### Task 2: Plain model changes and golden regeneration

**Files:**
- Modify: `remitwatch/models.py`
- Modify: `scripts/generate_golden.py`
- Modify: `tests/test_golden_integrity.py`
- Modify: `data/golden/README.md`
- Regenerate: `data/golden/*.json`
- Test: `tests/test_schema.py` (create)

**Interfaces:**
- Consumes: `load_reference_data`, `ReferenceData` from Task 1.
- Produces (in `models.py`):
  - `GroupCode = Literal["CO", "PR", "OA", "PI", "CR"]`
  - `RemitLine.allowed_amount: Money | None` (required key, may be null)
  - `RemitLine.rarcs: list[RarcCode]` (codes only). The `Rarc` class is deleted.
  - `Remittance.payer_claim_control_number: str | None` (required key, may be null)
  - `Remittance.lines: list[RemitLine] = []` and `Remittance.lines_in_review: list[int] = []`, with a model validator: at least one of the two is non-empty, and no line number appears in both.
  - `ClaimStatus` gains `"waiting_on_review"`.
  - `CARC_CATEGORY` is deleted. The generator uses `ref.carc(code, on=...).category`.

**Generator changes:**
- `LineSpec.rarcs: list[str]` (codes). Change every `("M80", "supplemental")` style tuple to the bare code.
- Replace `FILING_LIMIT_DAYS[payer]` with `ref.payer(payer).timely_filing_days`. Load `ref = load_reference_data()` once in `main()` and pass it where needed.
- Answer key: supplemental RARCs are `[c for c in ls.rarcs if ref.rarc(c, on=remit_date_for(spec)).kind == "supplemental"]`. Category is `ref.carc(carc, on=remit_date_for(spec)).category`.
- `expected.json`, `claims.json` and `patients.json` must come out byte-identical to today. `remittances.json` changes only in the `rarcs` shape and the added `"lines_in_review": []`.

- [ ] **Step 1: Write the failing tests in `tests/test_schema.py`**

```python
def test_golden_loads_into_plain_models(remits, claims, key):
    assert len(remits) == len(claims) == 50 and key.summary.claims == 50
    assert all(r.lines_in_review == [] for r in remits)
    assert all(isinstance(c, str) for r in remits for l in r.lines for c in l.rarcs)

def test_golden_codes_and_payers_are_in_tables(remits):
    ref = load_reference_data()
    for r in remits:
        ref.payer(r.payer_id)
        for l in r.lines:
            for a in l.adjustments:
                ref.carc(a.carc, on=r.remit_date)
            for c in l.rarcs:
                ref.rarc(c, on=r.remit_date)

def test_remittance_needs_lines_or_review(): ...  # lines=[], lines_in_review=[] -> ValidationError
def test_line_cannot_be_ready_and_in_review(): ...  # line 1 in lines and lines_in_review=[1] -> ValidationError
def test_allowed_amount_none_is_not_zero(): ...  # allowed_amount=None loads as None; omitting the key -> ValidationError
def test_money_rejects_three_decimals(): ...  # billed_amount="150.005" -> ValidationError
def test_group_code_cr_accepted(): ...  # Adjustment(group_code="CR", carc="45", amount="1.00") validates
```

Fixtures `remits`, `claims`, `key` load from `data/golden/` the same way `tests/test_golden_integrity.py` does.

- [ ] **Step 2: Run to see them fail**

Run: `.venv/bin/python -m pytest tests/test_schema.py -q`
Expected: FAIL (rarcs are objects, `lines_in_review` unknown, `"CR"` rejected).

- [ ] **Step 3: Change `models.py`, update the generator, then regenerate**

Run: `make data PY=.venv/bin/python`
Expected: `wrote 50 patients, 50 claims, 50 remittances; key: 41 paid, 1 partially_paid, 8 denied (9 denied lines)`

Then: `git diff --stat data/golden/` shows only `remittances.json` changed.

- [ ] **Step 4: Update `tests/test_golden_integrity.py`**

Add a module fixture `ref = load_reference_data()`. Replace `x.kind == "supplemental"` / `"alert"` checks with `ref.rarc(code, on=r.remit_date).kind`, iterating codes instead of objects. In `data/golden/README.md`, add one line under Files: remittance `rarcs` are codes only, and whether a remark is an alert comes from `remitwatch/refdata/rarc.json`.

- [ ] **Step 5: Run all tests**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass, including `test_regeneration_is_byte_identical`.

- [ ] **Step 6: Commit**

```bash
git add remitwatch/models.py scripts/generate_golden.py tests/test_golden_integrity.py tests/test_schema.py data/golden
git commit -m "Store remark codes only, add review fields, read code meanings from tables"
```

---

### Task 3: Extraction layer

**Files:**
- Create: `remitwatch/extraction.py`
- Create: `tests/eob_fixtures.py`
- Test: `tests/test_extraction.py`

**Interfaces:**
- Consumes: `Adjustment`, `RemitLine`, `Remittance`, `Money`, `GroupCode`, `CarcCode`, `RarcCode`, `CptCode` from `models.py`. `load_reference_data` for payer name lookup in tests.
- Produces (in `extraction.py`):
  - `source_hash(text: str) -> str`: lowercase hex SHA-256 of `text.encode("utf-8")`.
  - `Span(kind: Literal["span"] = "span", start: int (>= 0), end: int, text: str)`. Validator: `end > start` and `len(text) == end - start`. Method `verify(source: str) -> bool` returns `source[start:end] == text`.
  - `ReviewerEntry(kind: Literal["reviewer"] = "reviewer", reviewer_id: str, entered_at: AwareDatetime, note: str | None = None)`
  - `Proof = Annotated[Span | ReviewerEntry, Field(discriminator="kind")]`
  - `Extracted(BaseModel, Generic[T])` with `value: T`, `proof: Proof`, `extra="forbid"`.
  - `ExtractedAdjustment(group_code: Extracted[GroupCode], carc: Extracted[CarcCode], amount: Extracted[Money])`, `to_plain() -> Adjustment`
  - `ExtractedRemitLine(line_number: int (>= 1), cpt: Extracted[CptCode], billed_amount: Extracted[Money], allowed_amount: Extracted[Money] | None (required key), paid_amount: Extracted[Money], adjustments: list[ExtractedAdjustment] = [], rarcs: list[Extracted[RarcCode]] = [])`, `to_plain() -> RemitLine`
  - `LineInReview(line_number: int (>= 1), problems: list[str] (min 1))`
  - `ExtractedRemittance(claim_id: Extracted[str], payer_id: Extracted[str], remit_date: Extracted[date], payer_claim_control_number: Extracted[str] | None (required key), lines: list[ExtractedRemitLine] = [], lines_in_review: list[LineInReview] = [], source_sha256: str (^[0-9a-f]{64}$))`. Same lines/review validator as the plain `Remittance`. `to_plain() -> Remittance` maps `lines_in_review` to their line numbers.
- Produces (in `tests/eob_fixtures.py`):
  - `EOB_CLM_0019: str`, a plain-text provider remittance for CLM-0019 (payer printed "Acme Health Plan", remit date printed `06/16/2025`, PCN `PCN0019958466`, patient `SYN-Avery Silva`, one line 99213, billed `$150.00`, allowed `$0.00`, paid `$0.00`, adjustment `CO` `97` `$150.00`, remark `M80`).
  - `EOB_CLM_0019_NO_ALLOWED: str`, the same with the allowed column printed as `—`.
  - `EOB_CLM_0008: str` (payer "BluePeak Insurance", `08/14/2025`, PCN `PCN0008159506`, patient `SYN-Emerson Larsen`). Line 1: 99214, billed `$220.00`, allowed `$131.00`, paid `$101.00`, `CO 45 $89.00`, `PR 3 $30.00`. Line 2: 82306, billed `$68.00`, allowed `$0.00`, paid `$0.00`, and the reason code column left blank, amount `$68.00`.
  - `span(source: str, needle: str, nth: int = 0) -> dict`: the `nth` occurrence of `needle`, as `{"kind": "span", "start": i, "end": i + len(needle), "text": needle}`.
  - `extracted_clm_0019(source: str = EOB_CLM_0019) -> ExtractedRemittance` building the extracted remittance with spans found by `span()`. Value for `payer_id` is `load_reference_data().payer_by_name("Acme Health Plan").payer_id`.

- [ ] **Step 1: Write the failing tests in `tests/test_extraction.py`**

```python
def test_round_trip_matches_golden(golden_remits):
    assert extracted_clm_0019().to_plain() == golden_remits["CLM-0019"]

def test_not_printed_allowed_stays_none():
    plain = extracted_clm_0019_no_allowed().to_plain()   # built in eob_fixtures with allowed_amount=None
    assert plain.lines[0].allowed_amount is None

def test_value_without_proof_fails():
    with pytest.raises(ValidationError):
        Extracted[Money].model_validate({"value": "1.00"})

def test_money_rejects_three_decimals():
    with pytest.raises(ValidationError):
        Extracted[Money].model_validate({"value": "1.005", "proof": {"kind": "span", "start": 0, "end": 5, "text": "1.005"}})

@pytest.mark.parametrize("bad", [
    {"start": 5, "end": 5, "text": ""}, {"start": 0, "end": 3, "text": "ab"}, {"start": -1, "end": 1, "text": "ab"}])
def test_malformed_spans_fail(bad):
    with pytest.raises(ValidationError):
        Span(**bad)

def test_reviewer_entry_needs_timezone():
    with pytest.raises(ValidationError):
        ReviewerEntry(reviewer_id="STAFF-07", entered_at=datetime(2026, 12, 14, 10, 0))

def test_mirror_fields_match_plain():
    assert set(ExtractedAdjustment.model_fields) == set(Adjustment.model_fields)
    assert set(ExtractedRemitLine.model_fields) == set(RemitLine.model_fields)
    assert set(ExtractedRemittance.model_fields) == set(Remittance.model_fields) | {"source_sha256"}

def test_source_hash():
    assert source_hash("abc") == hashlib.sha256(b"abc").hexdigest()
```

Add `extracted_clm_0019_no_allowed()` to `tests/eob_fixtures.py` alongside `extracted_clm_0019()`.

- [ ] **Step 2: Run to see them fail**

Run: `.venv/bin/python -m pytest tests/test_extraction.py -q`
Expected: FAIL, `ModuleNotFoundError: remitwatch.extraction`

- [ ] **Step 3: Implement `remitwatch/extraction.py` and `tests/eob_fixtures.py`**

- [ ] **Step 4: Run all tests**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add remitwatch/extraction.py tests/eob_fixtures.py tests/test_extraction.py
git commit -m "Add extraction layer with proof on every value"
```

---

### Task 4: Verification and per-line review

**Files:**
- Modify: `remitwatch/extraction.py`
- Modify: `LOG.md`
- Test: `tests/test_review.py`

**Interfaces:**
- Consumes: everything Task 3 produces, plus `tests/eob_fixtures.py`.
- Produces (in `extraction.py`):
  - `ExtractedRemittance.verify(source: str) -> list[str]`: dotted paths of every `Span` proof that fails, e.g. `"claim_id"`, `"lines.0.paid_amount"`, `"lines.0.adjustments.0.carc"`, `"lines.0.rarcs.0"`. Adds `"source_sha256"` when `source_hash(source)` differs. Skips `ReviewerEntry` proofs. Paths index into `lines` by list position.
  - `ExtractedRemittance.reviewer_entry_count() -> int`
  - Problem string format: `"<path relative to the line or header>: <message>"`. Span failure message `span does not match source`. Hash failure is exactly `"source_sha256: does not match source"`. Validation failures use Pydantic's `loc` joined with `.` and its `msg`.
  - `line_or_review(data: dict) -> ExtractedRemitLine | LineInReview`: validates one line. On `ValidationError` returns `LineInReview(line_number=data["line_number"], problems=[...])`.
  - `VerificationResult(remittance: ExtractedRemittance | None, header_problems: list[str] = [])`. `remittance is None` means the whole EOB goes to review.
  - `apply_verification(extracted: ExtractedRemittance, source: str) -> VerificationResult`: a hash mismatch or a failing header span returns `remittance=None` with header problems. Otherwise each line with a failing span moves to `lines_in_review` with its problems, and the rest stay ready.
  - `assemble(header: dict, lines: list[dict], source: str) -> VerificationResult`: sets `source_sha256 = source_hash(source)`, routes each line through `line_or_review`, validates the header (a `ValidationError` becomes `remittance=None` with header problems), then calls `apply_verification`. If every line ends up in review, the remittance still exists, with `lines=[]`.
  - `resolve_review(extracted: ExtractedRemittance, line: ExtractedRemitLine) -> ExtractedRemittance`: removes the matching `LineInReview`, inserts the line into `lines` in `line_number` order. Raises `ValueError` if that line number is not in review.

- [ ] **Step 1: Write the failing tests in `tests/test_review.py`**

```python
def test_clean_remittance_verifies():
    assert extracted_clm_0019().verify(EOB_CLM_0019) == []

def test_bad_span_is_reported():
    r = extracted_clm_0019()   # then shift lines[0].paid_amount.proof.start/end by +1 via model_copy
    assert "lines.0.paid_amount" in tampered.verify(EOB_CLM_0019)

def test_bad_line_span_moves_line_to_review():
    result = apply_verification(tampered, EOB_CLM_0019)
    assert result.remittance.lines == []
    assert result.remittance.lines_in_review == [LineInReview(line_number=1, problems=["paid_amount: span does not match source"])]
    assert result.remittance.to_plain().lines_in_review == [1]

def test_wrong_source_sends_whole_eob_to_review():
    result = apply_verification(extracted_clm_0019(), EOB_CLM_0008)
    assert result.remittance is None and result.header_problems == ["source_sha256: does not match source"]

def test_bad_header_span_sends_whole_eob_to_review(): ...  # claim_id span shifted -> remittance None, "claim_id: span does not match source"

def test_missing_carc_sends_only_that_line_to_review(golden_remits):
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008)
    r = result.remittance
    assert [l.line_number for l in r.lines] == [1]
    assert r.lines_in_review[0].line_number == 2
    assert any(p.startswith("adjustments.0.carc") for p in r.lines_in_review[0].problems)
    plain = r.to_plain()
    assert plain.lines_in_review == [2] and plain.lines == golden_remits["CLM-0008"].lines[:1]

def test_missing_payer_sends_whole_eob_to_review():
    header = {k: v for k, v in CLM_0008_HEADER.items() if k != "payer_id"}
    result = assemble(header, [CLM_0008_LINE_1], EOB_CLM_0008)
    assert result.remittance is None and any(p.startswith("payer_id") for p in result.header_problems)

def test_reviewer_fills_missing_carc(golden_remits):
    r = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008).remittance
    fixed = ExtractedRemitLine.model_validate(CLM_0008_LINE_2_REVIEWED)   # carc "50" with ReviewerEntry(reviewer_id="STAFF-07", entered_at=2026-12-14T10:00Z)
    done = resolve_review(r, fixed)
    assert done.lines_in_review == [] and [l.line_number for l in done.lines] == [1, 2]
    assert done.verify(EOB_CLM_0008) == [] and done.reviewer_entry_count() == 1
    assert done.to_plain().lines == golden_remits["CLM-0008"].lines

def test_resolve_review_rejects_line_not_in_review():
    with pytest.raises(ValueError):
        resolve_review(extracted_clm_0019(), extracted_clm_0019().lines[0])

def test_non_ascii_text_keeps_offsets():
    source = "Patient: SYN-Zoë Ito — Paid $12.00"
    s = span(source, "$12.00")
    assert Span(**s).verify(source)
```

`CLM_0008_HEADER`, `CLM_0008_LINE_1`, `CLM_0008_LINE_2_NO_CARC` and `CLM_0008_LINE_2_REVIEWED` are dicts added to `tests/eob_fixtures.py`, with spans found in `EOB_CLM_0008` via `span()`. The CARC in `CLM_0008_LINE_2_NO_CARC`'s adjustment is omitted.

- [ ] **Step 2: Run to see them fail**

Run: `.venv/bin/python -m pytest tests/test_review.py -q`
Expected: FAIL, `ImportError` for `apply_verification`.

- [ ] **Step 3: Implement the Task 4 interfaces in `remitwatch/extraction.py`**

`verify` walks the model recursively and checks every `Extracted` whose proof is a `Span`. Build paths from field names and list indexes.

- [ ] **Step 4: Run all tests**

Run: `.venv/bin/python -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Add a `LOG.md` entry dated 2026-12-14**

Three bullets in the existing format. Shipped: remittance schema (reference tables, plain models, extraction layer with proof, per-line review) and the design doc. Decided: per-line review, reviewer-entered values carry staff ID and time, high-level design docs carry no tech stack. Next: extraction service and matcher, in parallel.

- [ ] **Step 6: Commit**

```bash
git add remitwatch/extraction.py tests/eob_fixtures.py tests/test_review.py LOG.md
git commit -m "Verify spans and route failing lines to review"
```
