"""Integrity tests for the golden dataset.

These test the DATA, not any AI tool. If one fails, every eval scored
against the golden set is suspect until it's fixed.
"""

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from remitwatch.models import AnswerKey, Claim, Patient, Remittance
from remitwatch.reference import load_reference_data

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "golden"
GENERATOR = ROOT / "scripts" / "generate_golden.py"
FILES = ["patients.json", "claims.json", "remittances.json", "expected.json"]

EXPECTED_CLAIMS = 50
EXPECTED_DENIED_CLAIMS = 8
EXPECTED_DENIED_LINES = 9  # 8 denied claims + 1 denied line in the partially paid claim


# ---------------------------------------------------------------- fixtures

@pytest.fixture(scope="module")
def ref():
    return load_reference_data()


@pytest.fixture(scope="module")
def patients() -> list[Patient]:
    return [Patient.model_validate(p) for p in json.loads((GOLDEN / "patients.json").read_text())]


@pytest.fixture(scope="module")
def claims() -> list[Claim]:
    return [Claim.model_validate(c) for c in json.loads((GOLDEN / "claims.json").read_text())]


@pytest.fixture(scope="module")
def remits() -> list[Remittance]:
    return [Remittance.model_validate(r) for r in json.loads((GOLDEN / "remittances.json").read_text())]


@pytest.fixture(scope="module")
def key() -> AnswerKey:
    return AnswerKey.model_validate_json((GOLDEN / "expected.json").read_text())


def is_denial(group_code: str, carc: str) -> bool:
    """Same rule as the answer key, re-implemented here on purpose."""
    return group_code in {"CO", "OA", "PI"} and carc != "45"


# ---------------------------------------------------------------- required checks

def test_every_remittance_line_balances(remits):
    for r in remits:
        for line in r.lines:
            adj_total = sum((a.amount for a in line.adjustments), Decimal("0"))
            assert line.billed_amount == line.paid_amount + adj_total, (
                f"{r.claim_id} line {line.line_number}: billed {line.billed_amount} "
                f"!= paid {line.paid_amount} + adjustments {adj_total}"
            )


def test_every_claim_has_exactly_one_remittance(claims, remits):
    claim_ids = [c.claim_id for c in claims]
    remit_ids = [r.claim_id for r in remits]
    assert len(set(claim_ids)) == len(claim_ids), "duplicate claim_id in claims.json"
    for cid in claim_ids:
        assert remit_ids.count(cid) == 1, f"{cid} has {remit_ids.count(cid)} remittances"
    assert set(remit_ids) <= set(claim_ids), "orphan remittance with no claim"


def test_exactly_eight_denials(key):
    denied = [cid for cid, c in key.claims.items() if c.status == "denied"]
    assert len(denied) == EXPECTED_DENIED_CLAIMS, denied
    assert key.summary.denied == EXPECTED_DENIED_CLAIMS
    assert key.summary.denied_lines == EXPECTED_DENIED_LINES
    # one per category, no repeats among the 8 denied claims
    cats = [l.denial.category for cid in denied for l in key.claims[cid].lines]
    assert len(set(cats)) == EXPECTED_DENIED_CLAIMS, cats


def test_no_patient_names_in_claims_or_remittances(patients):
    needles = set()
    for p in patients:
        full = p.name.removeprefix("SYN-")
        needles.add(p.name)
        needles.update(full.split())  # first and last names on their own
    needles.add("SYN-")
    for fname in ["claims.json", "remittances.json", "expected.json"]:
        text = (GOLDEN / fname).read_text()
        leaked = sorted(n for n in needles if n in text)
        assert not leaked, f"{fname} contains patient name fragments: {leaked}"


def test_regeneration_is_byte_identical(tmp_path):
    """Same seed -> same bytes. Also catches hand-edits to the committed files."""
    subprocess.run(
        [sys.executable, str(GENERATOR), "--out-dir", str(tmp_path)],
        check=True, capture_output=True,
    )
    for fname in FILES:
        committed = (GOLDEN / fname).read_bytes()
        fresh = (tmp_path / fname).read_bytes()
        assert committed == fresh, f"{fname} differs from a fresh regeneration"


# ---------------------------------------------------------------- extra guards

def test_answer_key_agrees_with_remittances(remits, key, ref):
    """Independent path: derive status from the 835s alone and compare to the key."""
    assert set(key.claims) == {r.claim_id for r in remits}
    for r in remits:
        denied_lines = [
            l for l in r.lines
            if any(is_denial(a.group_code, a.carc) for a in l.adjustments)
        ]
        derived = ("denied" if len(denied_lines) == len(r.lines)
                   else "partially_paid" if denied_lines else "paid")
        exp = key.claims[r.claim_id]
        assert exp.status == derived, f"{r.claim_id}: key says {exp.status}, 835 says {derived}"

        for line, exp_line in zip(r.lines, exp.lines, strict=True):
            pr = sum((a.amount for a in line.adjustments if a.group_code == "PR"), Decimal("0"))
            assert exp_line.patient_responsibility == pr, f"{r.claim_id} line {line.line_number} PR"
            denials = [a for a in line.adjustments if is_denial(a.group_code, a.carc)]
            if exp_line.denial is None:
                assert not denials, f"{r.claim_id} line {line.line_number}: unexpected denial"
            else:
                assert [(a.group_code, a.carc) for a in denials] == [
                    (exp_line.denial.group_code, exp_line.denial.carc)
                ]
                supplemental = [c for c in line.rarcs if ref.rarc(c, on=r.remit_date).kind == "supplemental"]
                assert exp_line.denial.rarcs == supplemental


def test_remit_lines_match_claim_lines(claims, remits):
    by_id = {r.claim_id: r for r in remits}
    for c in claims:
        r = by_id[c.claim_id]
        assert [l.line_number for l in c.lines] == [l.line_number for l in r.lines]
        for cl, rl in zip(c.lines, r.lines):
            assert (cl.cpt, cl.billed_amount) == (rl.cpt, rl.billed_amount), c.claim_id


def test_claims_reference_known_patients(patients, claims):
    refs = {p.patient_ref for p in patients}
    for c in claims:
        assert c.patient_ref in refs, f"{c.claim_id} -> unknown {c.patient_ref}"


def test_traps_are_present(remits, key, ref):
    adj = [(a.group_code, a.carc) for r in remits for l in r.lines for a in l.adjustments]
    assert ("CO", "45") in adj
    for carc in ("1", "2", "3"):
        assert ("PR", carc) in adj, f"missing PR-{carc} trap"
    def is_alert(c, r):
        return ref.rarc(c, on=r.remit_date).kind == "alert"

    alerts = [c for r in remits for l in r.lines for c in l.rarcs if is_alert(c, r)]
    assert alerts, "need at least one alert RARC"
    for r in remits:  # alert RARCs only ever sit on paid claims
        if any(is_alert(c, r) for l in r.lines for c in l.rarcs):
            assert key.claims[r.claim_id].status == "paid"
    assert key.summary.partially_paid == 1


def test_claim_count(claims, remits, patients, key):
    assert len(claims) == len(remits) == len(patients) == EXPECTED_CLAIMS
    assert key.summary.claims == EXPECTED_CLAIMS


NEAR_MISSES = {
    "CLM-0032": "MRI with prior auth (vs CO-197 CLM-0003)",
    "CLM-0033": "E/M with modifier 25 (vs CO-97 CLM-0019)",
    "CLM-0034": "PT-027 before coverage end (vs CO-27 CLM-0027)",
    "CLM-0035": "filed inside limit (vs CO-29 CLM-0010)",
    "CLM-0037": "vitamin D with E55.9 (vs CO-50 CLM-0006)",
    "CLM-0038": "chest x-ray with cough (vs CO-11 CLM-0025)",
    "CLM-0044": "same patient + CPT, new date (vs OA-18 CLM-0014)",
}


def test_near_misses_are_paid(key):
    for cid, why in NEAR_MISSES.items():
        assert key.claims[cid].status == "paid", f"{cid} ({why})"


def test_remittance_header_matches_claim(claims, remits):
    """Payer on the 835 is the claim's payer; the 835 arrives after submission."""
    by_id = {r.claim_id: r for r in remits}
    for c in claims:
        r = by_id[c.claim_id]
        assert r.payer_id == c.payer_id, c.claim_id
        assert r.remit_date > c.submitted_date, c.claim_id
