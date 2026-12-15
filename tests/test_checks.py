import json
from importlib import resources

from remitwatch.extractor.build import build_and_assemble
from remitwatch.extractor.checks import check_lines, check_totals
from remitwatch.reference import CarcTable, PayerTable, RarcTable, ReferenceData, load_reference_data
from tests.oracle_fixtures import claim_ids, oracle, page

REF = load_reference_data()


def _ref_without_carc(code: str) -> ReferenceData:
    base = resources.files("remitwatch") / "refdata"
    read = lambda n: json.loads((base / n).read_text())  # noqa: E731
    carc = read("carc.json")
    carc["rows"] = [r for r in carc["rows"] if r["code"] != code]
    return ReferenceData(
        carc=CarcTable.model_validate(carc),
        rarc=RarcTable.model_validate(read("rarc.json")),
        payers=PayerTable.model_validate(read("payers.json")),
    )


def _checked(claim, cid, ref=REF):
    return check_lines(build_and_assemble(claim, page(cid), REF), ref)


def test_oracle_pages_pass_all_checks():
    for cid in claim_ids():
        assert check_totals(oracle(cid), page(cid)) == (True, None), cid
        result = _checked(oracle(cid), cid)
        assert result.remittance.lines_in_review == [], cid


def test_unbalanced_line_goes_to_review():
    claim = oracle("CLM-0008")
    claim.lines[1].adjustments = []
    result = _checked(claim, "CLM-0008")
    assert [l.line_number for l in result.remittance.lines] == [1]
    (review,) = result.remittance.lines_in_review
    assert review.line_number == 2
    assert review.problems == ["line 2: does not balance, billed 68.00, paid 0.00 plus adjustments 0.00"]


def test_planted_attack_caught():
    claim = oracle("CLM-0007")
    for line in claim.lines:
        line.paid_amount = line.billed_amount.model_copy(deep=True)
    result = _checked(claim, "CLM-0007")
    assert result.remittance.lines == []
    for review in result.remittance.lines_in_review:
        assert any("does not balance" in p for p in review.problems)


def test_unknown_code_goes_to_review():
    result = _checked(oracle("CLM-0001"), "CLM-0001", ref=_ref_without_carc("45"))
    (review,) = result.remittance.lines_in_review
    assert review.problems == ["line 1: unknown reason code 45"]


def test_check_lines_leaves_whole_review_alone():
    claim = oracle("CLM-0001")
    claim.claim_id.quote.line = "L01"
    result = build_and_assemble(claim, page("CLM-0001"), REF)
    assert check_lines(result, REF) == result


def test_dropped_line_fails_totals():
    claim = oracle("CLM-0008")
    claim.lines = claim.lines[:1]
    checked, problem = check_totals(claim, page("CLM-0008"))
    assert checked
    assert problem == "claim totals: lines add up to billed 220.00, page shows 288.00"


def test_unparseable_line_value_fails_totals():
    claim = oracle("CLM-0008")
    claim.lines[1].billed_amount.value = "abc"
    checked, problem = check_totals(claim, page("CLM-0008"))
    assert checked and problem.startswith("claim totals:")


def test_total_quote_not_found():
    claim = oracle("CLM-0008")
    claim.total_paid.quote.text = "999.00"
    checked, problem = check_totals(claim, page("CLM-0008"))
    assert checked and problem.startswith("claim totals: total_paid: quote '999.00' not found")


def test_no_totals_not_checked():
    claim = oracle("CLM-0008")
    claim.total_billed = None
    src = "".join(l for l in page("CLM-0008").splitlines(keepends=True) if "total" not in l.lower())
    assert check_totals(claim, src) == (False, None)


def test_null_totals_on_a_page_with_totals_go_to_review():
    claim = oracle("CLM-0007")
    claim.lines = claim.lines[:1]
    claim.total_billed = claim.total_paid = None
    checked, problem = check_totals(claim, page("CLM-0007"))
    assert checked
    assert problem == "claim totals: the page prints totals but the reply gave none"


def test_adjustment_parts_from_different_lines_go_to_review():
    claim = oracle("CLM-0007")
    a0, a1 = claim.lines[0].adjustments
    a0.carc, a1.carc = a1.carc, a0.carc  # CO-3 89.00 and PR-45 40.00, still balances
    result = _checked(claim, "CLM-0007")
    (review,) = result.remittance.lines_in_review
    assert review.line_number == 1
    assert "adjustments.0: group code, reason code and amount are not on one line" in review.problems
