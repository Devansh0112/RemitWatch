"""R-TOTALS (moved from extractor/checks.py check_totals, E12; verbatim semantics, exact, value-only proof).

The 8 totals tests from test_checks.py move here with their names (V1-AC5 parity), asserting findings instead of
problem strings. CLM-0027 (LIVE_FAIL_RCA): totals prove by value only, so an over-counted occurrence passes.
"""

from __future__ import annotations

from datetime import date

from remitwatch.reference import load_reference_data
from remitwatch.verifier.models import RuleInput
from remitwatch.verifier.totals import r_totals
from tests.oracle_fixtures import claim_ids, oracle, page

REF = load_reference_data()


def _run(claim, src=None):
    cid = claim.claim_id.value
    return r_totals(RuleInput(claim_id=cid, page=page(cid) if src is None else src, reply=claim, remittance=None,
                              assembly_problems=(), remit_date=date.fromisoformat(claim.remit_date.value),
                              payer_id=None, context=None, ref=REF))


def _shape(findings):
    return [(f.field, f.rule_id, f.expected, f.found, f.source_span) for f in findings]


def test_oracle_pages_pass_totals():
    for cid in claim_ids():
        assert _run(oracle(cid)) == [], cid


def test_no_reply_no_finding():
    assert r_totals(RuleInput(claim_id="CLM-0008", page=page("CLM-0008"), reply=None, remittance=None,
                              assembly_problems=(), remit_date=None, payer_id=None, context=None, ref=REF)) == []


def test_dropped_line_fails_totals():
    claim = oracle("CLM-0008")
    claim.lines = claim.lines[:1]
    assert _shape(_run(claim)) == [("claim.total_billed", "R-TOTALS", "220.00", "288.00", None)]


def test_unparseable_line_value_fails_totals():
    # Verbatim E12 semantics: a line amount that cannot be read fails the line-sum check (fail closed).
    claim = oracle("CLM-0008")
    claim.lines[1].billed_amount.value = "abc"
    assert _shape(_run(claim)) == [("claim.total_billed", "R-TOTALS", None, "288.00", None)]


def test_total_quote_not_found():
    claim = oracle("CLM-0008")
    claim.total_paid.quote.text = "999.00"
    assert _shape(_run(claim)) == [("claim.total_paid", "R-TOTALS", None, "101.00", None)]


def test_no_totals_not_checked():
    claim = oracle("CLM-0008")
    claim.total_billed = None
    src = "".join(l for l in page("CLM-0008").splitlines(keepends=True) if "total" not in l.lower())
    assert _run(claim, src) == []


def test_null_totals_on_a_page_with_totals_go_to_review():
    claim = oracle("CLM-0007")
    claim.lines = claim.lines[:1]
    claim.total_billed = claim.total_paid = None
    assert _shape(_run(claim)) == [("claim.totals", "R-TOTALS", None, None, None)]


def test_one_null_total_on_a_page_with_totals_goes_to_review():
    claim = oracle("CLM-0008")
    claim.total_paid = None
    assert [f.field for f in _run(claim)] == ["claim.totals"]


def test_totals_overcounted_occurrence_on_repeated_value_is_accepted():
    # The live model quoted total_paid "0.00" on L15 with occurrence 6 (it counted the column). "0.00" is a whole
    # token 5 times there and the 6th appearance sits inside "150.00": the value-only proof still accepts it.
    claim = oracle("CLM-0027")
    claim.total_paid.quote.occurrence = 6
    assert _run(claim) == []


def test_totals_quote_text_absent_still_problem():
    claim = oracle("CLM-0027")
    claim.total_paid.quote.text = "9.99"
    claim.total_paid.value = "9.99"
    assert _shape(_run(claim)) == [("claim.total_paid", "R-TOTALS", None, "9.99", None)]


def test_totals_wrong_column_value_still_fails_line_sum():
    claim = oracle("CLM-0027")
    claim.total_paid.quote.text = "150.00"  # the billed column, as a whole token on L15
    claim.total_paid.value = "150.00"
    claim.total_paid.quote.occurrence = 2
    assert _shape(_run(claim)) == [("claim.total_paid", "R-TOTALS", "0.00", "150.00", None)]


def test_total_value_disagreeing_with_its_quote_fails():
    claim = oracle("CLM-0008")
    claim.total_billed.value = "288.50"  # quote still "288.00"
    assert _shape(_run(claim)) == [("claim.total_billed", "R-TOTALS", None, "288.50", None)]


def test_totals_are_exact_one_cent_fails():
    claim = oracle("CLM-0008")
    claim.lines[0].billed_amount.value = "220.01"
    assert _shape(_run(claim)) == [("claim.total_billed", "R-TOTALS", "288.01", "288.00", None)]


def test_both_totals_checked_without_early_exit():
    claim = oracle("CLM-0008")
    claim.total_billed.quote.text = "999.00"
    claim.lines[0].paid_amount.value = "100.00"
    assert [f.field for f in _run(claim)] == ["claim.total_billed", "claim.total_paid"]


def test_signed_page_total_does_not_prove_unsigned_total():
    # C->A review #1: "288.00" is a whole token inside "-288.00", "288.00-" and "(288.00)", but the page prints a
    # negative total, so the unsigned extracted total is not proven (value-only proof must respect the sign).
    for signed in ("-288.00", "288.00-", "(288.00)", "-$288.00"):
        src = page("CLM-0008").replace("Claim total billed: 288.00", f"Claim total billed: {signed}")
        expected = [("claim.total_billed", "R-TOTALS", None, "288.00", None)]
        assert _shape(_run(oracle("CLM-0008"), src)) == expected, signed
