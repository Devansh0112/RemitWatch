# Denial Matcher Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the deterministic denial matcher, a pure function from a plain `Remittance` and a `ReferenceData` to a `MatchResult`, plus grading that reproduces `data/golden/expected.json` exactly.

**Architecture:** `remitwatch/matcher.py` holds the result models and `match_remittance`, which walks the 7 rules of the design doc in order with one small helper per step. `remitwatch/grading.py` turns results into the answer key's shape, compares them with `AnswerKey`, and builds a three level report (accuracy, totals, differences). No shared schema file changes.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest. No new dependencies.

**Spec:** `docs/design/denial-matcher.md`. Read it first. Rule numbers below refer to its "The rules, in order".

## Global Constraints

- Branch: the current worktree branch `claude/xenodochial-sutherland-bd4cc4`. Do not push.
- Set up the worktree's own venv once with `make venv` (the main checkout's `.venv` imports the main checkout's code, not this worktree's). Run tests with `.venv/bin/python -m pytest -q`.
- Do not edit `remitwatch/models.py`, `remitwatch/extraction.py`, `remitwatch/reference.py`, `remitwatch/refdata/*` or `data/golden/*`. If a task seems to need it, stop and ask.
- The matcher never reads a global or calls `load_reference_data()`. Tables arrive only as the `ref` argument. No clock, no randomness.
- Every new model subclasses `_Strict` from `remitwatch.models`. Money is `Money` (Decimal). Never float.
- Denial rule, verbatim: group code in `{"CO", "OA", "PI"}` and CARC `!= "45"`. PR and CR are never denials.
- Codes are looked up with `on=remittance.remit_date`.
- Reason strings, verbatim: `held for review by extraction`, `unknown payer {payer_id}`, `unknown reason code {carc}`, `unknown remark code {rarc}`. A line with several unknown codes joins them with `, ` in the order adjustments then remarks.
- List order follows the remittance. `lines_not_matched` is sorted by line number.
- Every commit message ends with the line `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A remittance with no ready lines, only lines in review** must give status `waiting_on_review`, no deadline, empty `lines`. Test in Task 3.
2. **The same denial twice on one line** (CO-97 twice) keeps both, in order. Test in Task 1.
3. **An unknown remark code on a fully paid line** still leaves the line not matched. Test in Task 2.
4. **A code in the table but outside its valid dates on the remit date** is unknown, not matched. Test in Task 2.
5. **Deadline across a month end and a leap day** (2024-01-01 plus 60 days is 2024-03-01). Test in Task 3.

---

### Task 1: Result models and matching one line

**Files:**
- Create: `remitwatch/matcher.py`
- Test: `tests/test_matcher.py`

**Interfaces:**
- Produces, in `remitwatch/matcher.py`:
  - `class MatchedDenial(_Strict)`: `group_code: GroupCode`, `carc: CarcCode`, `amount: Money`, `category: DenialCategory | None`
  - `class MatchedLine(_Strict)`: `line_number: int`, `denials: list[MatchedDenial]`, `remarks: list[RarcCode]` (supplemental), `alerts: list[RarcCode]`, `patient_responsibility: Money`
  - `class UnmatchedLine(_Strict)`: `line_number: int`, `reason: str`
  - `class MatchResult(_Strict)`: `claim_id: str`, `status: ClaimStatus`, `appeal_deadline: date | None`, `table_versions: dict[str, str]`, `lines: list[MatchedLine]`, `lines_not_matched: list[UnmatchedLine]`
  - `def is_denial(adj: Adjustment) -> bool`
  - `def match_line(line: RemitLine, ref: ReferenceData, on: date) -> MatchedLine | UnmatchedLine` (rules 2 to 5)

- [ ] **Step 1: Set up the venv.** Run `make venv`. Expected: `.venv/bin/python -m pytest -q` passes the existing suite.

- [ ] **Step 2: Write the failing tests** in `tests/test_matcher.py`. Use `load_reference_data()` as `ref` and `D = date(2025, 6, 16)`. Build lines with a small helper `line(adjs=[("CO","97","150.00")], rarcs=[], n=1)` that fills billed and paid amounts.
  - `test_denial_rule`: `is_denial` is True for CO-197, OA-18, PI-50 and False for CO-45, PR-1, PR-2, PR-3, CR-97.
  - `test_denied_line`: CO-97 150.00 with M80 gives `MatchedLine(line_number=1, denials=[MatchedDenial(group_code="CO", carc="97", amount=Decimal("150.00"), category="bundling")], remarks=["M80"], alerts=[], patient_responsibility=Decimal("0.00"))`.
  - `test_trap_line_is_paid`: CO-45 58.00, PR-2 18.40, MA18 gives `denials == []`, `remarks == []`, `alerts == ["MA18"]`, `patient_responsibility == Decimal("18.40")`.
  - `test_stacked_pr_adds_up`: PR-1 10.00 and PR-2 5.50 gives `patient_responsibility == Decimal("15.50")`.
  - `test_two_denials_kept`: CO-97 and CO-16 gives two denials with categories `bundling` and `missing_info`, in that order.
  - `test_same_denial_twice_kept`: CO-97 100.00 and CO-97 50.00 gives two denials in order.
  - `test_denial_without_category`: CO-3 gives one denial with `category is None`.
  - `test_supplemental_on_paid_line_stays`: CO-45 with N290 gives `denials == []`, `remarks == ["N290"]`.

- [ ] **Step 3: Run** `.venv/bin/python -m pytest tests/test_matcher.py -q`. Expected: FAIL, `ModuleNotFoundError: remitwatch.matcher`.

- [ ] **Step 4: Implement** the models, `is_denial` and `match_line` in `remitwatch/matcher.py`. In this task `match_line` may assume every code is known (Task 2 adds the unknown path). Patient responsibility is `sum` of PR amounts starting from `Decimal("0.00")`.

- [ ] **Step 5: Run** the same command. Expected: PASS. Then run the full suite. Expected: PASS.

- [ ] **Step 6: Commit** `remitwatch/matcher.py tests/test_matcher.py` with message `Add matcher result models and line rules`.

### Task 2: Unknown codes and passed-in tables

**Files:**
- Modify: `remitwatch/matcher.py`
- Test: `tests/test_matcher.py`

**Interfaces:**
- Consumes: `match_line` from Task 1.
- Produces: `match_line` returns `UnmatchedLine` when any code is unknown (rule 2). Test helper `small_ref(carc_version="2030-01-01", carc_rows=[...], rarc_rows=[...], payer_rows=[...]) -> ReferenceData` in `tests/test_matcher.py`, built from `CarcTable`, `RarcTable`, `PayerTable`, reused by Task 3.

- [ ] **Step 1: Write the failing tests.**
  - `test_unknown_reason_code`: CO-234 gives `UnmatchedLine(line_number=1, reason="unknown reason code 234")`.
  - `test_unknown_remark_on_paid_line`: CO-45 with N999 gives `reason == "unknown remark code N999"`.
  - `test_unknown_pr_code_is_still_unknown`: PR-999 gives `reason == "unknown reason code 999"`.
  - `test_several_unknown_codes`: CO-234 and PR-999 with N999 gives `reason == "unknown reason code 234, unknown reason code 999, unknown remark code N999"`.
  - `test_code_outside_valid_dates`: with `small_ref` where CARC 97 has `valid_to=date(2024,12,31)`, CO-97 on `D` gives `reason == "unknown reason code 97"`, and on `date(2024,6,1)` gives a matched denial.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_matcher.py -q`. Expected: the new tests FAIL with `UnknownCode` raised.

- [ ] **Step 3: Implement.** Look up every CARC then every RARC on the line, catching `UnknownCode`, collect the reason parts, and return `UnmatchedLine` if any. Only then apply rules 3 to 5.

- [ ] **Step 4: Run** the file, then the full suite. Expected: PASS.

- [ ] **Step 5: Commit** with message `Report unknown codes on a line instead of guessing`.

### Task 3: Matching a whole remittance

**Files:**
- Modify: `remitwatch/matcher.py`
- Test: `tests/test_matcher.py`

**Interfaces:**
- Consumes: `match_line`, models from Task 1, `small_ref` from Task 2.
- Produces: `def match_remittance(remittance: Remittance, ref: ReferenceData) -> MatchResult` (rules 1, 6, 7). Grading in Task 4 calls only this.

- [ ] **Step 1: Write the failing tests.** Use golden remittances through the `golden_remits` fixture where possible.
  - `test_clm_0019`: `match_remittance(golden_remits["CLM-0019"], ref)` gives status `denied`, `appeal_deadline == date(2025,10,14)`, `table_versions == ref.versions`, one matched line with CO-97 bundling and remarks `["M80"]`, `lines_not_matched == []`.
  - `test_clm_0003_deadline`: `appeal_deadline == date(2025,8,30)`.
  - `test_paid_claim_has_no_deadline`: CLM-0011 gives status `paid`, `appeal_deadline is None`.
  - `test_partially_paid`: CLM-0008 gives status `partially_paid`.
  - `test_line_in_review_waits`: CLM-0008 with line 2 moved to `lines_in_review` gives status `waiting_on_review`, `appeal_deadline is None`, `lines_not_matched == [UnmatchedLine(line_number=2, reason="held for review by extraction")]`.
  - `test_waiting_claim_keeps_deadline`: CLM-0008 with line 1 moved to review gives `waiting_on_review` and a deadline of `remit_date + 60 days` (BluePeak).
  - `test_only_lines_in_review`: a remittance with `lines=[]`, `lines_in_review=[1, 2]` gives `waiting_on_review`, `lines == []`, two unmatched lines, no deadline.
  - `test_unknown_code_waits`: CLM-0001 with its PR-3 changed to PR-999 gives `waiting_on_review`.
  - `test_unknown_payer`: CLM-0008 with `payer_id="PAYER-ZENITH"` and line 2 in review gives `lines == []`, `lines_not_matched == [UnmatchedLine(1, "unknown payer PAYER-ZENITH"), UnmatchedLine(2, "held for review by extraction")]`, status `waiting_on_review`, no deadline, and `table_versions == ref.versions`.
  - `test_deadline_across_leap_day`: with `small_ref` holding a payer with `appeal_window_days=60`, a denied remittance dated 2024-01-01 gives `date(2024,3,1)`.
  - `test_uses_tables_passed_in`: with `small_ref(carc_version="2030-01-01", ...)` the result's `table_versions["carc"] == "2030-01-01"`.
  - `test_same_answer_twice`: matching CLM-0019 twice gives equal results.

- [ ] **Step 2: Run** the file. Expected: FAIL, `match_remittance` not defined.

- [ ] **Step 3: Implement** `match_remittance`. Payer first (rule 1). Status: `waiting_on_review` if any unmatched line, else `denied` if every matched line has a denial, `partially_paid` if some do, `paid` otherwise. Deadline: `remit_date + timedelta(days=payer.appeal_window_days)` when any matched line has a denial, else `None`.

- [ ] **Step 4: Run** the file, then the full suite. Expected: PASS.

- [ ] **Step 5: Commit** with message `Match a whole remittance: status, deadline, review`.

### Task 4: Grading against the answer key

**Files:**
- Create: `remitwatch/grading.py`
- Test: `tests/test_grading.py`

**Interfaces:**
- Consumes: `MatchResult` and friends from Task 1, `AnswerKey`, `AnswerKeySummary`, `ExpectedClaim`, `ExpectedLine`, `ExpectedDenial` from `remitwatch.models`.
- Produces, in `remitwatch/grading.py`:
  - `class GradeReport(_Strict)`: `claims: int`, `claims_matching: int`, `expected_totals: AnswerKeySummary`, `actual_totals: AnswerKeySummary`, `differences: list[str]`, and a property `accuracy -> float` (`claims_matching / claims`, 0.0 when no claims).
  - `def grade(results: dict[str, MatchResult], key: AnswerKey) -> GradeReport`
  - `actual_totals` counts results by status the way the key counts, and `denied_lines` counts matched lines with at least one denial. `waiting_on_review` claims are counted in `claims` only.

- [ ] **Step 1: Write the failing tests.** Build tiny keys and results by hand.
  - `test_exact_match_has_no_differences`: one paid claim that agrees gives `differences == []`, `claims_matching == 1`, `accuracy == 1.0`.
  - `test_status_difference`: expected paid, got denied gives a difference containing `"CLM-0032 status: expected paid, got denied"`.
  - `test_denial_difference`: gives `"CLM-0032 line 1 denial: expected none, got CO-197"`.
  - `test_remark_and_category_compared`: a result whose remarks lack N290 that the key expects gives one difference naming line 1.
  - `test_patient_responsibility_difference`: gives `"CLM-0001 line 1 patient responsibility: expected 25.00, got 0.00"`.
  - `test_two_denials_is_a_difference`: a line with two denials gives `"CLM-0001 line 1: 2 denials, the key allows one"`.
  - `test_unmatched_line_is_a_difference`: gives `"CLM-0001 line 1 not matched: unknown reason code 234"`.
  - `test_missing_and_extra_claims`: a key claim with no result gives `"CLM-0002 missing from results"`, a result with no key claim gives `"CLM-0099 not in the answer key"`.
  - `test_totals`: two denied and one paid result give `actual_totals` with `denied=2, paid=1`.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_grading.py -q`. Expected: FAIL, module not found.

- [ ] **Step 3: Implement** `grade`. Turn each matched line into an `ExpectedLine` (single denial's `group_code`, `carc`, `category`, and `rarcs` from the line's `remarks`) and compare field by field to build the difference strings above. A claim matches when it adds no differences.

- [ ] **Step 4: Run** the file, then the full suite. Expected: PASS.

- [ ] **Step 5: Commit** with message `Grade matcher results against the answer key`.

### Task 5: The golden run and trap tests

**Files:**
- Test: `tests/test_golden_matcher.py`

**Interfaces:**
- Consumes: `match_remittance`, `grade`, `load_reference_data`, `AnswerKey`, the `golden_remits` fixture.

- [ ] **Step 1: Write the tests.** A module fixture matches all 50 golden remittances with `load_reference_data()` and loads `data/golden/expected.json` as `AnswerKey`.
  - `test_golden_exact`: `grade(...).differences == []` and `accuracy == 1.0`.
  - `test_golden_totals`: `actual_totals == AnswerKeySummary(claims=50, paid=41, partially_paid=1, denied=8, denied_lines=9)`.
  - `test_co45_never_a_denial`: no matched line in any result has a denial with CARC 45.
  - `test_pr_never_a_denial`: no denial has group PR, and CLM-0009 line 1 is paid with PR-1 plus PR-2 added up.
  - `test_alerts_explain_nothing`: CLM-0005, 0030, 0039, 0050 have `alerts == ["MA01"]`, CLM-0011, 0042 have `alerts == ["MA18"]`, all paid with empty `remarks`.
  - `test_partial_claim`: CLM-0008 is `partially_paid` with line 2 denied CO-50.
  - `test_near_misses_stay_paid`: CLM-0032, 0033, 0034, 0035, 0037, 0038, 0044 all `paid`.
  - `test_planted_denials`: the 8 planted claims each have the group, CARC, category and remarks from the golden README table (CLM-0019 remarks `["M80"]`, CLM-0022 remarks `["N290"]`, CLM-0014 group `OA`).

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_golden_matcher.py -q`. Expected: PASS. If anything fails, the bug is in Tasks 1 to 4. Fix it there, never in the golden data.

- [ ] **Step 3: Run** the full suite. Expected: PASS.

- [ ] **Step 4: Commit** with message `Score the matcher on all 50 golden claims`.
