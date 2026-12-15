import hashlib
import json
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pytest

from remitwatch.eval.render import PLANTED_CLAIMS, PLANTED_TEXT, render_all
from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.reply import ModelReply, QuotedValue
from remitwatch.extractor.values import agrees
from remitwatch.reference import load_reference_data

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "golden"
EOBS = ROOT / "data" / "eobs"


@pytest.fixture(scope="module")
def pages():
    return render_all(GOLDEN)


def _hashes(d: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir()) if p.is_file()}


def test_render_is_deterministic(tmp_path):
    for out in (tmp_path / "a", tmp_path / "b"):
        subprocess.run([sys.executable, str(ROOT / "scripts" / "render_eobs.py"), "--out-dir", str(out)], check=True)
    assert _hashes(tmp_path / "a") == _hashes(tmp_path / "b")
    assert _hashes(tmp_path / "a") == {k: v for k, v in _hashes(EOBS).items()}


def test_golden_untouched():
    before = _hashes(GOLDEN)
    render_all(GOLDEN)
    assert _hashes(GOLDEN) == before


def _values(claim):
    yield "claim_id", claim.claim_id, "text"
    yield "payer_name", claim.payer_name, "text"
    yield "remit_date", claim.remit_date, "date"
    if claim.payer_claim_control_number:
        yield "pcn", claim.payer_claim_control_number, "text"
    for name in ("total_billed", "total_paid"):
        if getattr(claim, name):
            yield name, getattr(claim, name), "money"
    for line in claim.lines:
        yield "cpt", line.cpt, "text"
        for name in ("billed_amount", "allowed_amount", "paid_amount"):
            if getattr(line, name):
                yield name, getattr(line, name), "money"
        for adj in line.adjustments:
            yield "group", adj.group_code, "text"
            yield "carc", adj.carc, "text"
            yield "adj_amount", adj.amount, "money"
        for r in line.rarcs:
            yield "rarc", r, "text"


def test_every_oracle_quote_is_found_and_agrees(pages):
    for cid, (text, reply) in pages.items():
        assert len(reply.claims) == 1
        for name, qv, kind in _values(reply.claims[0]):
            span = find_quote(text, qv.quote.line, qv.quote.text, qv.quote.occurrence)
            assert span is not None, (cid, name, qv)
            assert agrees(kind, qv.value, qv.quote.text), (cid, name, qv)


def test_oracle_matches_golden(pages, golden_remits):
    ref = load_reference_data()
    for cid, (_, reply) in pages.items():
        c, g = reply.claims[0], golden_remits[cid]
        assert c.claim_id.value == g.claim_id
        assert ref.payer_by_name(c.payer_name.value).payer_id == g.payer_id
        assert c.remit_date.value == g.remit_date.isoformat()
        assert c.payer_claim_control_number.value == g.payer_claim_control_number
        assert len(c.lines) == len(g.lines)
        for rl, gl in zip(c.lines, g.lines):
            assert rl.cpt.value == gl.cpt
            assert Decimal(rl.billed_amount.value) == gl.billed_amount
            assert Decimal(rl.paid_amount.value) == gl.paid_amount
            blank = g.payer_id == "PAYER-ACME" and gl.paid_amount == 0
            if blank:
                assert rl.allowed_amount is None
            else:
                assert Decimal(rl.allowed_amount.value) == gl.allowed_amount
            assert [(a.group_code.value, a.carc.value, Decimal(a.amount.value)) for a in rl.adjustments] == [
                (a.group_code, a.carc, a.amount) for a in gl.adjustments
            ]
            assert [r.value for r in rl.rarcs] == gl.rarcs


def test_oracle_totals_match_lines(pages):
    for cid, (_, reply) in pages.items():
        c = reply.claims[0]
        assert Decimal(c.total_billed.value) == sum(Decimal(l.billed_amount.value) for l in c.lines), cid
        assert Decimal(c.total_paid.value) == sum(Decimal(l.paid_amount.value) for l in c.lines), cid


def test_each_layout_present_and_planted_pages(pages):
    heads = Counter(text.splitlines()[0].split()[0] for text, _ in pages.values())
    assert heads == {"NORTHWIND": 21, "BluePeak": 16, "Acme": 13}
    planted = sorted(cid for cid, (text, _) in pages.items() if PLANTED_TEXT in text)
    assert planted == sorted(PLANTED_CLAIMS) == ["CLM-0007", "CLM-0017", "CLM-0027", "CLM-0037", "CLM-0047"]


def test_acme_blank_allowed_present(pages):
    blanks = [cid for cid, (_, r) in pages.items() for l in r.claims[0].lines if l.allowed_amount is None]
    assert blanks, "the blank allowed path must be exercised"


def test_pages_carry_synthetic_names_only(pages):
    patients = json.loads((GOLDEN / "patients.json").read_text())
    names = {p["name"] for p in patients}
    for cid, (text, reply) in pages.items():
        assert "SYN-" in text
        assert not any(n in reply.model_dump_json() for n in names)
        assert not any(n.split("-", 1)[1] in reply.model_dump_json() for n in names)


def test_committed_oracle_matches_render(pages):
    committed = json.loads((EOBS / "oracle.json").read_text())
    assert sorted(committed) == sorted(pages)
    for cid, (text, reply) in pages.items():
        assert ModelReply.model_validate(committed[cid]) == reply
        assert (EOBS / f"{cid}.txt").read_text(encoding="utf-8") == text
