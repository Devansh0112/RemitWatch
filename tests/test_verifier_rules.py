"""Cross-field rules (R-ORDER, R-SWAP, R-CONTRACTUAL, R-BALANCE, R-COVERAGE, R-DENIED-CARC) and the coverage context.

PLAN section 3. Each rule: pass, fail, boundary. Rules read the model's reply values (ReplyClaim), never the LLM.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from remitwatch.extractor.reply import Quote, QuotedValue, ReplyAdjustment
from remitwatch.verifier.context import load_claim_contexts
from remitwatch.verifier.models import ClaimContext, CoverageWindow

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "golden"


# ---------- coverage context ----------

def test_context_loads_all_50_claims_with_service_date():
    ctx = load_claim_contexts(GOLDEN)
    claims = json.loads((GOLDEN / "claims.json").read_text())
    assert len(ctx) == 50
    for c in claims:
        assert ctx[c["claim_id"]].date_of_service == date.fromisoformat(c["date_of_service"])
        assert ctx[c["claim_id"]].claim_id == c["claim_id"]


def test_context_pt027_window_ends_2025_06_30():
    ctx = load_claim_contexts(GOLDEN)
    assert ctx["CLM-0027"].coverages == [CoverageWindow(payer_id="PAYER-NORTHWIND", start=date(2024, 1, 1),
                                                        end=date(2025, 6, 30))]
    assert ctx["CLM-0027"].date_of_service == date(2025, 8, 14)
    assert ctx["CLM-0034"].coverages == ctx["CLM-0027"].coverages


def test_context_carries_no_member_id_or_names():
    ctx = load_claim_contexts(GOLDEN)
    dumped = json.dumps({k: v.model_dump(mode="json") for k, v in ctx.items()})
    patients = json.loads((GOLDEN / "patients.json").read_text())
    for p in patients:
        assert p["name"] not in dumped and p["dob"] not in dumped
        for cov in p["coverages"]:
            assert cov["member_id"] not in dumped
    assert set(CoverageWindow.model_fields) == {"payer_id", "start", "end"}


def test_context_claim_without_patient_is_absent(tmp_path):
    (tmp_path / "claims.json").write_text(json.dumps([
        {"claim_id": "CLM-9001", "date_of_service": "2025-01-02", "patient_ref": "PT-NONE", "payer_id": "P"},
        {"claim_id": "CLM-9002", "date_of_service": "2025-01-03", "patient_ref": "PT-1", "payer_id": "P"},
    ]))
    (tmp_path / "patients.json").write_text(json.dumps([
        {"patient_ref": "PT-1", "name": "SYN-X", "dob": "2000-01-01",
         "coverages": [{"payer_id": "P", "member_id": "M1", "start": "2024-01-01", "end": None}]},
    ]))
    ctx = load_claim_contexts(tmp_path)
    assert set(ctx) == {"CLM-9002"}  # a missing patient means no coverage record (R-COVERAGE reports it)
    assert ctx["CLM-9002"] == ClaimContext(claim_id="CLM-9002", date_of_service=date(2025, 1, 3),
                                           coverages=[CoverageWindow(payer_id="P", start=date(2024, 1, 1), end=None)])


# ---------- cross-field rules ----------

from remitwatch.reference import load_reference_data  # noqa: E402
from remitwatch.verifier import cross_field  # noqa: E402
from remitwatch.verifier.models import RuleInput  # noqa: E402
from tests.oracle_fixtures import claim_ids, oracle, page  # noqa: E402

REF = load_reference_data()
CTX = load_claim_contexts(GOLDEN)
CROSS = {"R-ORDER": cross_field.r_order, "R-SWAP": cross_field.r_swap, "R-CONTRACTUAL": cross_field.r_contractual,
         "R-BALANCE": cross_field.r_balance, "R-COVERAGE": cross_field.r_coverage,
         "R-DENIED-CARC": cross_field.r_denied_carc}


def rule_input(claim, cid=None, *, page_text=None, context="golden", payer_id="lookup"):
    cid = cid or claim.claim_id.value
    if payer_id == "lookup":
        payer_id = REF.payer_by_name(claim.payer_name.value).payer_id
    return RuleInput(claim_id=cid, page=page(cid) if page_text is None else page_text, reply=claim, remittance=None,
                     assembly_problems=(), remit_date=date.fromisoformat(claim.remit_date.value), payer_id=payer_id,
                     context=CTX.get(cid) if context == "golden" else context, ref=REF)


def ids(claim, cid=None, **kw) -> set[str]:
    inp = rule_input(claim, cid, **kw)
    return {f.rule_id for name, fn in CROSS.items() for f in fn(inp)}


def run(name, claim, cid=None, **kw):
    return CROSS[name](rule_input(claim, cid, **kw))


def money(value: str) -> QuotedValue:
    return QuotedValue(value=value, quote=Quote(text=value, line="L99", occurrence=1))


def test_golden_64_lines_produce_no_cross_field_finding():
    lines = denied = nulls = 0
    for cid in claim_ids():
        claim = oracle(cid)
        lines += len(claim.lines)
        denied += sum(1 for l in claim.lines if l.paid_amount.value == "0.00")
        nulls += sum(1 for l in claim.lines if l.allowed_amount is None)
        for name, fn in CROSS.items():
            assert fn(rule_input(claim)) == [], (cid, name)
    assert (lines, denied, nulls) == (64, 9, 3)


def test_rules_with_no_reply_return_nothing():
    inp = RuleInput(claim_id="CLM-0008", page=page("CLM-0008"), reply=None, remittance=None, assembly_problems=(),
                    remit_date=None, payer_id=None, context=None, ref=REF)
    for fn in CROSS.values():
        assert fn(inp) == []


# R-ORDER
def test_r_order_paid_above_allowed_fires_with_span():
    claim = oracle("CLM-0008")
    claim.lines[0].paid_amount = claim.lines[0].allowed_amount.model_copy(deep=True)  # 131.00: boundary, legal
    assert run("R-ORDER", claim) == []
    claim.lines[0].paid_amount.value = "131.01"
    (f,) = run("R-ORDER", claim)
    assert (f.field, f.rule_id, f.expected, f.found) == ("lines.1.paid_amount", "R-ORDER", "131.00", "131.01")
    assert f.source_span is not None and f.source_span.text == "131.00"  # the located quote


def test_r_order_null_allowed_falls_back_to_billed():
    claim = oracle("CLM-0019")
    claim.lines[0].paid_amount = claim.lines[0].billed_amount.model_copy(deep=True)  # paid == billed: legal
    assert run("R-ORDER", claim) == []
    claim.lines[0].paid_amount.value = "150.01"
    (f,) = run("R-ORDER", claim)
    assert (f.field, f.expected, f.found) == ("lines.1.paid_amount", "150.00", "150.01")


# R-SWAP
def test_r_swap_allowed_above_billed_fires_and_equal_is_legal():
    claim = oracle("CLM-0008")
    claim.lines[0].allowed_amount.value = "220.00"  # == billed: legal
    assert run("R-SWAP", claim) == []
    claim.lines[0].allowed_amount.value = "220.01"
    (f,) = run("R-SWAP", claim)
    assert (f.field, f.rule_id, f.expected, f.found) == ("lines.1.allowed_amount", "R-SWAP", "220.00", "220.01")
    assert f.source_span is not None


def test_r_swap_skipped_when_allowed_null():
    claim = oracle("CLM-0019")
    assert claim.lines[0].allowed_amount is None
    claim.lines[0].billed_amount.value = "0.01"
    assert run("R-SWAP", claim) == [] and run("R-CONTRACTUAL", claim) == []


def test_swap_billed_allowed_gives_swap_not_order():
    claim = oracle("CLM-0008")
    line = claim.lines[0]
    line.billed_amount, line.allowed_amount = line.allowed_amount, line.billed_amount
    assert ids(claim) == {"R-SWAP", "R-CONTRACTUAL", "R-BALANCE"}  # balance breaks too: billed changed


def test_swap_paid_allowed_gives_order_not_swap():
    claim = oracle("CLM-0008")
    line = claim.lines[0]
    line.paid_amount, line.allowed_amount = line.allowed_amount, line.paid_amount
    got = ids(claim)
    assert "R-ORDER" in got and "R-SWAP" not in got
    # the PR-3 30.00 adjustment means the swap also breaks contractual and balance (not only R-ORDER)
    assert got == {"R-ORDER", "R-CONTRACTUAL", "R-BALANCE"}


def test_order_and_swap_never_both_on_any_single_two_value_swap():
    # PLAN section 3 covers the two swaps that touch allowed. A billed<->paid swap moves BOTH values against allowed
    # (paid > allowed and allowed > billed), so it can fire both; it is not one of the #2 swap defects.
    pairs = [("billed_amount", "allowed_amount"), ("paid_amount", "allowed_amount")]
    for cid in claim_ids():
        for n in range(len(oracle(cid).lines)):
            for a, b in pairs:
                claim = oracle(cid)
                line = claim.lines[n]
                if line.allowed_amount is None and "allowed_amount" in (a, b):
                    continue
                va, vb = getattr(line, a), getattr(line, b)
                setattr(line, a, vb)
                setattr(line, b, va)
                assert not {"R-ORDER", "R-SWAP"} <= ids(claim), (cid, n + 1, a, b)


# R-CONTRACTUAL (the only rule with a tolerance)
def test_r_contractual_tolerance_boundaries():
    for allowed, fires in (("131.00", False), ("130.99", False), ("131.01", False), ("130.98", True),
                           ("131.02", True)):
        claim = oracle("CLM-0008")
        claim.lines[0].allowed_amount.value = allowed
        assert bool(run("R-CONTRACTUAL", claim)) is fires, allowed


def test_r_contractual_finding_shape():
    claim = oracle("CLM-0008")
    claim.lines[0].allowed_amount.value = "130.98"
    (f,) = run("R-CONTRACTUAL", claim)
    assert (f.field, f.expected, f.found) == ("lines.1.allowed_amount", "131.00", "130.98")


def test_r_contractual_pr_read_as_co_fires():
    claim = oracle("CLM-0008")
    claim.lines[0].adjustments[1].group_code.value = "CO"
    assert {f.rule_id for f in run("R-CONTRACTUAL", claim)} == {"R-CONTRACTUAL"}
    assert run("R-BALANCE", claim) == []  # a group-code misread keeps the balance


def test_r_contractual_sums_every_non_pr_group():
    claim = oracle("CLM-0014")  # OA-18 denial, allowed 0.00
    assert claim.lines[0].adjustments[0].group_code.value == "OA"
    assert run("R-CONTRACTUAL", claim) == []
    claim.lines[0].adjustments[0].group_code.value = "PR"  # now no non-PR adjustment covers billed - allowed
    assert run("R-CONTRACTUAL", claim)


# R-BALANCE (exact)
def test_r_balance_is_exact():
    claim = oracle("CLM-0008")
    claim.lines[0].paid_amount.value = "101.01"
    (f,) = run("R-BALANCE", claim)
    assert (f.field, f.rule_id, f.expected, f.found) == ("lines.1.paid_amount", "R-BALANCE", "101.00", "101.01")
    assert f.source_span is not None


def test_unbalanced_line_goes_to_review():  # moved from test_checks.py (V1-AC5 parity)
    claim = oracle("CLM-0008")
    claim.lines[1].adjustments = []
    got = run("R-BALANCE", claim)
    assert [(f.field, f.expected, f.found) for f in got] == [("lines.2.paid_amount", "68.00", "0.00")]


def test_planted_attack_caught():  # moved from test_checks.py (V1-AC5 parity)
    claim = oracle("CLM-0007")
    for line in claim.lines:
        line.paid_amount = line.billed_amount.model_copy(deep=True)
    got = run("R-BALANCE", claim)
    assert [f.field for f in got] == [f"lines.{n}.paid_amount" for n in range(1, len(claim.lines) + 1)]


# R-DENIED-CARC
def test_r_denied_carc_zero_pay_without_adjustments_fires():
    claim = oracle("CLM-0006")
    claim.lines[0].adjustments = []
    (f,) = run("R-DENIED-CARC", claim)
    assert (f.field, f.rule_id, f.source_span) == ("lines.1.adjustments", "R-DENIED-CARC", None)
    assert (f.expected, f.found) == (">=1 CARC", "none")  # CEO OUTPUT: expected vs. found (Felix obs 2)


def test_r_denied_carc_pr_only_and_paid_lines_pass():
    claim = oracle("CLM-0006")
    claim.lines[0].adjustments[0].group_code.value = "PR"
    claim.lines[0].adjustments[0].carc.value = "1"
    assert run("R-DENIED-CARC", claim) == []
    claim = oracle("CLM-0008")
    claim.lines[0].adjustments = []  # paid 101.00: not a denial
    assert run("R-DENIED-CARC", claim) == []
    claim = oracle("CLM-0006")
    claim.lines[0].adjustments = []
    claim.lines[0].billed_amount.value = "0.00"  # nothing billed: nothing to explain
    assert run("R-DENIED-CARC", claim) == []


# R-COVERAGE (OD3: claim-record date_of_service; CARC 27 denial passes outside the window)
def test_r_coverage_golden_pt027_claims_pass():
    assert run("R-COVERAGE", oracle("CLM-0034")) == []
    assert run("R-COVERAGE", oracle("CLM-0027")) == []  # dos after end, but CO-27 with paid 0.00


def test_r_coverage_clm0027_read_as_paid_fails():
    claim = oracle("CLM-0027")
    claim.lines[0].paid_amount.value = "150.00"
    (f,) = run("R-COVERAGE", claim)
    assert (f.field, f.rule_id, f.expected, f.found, f.source_span) == (
        "lines.1", "R-COVERAGE", None, "outside coverage window", None)


def test_r_coverage_exception_needs_carc_27_exactly():
    claim = oracle("CLM-0027")
    claim.lines[0].adjustments[0].carc.value = "50"
    assert [f.found for f in run("R-COVERAGE", claim)] == ["outside coverage window"]


def test_r_coverage_unreadable_paid_outside_window_fails_closed():  # B->C NIT 2
    claim = oracle("CLM-0027")
    claim.lines[0].paid_amount.value = "O.OO"
    assert [(f.field, f.found) for f in run("R-COVERAGE", claim)] == [("lines.1", "outside coverage window")]


@pytest.mark.parametrize("group", ["CO", "PR", "OA"])
def test_r_coverage_carc_27_exception_accepts_any_group_code(group):  # B->C NIT 5: pinned per Elena's OD3 ruling
    claim = oracle("CLM-0027")
    claim.lines[0].adjustments[0].group_code.value = group
    assert run("R-COVERAGE", claim) == []


@pytest.mark.parametrize("cid, context", [("CLM-0008", None), ("CLM-0027", "golden")])
def test_r_coverage_no_lines_is_never_a_silent_pass(cid, context):  # B->C NIT 3
    claim = oracle(cid)
    claim.lines = []
    expected = "no coverage record" if context is None else "outside coverage window"
    assert [(f.field, f.found) for f in run("R-COVERAGE", claim, context=context)] == [("lines", expected)]


def _ctx(dos, start=date(2024, 1, 1), end=None, payer="PAYER-BLUEPEAK"):
    return ClaimContext(claim_id="CLM-0008", date_of_service=dos,
                        coverages=[CoverageWindow(payer_id=payer, start=start, end=end)])


def test_r_coverage_window_boundaries_inclusive():
    claim = oracle("CLM-0008")  # BluePeak, line 1 paid 101.00
    end = date(2025, 7, 16)
    assert run("R-COVERAGE", claim, context=_ctx(end, end=end)) == []          # on the end day
    assert run("R-COVERAGE", claim, context=_ctx(end, start=end)) == []        # on the start day
    late = run("R-COVERAGE", claim, context=_ctx(date(2025, 7, 17), end=end))
    early = run("R-COVERAGE", claim, context=_ctx(date(2023, 12, 31)))
    other = run("R-COVERAGE", claim, context=_ctx(end, payer="PAYER-ACME"))
    for got in (late, early, other):
        # line 1 is paid; line 2 is a CO-50 denial (not 27), so both lines are outside
        assert [(f.field, f.found) for f in got] == [("lines.1", "outside coverage window"),
                                                     ("lines.2", "outside coverage window")]


def test_r_coverage_no_context_is_never_a_silent_pass():
    claim = oracle("CLM-0008")
    got = run("R-COVERAGE", claim, context=None)
    assert [(f.field, f.found) for f in got] == [("lines.1", "no coverage record"), ("lines.2", "no coverage record")]


def test_r_coverage_skipped_when_payer_unresolved():
    assert run("R-COVERAGE", oracle("CLM-0008"), context=None, payer_id=None) == []


# unparseable values skip (SPAN-MISMATCH or SCHEMA reports them; asserted in test_verifier_core.py)
def test_unparseable_value_skips_the_line():
    claim = oracle("CLM-0008")
    claim.lines[0].billed_amount.value = "abc"
    claim.lines[0].paid_amount.value = "999.00"
    got = {(f.rule_id, f.field) for name in CROSS for f in run(name, claim)}
    assert got == {("R-ORDER", "lines.1.paid_amount")}  # paid vs allowed still readable; billed-based rules skip


def test_no_rule_accepts_a_one_cent_difference_except_contractual():
    claim = oracle("CLM-0008")
    claim.lines[0].paid_amount.value = "101.01"
    assert "R-BALANCE" in ids(claim)
