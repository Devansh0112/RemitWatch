from datetime import date, timedelta
from decimal import Decimal

import pytest

from remitwatch.matcher import MatchedDenial, MatchedLine, UnmatchedLine, is_denial, match_line, match_remittance
from remitwatch.models import Adjustment, Remittance, RemitLine
from remitwatch.reference import (
    CarcInfo,
    CarcTable,
    PayerInfo,
    PayerTable,
    RarcInfo,
    RarcTable,
    ReferenceData,
    load_reference_data,
)

D = date(2025, 6, 16)


@pytest.fixture(scope="module")
def ref():
    return load_reference_data()


def line(adjs=(("CO", "97", "150.00"),), rarcs=(), n=1):
    adjustments = [Adjustment(group_code=g, carc=c, amount=Decimal(a)) for g, c, a in adjs]
    billed = sum((a.amount for a in adjustments), Decimal("0.00"))
    return RemitLine(
        line_number=n, cpt="99213", billed_amount=billed, paid_amount=Decimal("0.00"),
        allowed_amount=None, adjustments=adjustments, rarcs=list(rarcs),
    )


def adj(group, carc):
    return Adjustment(group_code=group, carc=carc, amount=Decimal("1.00"))


# ---------- Task 1: one line, every code known ----------

def test_denial_rule():
    assert [is_denial(adj(g, c)) for g, c in [("CO", "197"), ("OA", "18"), ("PI", "50")]] == [True] * 3
    assert [is_denial(adj(g, c)) for g, c in
            [("CO", "45"), ("PR", "1"), ("PR", "2"), ("PR", "3"), ("CR", "97")]] == [False] * 5


def test_denied_line(ref):
    assert match_line(line(rarcs=["M80"]), ref, D) == MatchedLine(
        line_number=1,
        denials=[MatchedDenial(group_code="CO", carc="97", amount=Decimal("150.00"), category="bundling")],
        remarks=["M80"], alerts=[], patient_responsibility=Decimal("0.00"),
    )


def test_trap_line_is_paid(ref):
    m = match_line(line([("CO", "45", "58.00"), ("PR", "2", "18.40")], ["MA18"]), ref, D)
    assert (m.denials, m.remarks, m.alerts, m.patient_responsibility) == ([], [], ["MA18"], Decimal("18.40"))


def test_stacked_pr_adds_up(ref):
    m = match_line(line([("PR", "1", "10.00"), ("PR", "2", "5.50")]), ref, D)
    assert m.patient_responsibility == Decimal("15.50")


def test_two_denials_kept(ref):
    m = match_line(line([("CO", "97", "100.00"), ("CO", "16", "50.00")]), ref, D)
    assert [(d.carc, d.category) for d in m.denials] == [("97", "bundling"), ("16", "missing_info")]


def test_same_denial_twice_kept(ref):
    m = match_line(line([("CO", "97", "100.00"), ("CO", "97", "50.00")]), ref, D)
    assert [d.amount for d in m.denials] == [Decimal("100.00"), Decimal("50.00")]


def test_denial_without_category(ref):
    m = match_line(line([("CO", "3", "20.00")]), ref, D)
    assert len(m.denials) == 1 and m.denials[0].category is None


def test_supplemental_on_paid_line_stays(ref):
    m = match_line(line([("CO", "45", "20.00")], ["N290"]), ref, D)
    assert (m.denials, m.remarks) == ([], ["N290"])


def small_ref(carc_version="2030-01-01", carc_rows=None, rarc_rows=None, payer_rows=None):
    """Hand-built tables with their own versions, to prove the matcher uses what it is given."""
    carc_rows = carc_rows if carc_rows is not None else [
        CarcInfo(code="97", label="Bundled", category="bundling"),
        CarcInfo(code="45", label="Contract discount", category=None),
    ]
    rarc_rows = rarc_rows if rarc_rows is not None else [RarcInfo(code="M80", kind="supplemental", label="Same day")]
    payer_rows = payer_rows if payer_rows is not None else [
        PayerInfo(payer_id="PAYER-TEST", names=["Test Plan"], appeal_window_days=60, timely_filing_days=90),
    ]
    return ReferenceData(
        carc=CarcTable(version=carc_version, rows=carc_rows),
        rarc=RarcTable(version="2030-01-02", rows=rarc_rows),
        payers=PayerTable(version="2030-01-03", rows=payer_rows),
    )


# ---------- Task 2: unknown codes ----------

def test_unknown_reason_code(ref):
    assert match_line(line([("CO", "234", "10.00")]), ref, D) == UnmatchedLine(
        line_number=1, reason="unknown reason code 234")


def test_unknown_remark_on_paid_line(ref):
    assert match_line(line([("CO", "45", "10.00")], ["N999"]), ref, D).reason == "unknown remark code N999"


def test_unknown_pr_code_is_still_unknown(ref):
    assert match_line(line([("PR", "999", "10.00")]), ref, D).reason == "unknown reason code 999"


def test_several_unknown_codes(ref):
    m = match_line(line([("CO", "234", "10.00"), ("PR", "999", "5.00")], ["N999"]), ref, D)
    assert m.reason == "unknown reason code 234, unknown reason code 999, unknown remark code N999"


def test_code_outside_valid_dates():
    retired = small_ref(carc_rows=[
        CarcInfo(code="97", label="Bundled", category="bundling", valid_to=date(2024, 12, 31))])
    assert match_line(line(), retired, D).reason == "unknown reason code 97"
    assert match_line(line(), retired, date(2024, 6, 1)).denials[0].category == "bundling"


# ---------- Task 3: a whole remittance ----------

def to_review(remit, *line_numbers):
    """The same remittance with some lines held back by extraction."""
    return remit.model_copy(update={
        "lines": [l for l in remit.lines if l.line_number not in line_numbers],
        "lines_in_review": sorted(line_numbers),
    })


def test_clm_0019(golden_remits, ref):
    r = match_remittance(golden_remits["CLM-0019"], ref)
    assert r.claim_id == "CLM-0019"
    assert r.status == "denied"
    assert r.appeal_deadline == date(2025, 10, 14)
    assert r.table_versions == ref.versions
    assert [(d.group_code, d.carc, d.category) for d in r.lines[0].denials] == [("CO", "97", "bundling")]
    assert r.lines[0].remarks == ["M80"]
    assert r.lines_not_matched == []


def test_clm_0003_deadline(golden_remits, ref):
    assert match_remittance(golden_remits["CLM-0003"], ref).appeal_deadline == date(2025, 8, 30)


def test_paid_claim_has_no_deadline(golden_remits, ref):
    r = match_remittance(golden_remits["CLM-0011"], ref)
    assert (r.status, r.appeal_deadline) == ("paid", None)


def test_partially_paid(golden_remits, ref):
    assert match_remittance(golden_remits["CLM-0008"], ref).status == "partially_paid"


def test_line_in_review_waits(golden_remits, ref):
    r = match_remittance(to_review(golden_remits["CLM-0008"], 2), ref)
    assert (r.status, r.appeal_deadline) == ("waiting_on_review", None)
    assert r.lines_not_matched == [UnmatchedLine(line_number=2, reason="held for review by extraction")]


def test_waiting_claim_keeps_deadline(golden_remits, ref):
    remit = golden_remits["CLM-0008"]
    r = match_remittance(to_review(remit, 1), ref)
    assert r.status == "waiting_on_review"
    assert r.appeal_deadline == remit.remit_date + timedelta(days=60)  # BluePeak


def test_only_lines_in_review(golden_remits, ref):
    r = match_remittance(to_review(golden_remits["CLM-0008"], 1, 2), ref)
    assert (r.status, r.lines, r.appeal_deadline) == ("waiting_on_review", [], None)
    assert [u.line_number for u in r.lines_not_matched] == [1, 2]


def test_unknown_code_waits(golden_remits, ref):
    remit = golden_remits["CLM-0001"]
    line1 = remit.lines[0]
    bad = line1.model_copy(update={"adjustments": [
        a.model_copy(update={"carc": "999"}) if a.group_code == "PR" else a for a in line1.adjustments]})
    r = match_remittance(remit.model_copy(update={"lines": [bad]}), ref)
    assert r.status == "waiting_on_review"
    assert r.lines_not_matched == [UnmatchedLine(line_number=1, reason="unknown reason code 999")]


def test_unknown_payer(golden_remits, ref):
    remit = to_review(golden_remits["CLM-0008"], 2).model_copy(update={"payer_id": "PAYER-ZENITH"})
    r = match_remittance(remit, ref)
    assert r.lines == []
    assert r.lines_not_matched == [
        UnmatchedLine(line_number=1, reason="unknown payer PAYER-ZENITH"),
        UnmatchedLine(line_number=2, reason="held for review by extraction"),
    ]
    assert (r.status, r.appeal_deadline, r.table_versions) == ("waiting_on_review", None, ref.versions)


def denied_remit(remit_date):
    return Remittance(
        claim_id="CLM-TEST", payer_id="PAYER-TEST", remit_date=remit_date,
        payer_claim_control_number=None, lines=[line()],
    )


def test_deadline_across_leap_day():
    r = match_remittance(denied_remit(date(2024, 1, 1)), small_ref())
    assert r.appeal_deadline == date(2024, 3, 1)


def test_uses_tables_passed_in():
    r = match_remittance(denied_remit(date(2024, 1, 1)), small_ref(carc_version="2030-01-01"))
    assert r.table_versions == {"carc": "2030-01-01", "rarc": "2030-01-02", "payers": "2030-01-03"}


def test_same_answer_twice(golden_remits, ref):
    assert match_remittance(golden_remits["CLM-0019"], ref) == match_remittance(golden_remits["CLM-0019"], ref)
