from datetime import date
from decimal import Decimal

import pytest

from remitwatch.matcher import MatchedDenial, MatchedLine, is_denial, match_line
from remitwatch.models import Adjustment, RemitLine
from remitwatch.reference import load_reference_data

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
