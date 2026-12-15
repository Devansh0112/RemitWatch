from datetime import date
from decimal import Decimal

from remitwatch.grading import grade
from remitwatch.matcher import MatchedDenial, MatchedLine, MatchResult, UnmatchedLine
from remitwatch.models import AnswerKey, AnswerKeySummary, ExpectedClaim, ExpectedDenial, ExpectedLine

VERSIONS = {"carc": "2026-12-14", "rarc": "2026-12-14", "payers": "2026-12-14"}


def denial(carc="197", category="prior_auth", group="CO", amount="100.00"):
    return MatchedDenial(group_code=group, carc=carc, amount=Decimal(amount), category=category)


def mline(n=1, denials=(), remarks=(), owed="0.00"):
    return MatchedLine(line_number=n, denials=list(denials), remarks=list(remarks), alerts=[],
                       patient_responsibility=Decimal(owed))


def result(claim_id, status="paid", lines=None, unmatched=()):
    return MatchResult(claim_id=claim_id, status=status, appeal_deadline=None, table_versions=VERSIONS,
                       lines=lines if lines is not None else [mline()], lines_not_matched=list(unmatched))


def eline(n=1, denial=None, owed="0.00"):
    return ExpectedLine(line_number=n, denial=denial, patient_responsibility=Decimal(owed))


def key(claims):
    summary = AnswerKeySummary(claims=len(claims), paid=0, partially_paid=0, denied=0, denied_lines=0)
    return AnswerKey(version=1, summary=summary, claims=claims)


PAID = ExpectedClaim(status="paid", lines=[eline()])


def test_exact_match_has_no_differences():
    report = grade({"CLM-0001": result("CLM-0001")}, key({"CLM-0001": PAID}))
    assert report.differences == []
    assert (report.claims, report.claims_matching, report.accuracy) == (1, 1, 1.0)


def test_status_difference():
    r = result("CLM-0032", "denied", [mline(denials=[denial()])])
    report = grade({"CLM-0032": r}, key({"CLM-0032": PAID}))
    assert "CLM-0032 status: expected paid, got denied" in report.differences
    assert report.claims_matching == 0


def test_denial_difference():
    r = result("CLM-0032", "denied", [mline(denials=[denial()])])
    report = grade({"CLM-0032": r}, key({"CLM-0032": PAID}))
    assert "CLM-0032 line 1 denial: expected none, got CO-197" in report.differences


def test_remark_and_category_compared():
    expected = ExpectedClaim(status="denied", lines=[eline(denial=ExpectedDenial(
        group_code="CO", carc="16", rarcs=["N290"], category="missing_info"))])
    r = result("CLM-0022", "denied", [mline(denials=[denial("16", "missing_info")])])
    report = grade({"CLM-0022": r}, key({"CLM-0022": expected}))
    assert len(report.differences) == 1
    assert report.differences[0].startswith("CLM-0022 line 1 denial:")


def test_patient_responsibility_difference():
    expected = ExpectedClaim(status="paid", lines=[eline(owed="25.00")])
    report = grade({"CLM-0001": result("CLM-0001")}, key({"CLM-0001": expected}))
    assert report.differences == ["CLM-0001 line 1 patient responsibility: expected 25.00, got 0.00"]


def test_two_denials_is_a_difference():
    r = result("CLM-0001", "denied", [mline(denials=[denial("97", "bundling"), denial("16", "missing_info")])])
    report = grade({"CLM-0001": r}, key({"CLM-0001": ExpectedClaim(status="denied", lines=[eline(
        denial=ExpectedDenial(group_code="CO", carc="97", category="bundling"))])}))
    assert "CLM-0001 line 1: 2 denials, the key allows one" in report.differences


def test_unmatched_line_is_a_difference():
    r = result("CLM-0001", "waiting_on_review", [],
               [UnmatchedLine(line_number=1, reason="unknown reason code 234")])
    report = grade({"CLM-0001": r}, key({"CLM-0001": PAID}))
    assert "CLM-0001 line 1 not matched: unknown reason code 234" in report.differences


def test_missing_and_extra_claims():
    report = grade({"CLM-0099": result("CLM-0099")}, key({"CLM-0002": PAID}))
    assert "CLM-0002 missing from results" in report.differences
    assert "CLM-0099 not in the answer key" in report.differences


def test_totals():
    results = {
        "CLM-0001": result("CLM-0001", "denied", [mline(denials=[denial()])]),
        "CLM-0002": result("CLM-0002", "denied", [mline(denials=[denial()]), mline(2, denials=[denial()])]),
        "CLM-0003": result("CLM-0003"),
    }
    report = grade(results, key({}))
    assert report.actual_totals == AnswerKeySummary(claims=3, paid=1, partially_paid=0, denied=2, denied_lines=3)


def test_empty_grade_has_zero_accuracy():
    assert grade({}, key({})).accuracy == 0.0


def test_category_only_difference_names_categories():
    expected = ExpectedClaim(status="denied", lines=[eline(denial=ExpectedDenial(
        group_code="CO", carc="97", category="bundling"))])
    r = result("CLM-0019", "denied", [mline(denials=[denial("97", None)])])
    report = grade({"CLM-0019": r}, key({"CLM-0019": expected}))
    assert report.differences == [
        "CLM-0019 line 1 denial: expected CO-97 (category bundling), got CO-97 (category blank)"]
