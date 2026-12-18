"""CODE-* rules (owner Arjun): unknown codes are reported byte-for-byte, never guessed (V3)."""

from __future__ import annotations

import json
import re
from datetime import date
from importlib import resources
from pathlib import Path

import pytest

from remitwatch.reference import CarcTable, GroupCodeTable, PayerTable, RarcTable, ReferenceData
from remitwatch.verifier import codes
from tests.oracle_fixtures import claim_ids, oracle, page, quote_on
from tests.test_verifier_spans import REF, fixture_claim, ids, rule_input, run

CODE_RULES = (codes.code_carc, codes.code_rarc, codes.code_group, codes.code_payer)
ROOT = Path(__file__).resolve().parent.parent


def _ref(*, drop_carc: str | None = None, carc_window: tuple[str, date | None, date | None] | None = None):
    base = resources.files("remitwatch") / "refdata"
    read = lambda n: json.loads((base / n).read_text())  # noqa: E731
    carc = read("carc.json")
    carc["rows"] = [r for r in carc["rows"] if r["code"] != drop_carc]
    if carc_window:
        code, start, end = carc_window
        for r in carc["rows"]:
            if r["code"] == code:
                r["valid_from"], r["valid_to"] = (start and start.isoformat()), (end and end.isoformat())
    return ReferenceData(carc=CarcTable.model_validate(carc), rarc=RarcTable.model_validate(read("rarc.json")),
                         payers=PayerTable.model_validate(read("payers.json")),
                         group_codes=GroupCodeTable.model_validate(read("group_codes.json")))


def test_oracle_pages_pass_all_checks():
    for cid in claim_ids():
        for claim in (oracle(cid), fixture_claim(cid)):
            for rule in CODE_RULES:
                assert run(rule, claim, cid) == [], (cid, rule.__name__)


def test_unknown_code_goes_to_review():
    (f,) = run(codes.code_carc, oracle("CLM-0001"), "CLM-0001", ref=_ref(drop_carc="45"))
    assert (f.field, f.rule_id, f.found) == ("lines.1.adjustments.0.carc", "CODE-CARC", "45")
    assert f.expected == "code in carc version 2026-12-14 valid on 2025-11-03"
    assert f.source_span is not None and f.source_span.verify(page("CLM-0001")) and f.source_span.text == "45"


@pytest.mark.parametrize("code, unknown", [("197", False), ("1977", True), ("19", True), (" 197", True),
                                           ("0197", True)])
def test_carc_reported_as_is_never_near_matched(code, unknown):
    claim = oracle("CLM-0001")
    claim.lines[0].adjustments[0].carc = quote_on(page("CLM-0001"), "L09", code)
    found = run(codes.code_carc, claim, "CLM-0001")
    if unknown:
        assert [(f.field, f.found) for f in found] == [("lines.1.adjustments.0.carc", code)]
        assert found[0].source_span is None  # not on the page
    else:
        assert found == []


def test_carc_valid_to_the_day_before_remit_date_fires():
    remit = date(2025, 11, 3)
    late = _ref(carc_window=("45", None, date(2025, 11, 2)))
    assert ids(run(codes.code_carc, oracle("CLM-0001"), "CLM-0001", ref=late)) == [
        ("lines.1.adjustments.0.carc", "CODE-CARC")]
    for window in [(None, remit), (remit, None), (remit, remit)]:  # inclusive both ends
        assert run(codes.code_carc, oracle("CLM-0001"), "CLM-0001", ref=_ref(carc_window=("45", *window))) == []
    early = _ref(carc_window=("45", date(2025, 11, 4), None))
    assert len(run(codes.code_carc, oracle("CLM-0001"), "CLM-0001", ref=early)) == 1


def test_unknown_rarc():
    claim = oracle("CLM-0019")
    claim.lines[0].rarcs[0].value = "N9999"
    (f,) = run(codes.code_rarc, claim, "CLM-0019")
    assert (f.field, f.rule_id, f.found) == ("lines.1.rarcs.0", "CODE-RARC", "N9999")
    assert f.expected.startswith("code in rarc version 2026-12-14 valid on ")


@pytest.mark.parametrize("code", ["XX", "co", "C0", "CO "])
def test_unknown_group_code_reported_byte_for_byte(code):
    claim = oracle("CLM-0001")
    claim.lines[0].adjustments[1].group_code.value = code
    (f,) = run(codes.code_group, claim, "CLM-0001")
    assert (f.field, f.rule_id, f.found) == ("lines.1.adjustments.1.group_code", "CODE-GROUP", code)
    assert f.expected == "code in group_codes version 2026-12-17 valid on 2025-11-03"


def test_unknown_payer():
    claim = oracle("CLM-0001")
    claim.payer_name = quote_on(page("CLM-0001"), claim.payer_name.quote.line, "NORTHWIND", "NORTHWIND")
    (f,) = run(codes.code_payer, claim, "CLM-0001")
    assert (f.field, f.rule_id, f.found) == ("payer_id", "CODE-PAYER", "NORTHWIND")
    assert f.expected == "code in payers version 2026-12-14 valid on 2025-11-03"
    assert f.source_span is not None and f.source_span.text == "NORTHWIND"


def test_unknown_codes_still_reported_when_remit_date_unreadable():
    # C->A review #4: with no readable remit date, a code that is in no row of the table on any date is still
    # reported (expected has no date); a code the table knows is not judged (its window needs the date).
    claim = oracle("CLM-0001")
    claim.remit_date.value = "11/03/2025"  # not ISO: remit_date None, SPAN-MISMATCH reports it
    claim.lines[0].adjustments[0].carc.value = "1977"
    claim.lines[0].adjustments[1].group_code.value = "XX"
    claim.payer_name.value = "NOBODY"
    inp = rule_input(claim, page("CLM-0001"), ref=REF)
    assert inp.remit_date is None
    (carc,) = codes.code_carc(inp)
    assert (carc.field, carc.found) == ("lines.1.adjustments.0.carc", "1977")
    assert carc.expected == f"code in carc version {REF.versions['carc']}"
    (group,) = codes.code_group(inp)
    assert (group.field, group.found) == ("lines.1.adjustments.1.group_code", "XX")
    assert group.expected == f"code in group_codes version {REF.group_codes_version}"
    assert codes.code_rarc(inp) == []  # CLM-0001 has no RARC
    (f,) = codes.code_payer(inp)
    assert f.expected == "code in payers version 2026-12-14"


def test_unknown_rarc_reported_when_remit_date_unreadable():
    claim = oracle("CLM-0019")
    claim.remit_date.value = "not a date"
    claim.lines[0].rarcs[0].value = "ZZ999"
    (f,) = codes.code_rarc(rule_input(claim, page("CLM-0019"), ref=REF))
    assert (f.field, f.found) == ("lines.1.rarcs.0", "ZZ999")


def test_known_codes_not_judged_without_remit_date():
    for cid in ("CLM-0001", "CLM-0019"):
        claim = oracle(cid)
        claim.remit_date.value = "not a date"
        inp = rule_input(claim, page(cid), ref=REF)
        assert codes.code_carc(inp) == codes.code_rarc(inp) == codes.code_group(inp) == []


def test_no_reply_gives_nothing():
    for rule in CODE_RULES:
        assert rule(rule_input(None, page("CLM-0001"))) == []


def test_no_fuzzy_lookup_exists():
    # V3-AC2: no code path maps an unknown code to a near match.
    pattern = re.compile(r"difflib|levenshtein|get_close_matches", re.IGNORECASE)
    hits = [str(p) for p in (ROOT / "remitwatch").rglob("*.py") if pattern.search(p.read_text(encoding="utf-8"))]
    assert hits == []
