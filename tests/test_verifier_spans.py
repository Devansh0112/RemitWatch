"""SPAN-* rules (owner Arjun). One unit test per id (V2-AC2), plus the golden no-false-hold sweep.

`rule_input` is the test-side builder of a RuleInput (core.verify, Chloe's, builds the real one). Other A-owned
test files import it from here.
"""

from __future__ import annotations

from datetime import date
from functools import cache
from pathlib import Path

import pytest

from remitwatch.extraction import Span
from remitwatch.extractor.build import build_and_assemble
from remitwatch.extractor.reply import ModelReply, ReplyClaim
from remitwatch.llm.replay import load_extraction_replays
from remitwatch.reference import ReferenceData, UnknownCode, load_reference_data
from remitwatch.verifier import spans
from remitwatch.verifier.models import RuleInput
from tests.oracle_fixtures import claim_ids, oracle, page, quote_on

REF = load_reference_data()
ROOT = Path(__file__).resolve().parent.parent
FIXTURE_RUN = ROOT / "data" / "eobs" / "runs" / "claude-opus-5-5"
SPAN_RULES = (spans.span_missing, spans.span_not_found, spans.span_mismatch, spans.span_offset, spans.span_adj_line)


def _iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def rule_input(claim: ReplyClaim | None, source: str, *, ref: ReferenceData = REF, remittance="build",
               context=None, claim_id: str | None = None) -> RuleInput:
    if remittance == "build":
        remittance = None if claim is None else build_and_assemble(claim, source, ref).remittance
    payer_id = None
    if claim is not None:
        try:
            payer_id = ref.payer_by_name(claim.payer_name.value).payer_id
        except UnknownCode:
            payer_id = None
    return RuleInput(
        claim_id=claim_id or (claim.claim_id.value if claim else "CLM-0000"), page=source, reply=claim,
        remittance=remittance, assembly_problems=(),
        remit_date=None if claim is None else _iso(claim.remit_date.value),
        payer_id=payer_id, context=context, ref=ref)


@cache
def _fixture_raw() -> dict:
    replies, _model = load_extraction_replays(FIXTURE_RUN)
    return {cid: raw for (_purpose, cid), raw in replies.items()}


def fixture_claim(cid: str) -> ReplyClaim:
    (claim,) = [c for c in ModelReply.model_validate_json(_fixture_raw()[cid]).claims if c.claim_id.value == cid]
    return claim


def ids(findings) -> list[tuple[str, str]]:
    return [(f.field, f.rule_id) for f in findings]


def run(rule, claim, cid, **kw):
    return rule(rule_input(claim, page(cid), **kw))


# ---------------------------------------------------------------- golden: no false holds

def test_oracle_and_fixture_replies_have_no_span_findings():
    assert len(claim_ids()) == 50 and len(_fixture_raw()) == 50
    for cid in claim_ids():
        for claim in (oracle(cid), fixture_claim(cid)):
            for rule in SPAN_RULES:
                assert run(rule, claim, cid) == [], (cid, rule.__name__)


def test_no_reply_or_no_remittance_gives_nothing():
    for rule in SPAN_RULES:
        assert rule(rule_input(None, page("CLM-0001"))) == []


# ---------------------------------------------------------------- SPAN-MISSING

@pytest.mark.parametrize("text, line", [("", "L09"), ("   ", "L09"), ("67.00", "9"), ("67.00", "line 9"),
                                         ("67.00", ""), ("67.00", "L09\n")])
def test_span_missing_blank_quote_or_bad_label(text, line):
    claim = oracle("CLM-0001")
    claim.lines[0].paid_amount.quote.text = text
    claim.lines[0].paid_amount.quote.line = line
    found = run(spans.span_missing, claim, "CLM-0001")
    assert ids(found) == [("lines.1.paid_amount", "SPAN-MISSING")]
    assert found[0].found == "67.00" and found[0].source_span is None
    # exclusive with SPAN-NOT-FOUND by construction
    assert run(spans.span_not_found, claim, "CLM-0001") == []


def test_span_missing_header_field():
    claim = oracle("CLM-0001")
    claim.remit_date.quote.text = ""
    assert ids(run(spans.span_missing, claim, "CLM-0001")) == [("remit_date", "SPAN-MISSING")]
    assert run(spans.span_mismatch, claim, "CLM-0001") == []  # a blank quote is SPAN-MISSING only


# ---------------------------------------------------------------- SPAN-NOT-FOUND

def test_wrong_quote_sends_line_to_review():
    claim = oracle("CLM-0008")
    paid = claim.lines[1].paid_amount
    claim.lines[1].paid_amount = quote_on(page("CLM-0008"), paid.quote.line, "76.00", "76.00")
    found = run(spans.span_not_found, claim, "CLM-0008")
    assert ids(found) == [("lines.2.paid_amount", "SPAN-NOT-FOUND")]
    assert found[0].found == "76.00" and found[0].source_span is None and found[0].expected is None


def test_missing_claim_id_quote():
    claim = oracle("CLM-0001")
    claim.claim_id.quote.line = "L01"
    assert ids(run(spans.span_not_found, claim, "CLM-0001")) == [("claim_id", "SPAN-NOT-FOUND")]


@pytest.mark.parametrize("line, occurrence", [("L999", 1), ("L09", 0), ("L09", 99)])
def test_span_not_found_out_of_range(line, occurrence):
    claim = oracle("CLM-0001")
    claim.lines[0].paid_amount.quote.line = line
    claim.lines[0].paid_amount.quote.occurrence = occurrence
    assert ids(run(spans.span_not_found, claim, "CLM-0001")) == [("lines.1.paid_amount", "SPAN-NOT-FOUND")]


def test_field_span_occurrence_rule_unchanged():
    # L14 has "0.00" as a whole token 4 times and as an appearance 6 times: occurrence 7 is beyond both, so the
    # field span still fails (field spans keep the strict rule; only R-TOTALS is value-only, CLM-0027 ruling).
    claim = oracle("CLM-0027")
    claim.lines[0].paid_amount.quote.occurrence = 7
    assert ids(run(spans.span_not_found, claim, "CLM-0027")) == [("lines.1.paid_amount", "SPAN-NOT-FOUND")]


def test_payer_quote_not_found_is_reported_on_payer_id():
    claim = oracle("CLM-0001")
    claim.payer_name.quote.text = "SOUTHWIND HEALTH"
    assert ids(run(spans.span_not_found, claim, "CLM-0001")) == [("payer_id", "SPAN-NOT-FOUND")]


def test_adjustment_and_rarc_paths_are_zero_based():
    claim = oracle("CLM-0019")
    claim.lines[0].adjustments[0].carc.quote.text = "ZZZ"
    claim.lines[0].rarcs[0].quote.text = "ZZZ"
    assert ids(run(spans.span_not_found, claim, "CLM-0019")) == [
        ("lines.1.adjustments.0.carc", "SPAN-NOT-FOUND"), ("lines.1.rarcs.0", "SPAN-NOT-FOUND")]


# ---------------------------------------------------------------- SPAN-MISMATCH

def test_value_disagrees_with_quote():
    claim = oracle("CLM-0001")
    billed = claim.lines[0].billed_amount
    claim.lines[0].paid_amount = quote_on(page("CLM-0001"), billed.quote.line, billed.quote.text, "67.00",
                                          billed.quote.occurrence)
    (f,) = run(spans.span_mismatch, claim, "CLM-0001")
    assert (f.field, f.rule_id, f.found) == ("lines.1.paid_amount", "SPAN-MISMATCH", "67.00")
    assert f.expected == "150.00"  # money as a 2-dp string
    assert isinstance(f.source_span, Span) and f.source_span.verify(page("CLM-0001"))


def test_unparseable_value():
    claim = oracle("CLM-0001")
    claim.lines[0].paid_amount.value = "abc"
    (f,) = run(spans.span_mismatch, claim, "CLM-0001")
    assert (f.field, f.found, f.expected) == ("lines.1.paid_amount", "abc", "67.00")


def test_text_values_compare_exactly():
    claim = oracle("CLM-0001")
    claim.lines[0].cpt.value = claim.lines[0].cpt.value + " "
    assert ids(run(spans.span_mismatch, claim, "CLM-0001")) == [("lines.1.cpt", "SPAN-MISMATCH")]


def test_compact_service_date_cannot_prove_remit_date():
    # V2-AC4: MMDDYY is how service dates print, so a service date quote never proves the remit date.
    claim = oracle("CLM-0001")
    src = page("CLM-0001")
    label, text = next((f"L{i + 1:02d}", tok) for i, line in enumerate(src.splitlines())
                       for tok in line.split() if len(tok) == 6 and tok.isdigit())
    claim.remit_date = quote_on(src, label, text, f"20{text[4:]}-{text[:2]}-{text[2:4]}")
    assert ids(run(spans.span_mismatch, claim, "CLM-0001")) == [("remit_date", "SPAN-MISMATCH")]


# ---------------------------------------------------------------- SPAN-ADJ-LINE

def test_adjustment_parts_from_different_lines_go_to_review():
    claim = oracle("CLM-0007")
    a0, a1 = claim.lines[0].adjustments
    a0.carc, a1.carc = a1.carc, a0.carc  # CO-3 89.00 and PR-45 40.00, still balances
    found = run(spans.span_adj_line, claim, "CLM-0007")
    assert ids(found) == [("lines.1.adjustments.0", "SPAN-ADJ-LINE"), ("lines.1.adjustments.1", "SPAN-ADJ-LINE")]
    assert all(f.found.count(",") == 1 for f in found)  # the two cited labels, never page text
    # each part is still on the page and still agrees, so no other span rule fires
    for rule in (spans.span_missing, spans.span_not_found, spans.span_mismatch):
        assert run(rule, claim, "CLM-0007") == []


# ---------------------------------------------------------------- SPAN-OFFSET: see tests/test_review.py


# ---------------------------------------------------------------- SPAN-MISMATCH: sign context (C->A review #1)

_PR3 = "PR-3       25.00"  # CLM-0001 L10: the reply quotes "25.00" for this adjustment amount


@pytest.mark.parametrize("printed", ["PR-3      -25.00", "PR-3       25.00-", "PR-3      (25.00)",
                                     "PR-3     -$25.00", "PR-3    ($25.00)"])
def test_signed_page_amount_does_not_ground_an_unsigned_value(printed):
    src = page("CLM-0001").replace(_PR3, printed)
    assert src != page("CLM-0001")
    claim = oracle("CLM-0001")
    inp = rule_input(claim, src)
    (f,) = spans.span_mismatch(inp)
    assert (f.field, f.rule_id, f.found, f.expected) == ("lines.1.adjustments.1.amount", "SPAN-MISMATCH", "25.00",
                                                         "-25.00")
    assert f.source_span is not None and f.source_span.text == "25.00" and f.source_span.verify(src)


def test_signed_value_quoting_its_sign_is_fine():
    src = page("CLM-0001").replace(_PR3, "PR-3      -25.00")
    claim = oracle("CLM-0001")
    claim.lines[0].adjustments[1].amount = quote_on(src, "L10", "-25.00", "-25.00")
    assert spans.span_mismatch(rule_input(claim, src)) == []


@pytest.mark.parametrize("text, target, signed", [
    ("PR-3 -25.00", "25.00", True), ("PR-3 25.00-", "25.00", True), ("x (25.00) y", "25.00", True),
    ("x -$25.00", "25.00", True), ("x $-25.00", "25.00", True), ("x ($25.00)", "25.00", True),
    ("PR-3 25.00", "25.00", False), ("CO-45 58.00", "45", False), ("x $25.00", "25.00", False),
    ("x (25.00", "25.00", False), ("-25.00", "-25.00", False), ("25.00", "25.00", False)])
def test_span_signed_in(text, target, signed):
    start = text.index(target)
    assert Span(start=start, end=start + len(target), text=target).signed_in(text) is signed


# ---------------------------------------------------------------- SPAN-MISMATCH: hyphen suffix on IDs (C->A #2)

def test_hyphen_suffix_does_not_ground_claim_id():
    src = page("CLM-0001").replace("ACNT CLM-0001  ", "ACNT CLM-0001-B ")
    (f,) = spans.span_mismatch(rule_input(oracle("CLM-0001"), src))
    assert (f.field, f.found, f.expected) == ("claim_id", "CLM-0001", "CLM-0001-B")


def test_hyphen_suffix_does_not_ground_cpt():
    src = page("CLM-0001").replace("99213     ", "99213-25  ")
    (f,) = spans.span_mismatch(rule_input(oracle("CLM-0001"), src))
    assert (f.field, f.found, f.expected) == ("lines.1.cpt", "99213", "99213-25")


# ---------------------------------------------------------------- SPAN-OFFSET: value-to-span (C->A #3)

def _assembled(cid):
    return build_and_assemble(oracle(cid), page(cid), REF).remittance


def _set_value(extracted, value):
    return extracted.model_copy(update={"value": value})


def test_assembled_value_that_disagrees_with_its_span_is_reported():
    from decimal import Decimal

    r = _assembled("CLM-0001")
    line = r.lines[0]
    line = line.model_copy(update={"paid_amount": _set_value(line.paid_amount, Decimal("670.00"))})
    bad = r.model_copy(update={"lines": [line], "claim_id": _set_value(r.claim_id, "CLM-0002")})
    found = spans.span_offset(rule_input(oracle("CLM-0001"), page("CLM-0001"), remittance=bad))
    assert [(f.field, f.rule_id, f.found, f.expected) for f in found] == [
        ("claim_id", "SPAN-OFFSET", "CLM-0002", "CLM-0001"),
        ("lines.1.paid_amount", "SPAN-OFFSET", "670.00", "67.00")]
    assert all(f.source_span is not None and f.source_span.verify(page("CLM-0001")) for f in found)


def test_value_check_also_runs_without_a_reply():
    from datetime import date as _date

    r = _assembled("CLM-0001")
    bad = r.model_copy(update={"remit_date": _set_value(r.remit_date, _date(2025, 11, 4))})
    (f,) = spans.span_offset(rule_input(None, page("CLM-0001"), remittance=bad))
    assert (f.field, f.found, f.expected) == ("remit_date", "2025-11-04", "2025-11-03")


def test_reply_mismatch_is_not_reported_twice():
    # The reply already disagrees with its quote: SPAN-MISMATCH reports it; SPAN-OFFSET does not repeat it.
    claim = oracle("CLM-0001")
    claim.lines[0].paid_amount.value = "76.00"
    assert ids(spans.span_mismatch(rule_input(claim, page("CLM-0001")))) == [("lines.1.paid_amount", "SPAN-MISMATCH")]
    assert spans.span_offset(rule_input(claim, page("CLM-0001"))) == []
