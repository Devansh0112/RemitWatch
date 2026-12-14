"""Plain-model schema tests (Task 2)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from remitwatch.models import (
    Adjustment,
    AnswerKey,
    Claim,
    Remittance,
    RemitLine,
)
from remitwatch.reference import load_reference_data

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "golden"


@pytest.fixture(scope="module")
def remits() -> list[Remittance]:
    return [Remittance.model_validate(r) for r in json.loads((GOLDEN / "remittances.json").read_text())]


@pytest.fixture(scope="module")
def claims() -> list[Claim]:
    return [Claim.model_validate(c) for c in json.loads((GOLDEN / "claims.json").read_text())]


@pytest.fixture(scope="module")
def key() -> AnswerKey:
    return AnswerKey.model_validate_json((GOLDEN / "expected.json").read_text())


def _line(n: int = 1, **over) -> dict:
    d = dict(line_number=n, cpt="99213", billed_amount="150.00", paid_amount="100.00",
             allowed_amount="100.00", adjustments=[], rarcs=[])
    d.update(over)
    return d


def _remit(**over) -> dict:
    d = dict(claim_id="CLM-0001", payer_id="PAYER-ACME", remit_date="2025-03-01",
             payer_claim_control_number="PCN1", lines=[_line()], lines_in_review=[])
    d.update(over)
    return d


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


def test_remittance_needs_lines_or_review():
    with pytest.raises(ValidationError):
        Remittance.model_validate(_remit(lines=[], lines_in_review=[]))
    Remittance.model_validate(_remit(lines=[], lines_in_review=[1]))


def test_line_cannot_be_ready_and_in_review():
    with pytest.raises(ValidationError):
        Remittance.model_validate(_remit(lines=[_line(1)], lines_in_review=[1]))
    Remittance.model_validate(_remit(lines=[_line(1)], lines_in_review=[2]))


def test_allowed_amount_none_is_not_zero():
    assert RemitLine.model_validate(_line(allowed_amount=None)).allowed_amount is None
    d = _line()
    del d["allowed_amount"]
    with pytest.raises(ValidationError):
        RemitLine.model_validate(d)


def test_payer_claim_control_number_nullable_but_required():
    assert Remittance.model_validate(_remit(payer_claim_control_number=None)).payer_claim_control_number is None
    d = _remit()
    del d["payer_claim_control_number"]
    with pytest.raises(ValidationError):
        Remittance.model_validate(d)


def test_money_rejects_three_decimals():
    with pytest.raises(ValidationError):
        RemitLine.model_validate(_line(billed_amount="150.005"))


def test_group_code_cr_accepted():
    assert Adjustment(group_code="CR", carc="45", amount="1.00").group_code == "CR"


def test_duplicate_line_numbers_refused():
    with pytest.raises(ValidationError, match="duplicate"):
        Remittance.model_validate(_remit(lines=[_line(1), _line(1)]))
    with pytest.raises(ValidationError, match="duplicate"):
        Remittance.model_validate(_remit(lines=[], lines_in_review=[2, 2]))


def test_line_number_rejects_bool():
    with pytest.raises(ValidationError):
        RemitLine.model_validate(_line(True))


def test_golden_answer_key_never_uses_waiting_on_review(key):
    assert all(c.status != "waiting_on_review" for c in key.claims.values())
