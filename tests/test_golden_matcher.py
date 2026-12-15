"""The matcher on all 50 golden claims, graded exactly against expected.json."""
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from remitwatch.grading import grade
from remitwatch.matcher import match_remittance
from remitwatch.models import AnswerKey, AnswerKeySummary, Remittance
from remitwatch.reference import load_reference_data

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "golden"


@pytest.fixture(scope="module")
def results():
    ref = load_reference_data()
    remits = [Remittance.model_validate(r) for r in json.loads((GOLDEN / "remittances.json").read_text())]
    return {r.claim_id: match_remittance(r, ref) for r in remits}


@pytest.fixture(scope="module")
def report(results):
    return grade(results, AnswerKey.model_validate_json((GOLDEN / "expected.json").read_text()))


def all_denials(results):
    return [d for r in results.values() for l in r.lines for d in l.denials]


def test_golden_exact(report):
    assert report.differences == []
    assert report.accuracy == 1.0


def test_golden_totals(report):
    assert report.actual_totals == AnswerKeySummary(claims=50, paid=41, partially_paid=1, denied=8, denied_lines=9)


def test_co45_never_a_denial(results):
    assert not [d for d in all_denials(results) if d.carc == "45"]


def test_pr_never_a_denial(results):
    assert not [d for d in all_denials(results) if d.group_code == "PR"]
    clm9 = results["CLM-0009"]
    assert clm9.status == "paid"
    assert clm9.lines[0].denials == []
    assert clm9.lines[0].patient_responsibility > Decimal("0.00")


@pytest.mark.parametrize("claim_id, alert", [
    ("CLM-0005", "MA01"), ("CLM-0030", "MA01"), ("CLM-0039", "MA01"), ("CLM-0050", "MA01"),
    ("CLM-0011", "MA18"), ("CLM-0042", "MA18"),
])
def test_alerts_explain_nothing(results, claim_id, alert):
    r = results[claim_id]
    assert r.status == "paid"
    assert [l.alerts for l in r.lines] == [[alert]]
    assert [l.remarks for l in r.lines] == [[]]


def test_partial_claim(results):
    r = results["CLM-0008"]
    assert r.status == "partially_paid"
    assert r.appeal_deadline == date(2025, 10, 13)  # BluePeak, 60 days from 2025-08-14
    assert [(d.group_code, d.carc) for d in r.lines[1].denials] == [("CO", "50")]


@pytest.mark.parametrize("claim_id", ["CLM-0032", "CLM-0033", "CLM-0034", "CLM-0035", "CLM-0037", "CLM-0038", "CLM-0044"])
def test_near_misses_stay_paid(results, claim_id):
    assert results[claim_id].status == "paid"


@pytest.mark.parametrize("claim_id, group, carc, category, remarks, deadline", [
    ("CLM-0003", "CO", "197", "prior_auth", [], date(2025, 8, 30)),
    ("CLM-0006", "CO", "50", "medical_necessity", [], date(2025, 5, 22)),
    ("CLM-0010", "CO", "29", "timely_filing", [], date(2026, 9, 2)),
    ("CLM-0014", "OA", "18", "duplicate", [], date(2025, 7, 14)),
    ("CLM-0019", "CO", "97", "bundling", ["M80"], date(2025, 10, 14)),
    ("CLM-0022", "CO", "16", "missing_info", ["N290"], date(2025, 10, 27)),
    ("CLM-0025", "CO", "11", "coding_mismatch", [], date(2025, 11, 20)),
    ("CLM-0027", "CO", "27", "eligibility", [], date(2026, 3, 10)),
])
def test_planted_denials(results, claim_id, group, carc, category, remarks, deadline):
    r = results[claim_id]
    assert r.status == "denied"
    assert r.appeal_deadline == deadline
    (line,) = r.lines
    assert [(d.group_code, d.carc, d.category) for d in line.denials] == [(group, carc, category)]
    assert line.remarks == remarks
