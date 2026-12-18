import pytest

from remitwatch.extraction import (
    ExtractedRemitLine,
    LineInReview,
    Span,
    assemble,
    line_or_review,
    resolve_review,
)
from tests.eob_fixtures import (
    CLM_0008_HEADER,
    CLM_0008_LINE_1,
    CLM_0008_LINE_2_NO_CARC,
    CLM_0008_LINE_2_REVIEWED,
    EOB_CLM_0008,
    EOB_CLM_0019,
    extracted_clm_0019,
    span,
)
from remitwatch.verifier.spans import span_offset
from tests.test_verifier_spans import rule_input


def _offset(remittance, source):
    """SPAN-OFFSET (E11 moved out of assemble): (field, found) per stored span that fails against source."""
    return [(f.field, f.found) for f in span_offset(rule_input(None, source, remittance=remittance))]


def _shift(proof: Span) -> Span:
    return proof.model_copy(update={"start": proof.start + 1, "end": proof.end + 1})


def _tampered_line():
    r = extracted_clm_0019()
    line = r.lines[0]
    paid = line.paid_amount.model_copy(update={"proof": _shift(line.paid_amount.proof)})
    return r.model_copy(update={"lines": [line.model_copy(update={"paid_amount": paid})]})


def _tampered_header():
    r = extracted_clm_0019()
    cid = r.claim_id.model_copy(update={"proof": _shift(r.claim_id.proof)})
    return r.model_copy(update={"claim_id": cid})


def test_clean_remittance_verifies():
    assert extracted_clm_0019().verify(EOB_CLM_0019) == []


def test_bad_span_is_reported():
    assert "lines.0.paid_amount" in _tampered_line().verify(EOB_CLM_0019)


def test_verify_reports_nested_paths():
    r = extracted_clm_0019()
    line = r.lines[0]
    adj = line.adjustments[0]
    adj = adj.model_copy(update={"carc": adj.carc.model_copy(update={"proof": _shift(adj.carc.proof)})})
    rarc = line.rarcs[0].model_copy(update={"proof": _shift(line.rarcs[0].proof)})
    line = line.model_copy(update={"adjustments": [adj], "rarcs": [rarc]})
    bad = r.model_copy(update={"lines": [line]})
    assert set(bad.verify(EOB_CLM_0019)) == {"lines.0.adjustments.0.carc", "lines.0.rarcs.0"}


def test_verify_reports_hash_mismatch():
    assert "source_sha256" in extracted_clm_0019().verify(EOB_CLM_0008)


def test_bad_line_span_moves_line_to_review():
    bad = _tampered_line()
    (f,) = span_offset(rule_input(None, EOB_CLM_0019, remittance=bad))
    assert (f.field, f.rule_id) == ("lines.1.paid_amount", "SPAN-OFFSET")
    assert f.source_span == bad.lines[0].paid_amount.proof and f.found == f.source_span.text


def test_wrong_source_sends_whole_eob_to_review():
    found = _offset(extracted_clm_0019(), EOB_CLM_0008)
    assert ("source_sha256", extracted_clm_0019().source_sha256) in found


def test_bad_header_span_sends_whole_eob_to_review():
    assert _offset(_tampered_header(), EOB_CLM_0019) == [("claim_id", _tampered_header().claim_id.proof.text)]


def test_assemble_clean():
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1], EOB_CLM_0008)
    assert result.header_problems == []
    assert result.remittance.lines_in_review == []
    assert [l.line_number for l in result.remittance.lines] == [1]
    assert result.remittance.reviewer_entry_count() == 0


def test_line_or_review_returns_line_when_valid():
    assert isinstance(line_or_review(CLM_0008_LINE_1), ExtractedRemitLine)


def test_missing_carc_sends_only_that_line_to_review(golden_remits):
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008)
    r = result.remittance
    assert [l.line_number for l in r.lines] == [1]
    assert r.lines_in_review[0].line_number == 2
    assert any(p.startswith("adjustments.0.carc") for p in r.lines_in_review[0].problems)
    plain = r.to_plain()
    assert plain.lines_in_review == [2] and plain.lines == golden_remits["CLM-0008"].lines[:1]


def test_all_lines_in_review_keeps_remittance():
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008)
    assert result.remittance.lines == []
    assert [r.line_number for r in result.remittance.lines_in_review] == [2]


def test_missing_payer_sends_whole_eob_to_review():
    header = {k: v for k, v in CLM_0008_HEADER.items() if k != "payer_id"}
    result = assemble(header, [CLM_0008_LINE_1], EOB_CLM_0008)
    assert result.remittance is None
    assert any(p.startswith("payer_id") for p in result.header_problems)


def test_reviewer_fills_missing_carc(golden_remits):
    r = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008).remittance
    fixed = ExtractedRemitLine.model_validate(CLM_0008_LINE_2_REVIEWED)
    done = resolve_review(r, fixed, EOB_CLM_0008)
    assert done.lines_in_review == [] and [l.line_number for l in done.lines] == [1, 2]
    assert done.verify(EOB_CLM_0008) == [] and done.reviewer_entry_count() == 1
    assert done.to_plain().lines == golden_remits["CLM-0008"].lines


def test_resolve_review_rejects_line_not_in_review():
    with pytest.raises(ValueError):
        resolve_review(extracted_clm_0019(), extracted_clm_0019().lines[0], EOB_CLM_0019)


def test_non_ascii_text_keeps_offsets():
    source = "Patient: SYN-Zoë Ito — Paid $12.00"
    s = span(source, "$12.00")
    assert Span(**s).verify(source)


@pytest.mark.parametrize("bad", ["missing", 0, "abc", True])
def test_unidentifiable_line_sends_whole_eob_to_review(bad):
    broken = {k: v for k, v in CLM_0008_LINE_2_NO_CARC.items() if k != "line_number"}
    if bad != "missing":
        broken["line_number"] = bad
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, broken], EOB_CLM_0008)
    assert result.remittance is None
    assert result.header_problems[0].startswith("lines.1.line_number")


def _two_line_clm_0008():
    r = assemble(
        CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008
    ).remittance
    fixed = ExtractedRemitLine.model_validate(CLM_0008_LINE_2_REVIEWED)
    return resolve_review(r, fixed, EOB_CLM_0008)


def _tamper(line, field):
    ex = getattr(line, field)
    return line.model_copy(update={field: ex.model_copy(update={"proof": _shift(ex.proof)})})


def test_failing_line_moves_and_other_line_stays_ready():
    r = _two_line_clm_0008()
    bad = r.model_copy(update={"lines": [_tamper(r.lines[0], "paid_amount"), r.lines[1]]})
    assert [f for f, _ in _offset(bad, EOB_CLM_0008)] == ["lines.1.paid_amount"]  # line 2 is clean


def test_new_failure_merges_with_existing_review_sorted():
    r = _two_line_clm_0008()
    pre = LineInReview(line_number=2, problems=["adjustments.0.carc: Field required"])
    bad = r.model_copy(
        update={"lines": [_tamper(r.lines[0], "paid_amount")], "lines_in_review": [pre]}
    )
    assert [f for f, _ in _offset(bad, EOB_CLM_0008)] == ["lines.1.paid_amount"]


def test_span_offset_paths_use_line_numbers_not_list_index():
    r = _two_line_clm_0008()
    pre = LineInReview(line_number=1, problems=["x"])
    bad = r.model_copy(update={"lines": [_tamper(r.lines[1], "paid_amount")], "lines_in_review": [pre]})
    assert [f for f, _ in _offset(bad, EOB_CLM_0008)] == ["lines.2.paid_amount"]  # lines[0] is line 2


def test_span_offset_reports_nested_adjustment_and_rarc_paths():
    r = extracted_clm_0019()
    line = r.lines[0]
    adj = line.adjustments[0]
    adj = adj.model_copy(update={"carc": adj.carc.model_copy(update={"proof": _shift(adj.carc.proof)})})
    rarc = line.rarcs[0].model_copy(update={"proof": _shift(line.rarcs[0].proof)})
    bad = r.model_copy(update={"lines": [line.model_copy(update={"adjustments": [adj], "rarcs": [rarc]})]})
    assert [f for f, _ in _offset(bad, EOB_CLM_0019)] == ["lines.1.adjustments.0.carc", "lines.1.rarcs.0"]


def test_reviewer_entry_proofs_are_not_span_checked():
    done = _two_line_clm_0008()
    assert done.reviewer_entry_count() == 1 and _offset(done, EOB_CLM_0008) == []


REVIEWER = {"kind": "reviewer", "reviewer_id": "STAFF-07", "entered_at": "2026-12-14T10:00:00Z"}


def test_assemble_refuses_reviewer_proof_on_line():
    forged = {**CLM_0008_LINE_1, "paid_amount": {"value": "999.00", "proof": REVIEWER}}
    result = assemble(CLM_0008_HEADER, [forged, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008)
    r = result.remittance
    assert r.lines == []
    assert r.lines_in_review[0].line_number == 1
    assert "paid_amount: reviewer entry not allowed from extraction" in r.lines_in_review[0].problems
    assert r.reviewer_entry_count() == 0


def test_assemble_refuses_reviewer_proof_in_header():
    header = {**CLM_0008_HEADER, "claim_id": {"value": "CLM-0008", "proof": REVIEWER}}
    result = assemble(header, [CLM_0008_LINE_1], EOB_CLM_0008)
    assert result.remittance is None
    assert "claim_id: reviewer entry not allowed from extraction" in result.header_problems


def test_assemble_refuses_reviewer_entry_even_in_broken_line():
    broken = {**CLM_0008_LINE_2_REVIEWED}  # reviewer carc, otherwise valid
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, broken], EOB_CLM_0008)
    r = result.remittance
    assert [l.line_number for l in r.lines] == [1]
    assert "adjustments.0.carc: reviewer entry not allowed from extraction" in r.lines_in_review[0].problems


def test_resolve_review_rejects_bad_span():
    r = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008).remittance
    bad = ExtractedRemitLine.model_validate(
        {**CLM_0008_LINE_2_REVIEWED,
         "paid_amount": {"value": "0.00", "proof": span(EOB_CLM_0008, "$0.00", 0)}}
    )
    bad = bad.model_copy(update={"paid_amount": bad.paid_amount.model_copy(
        update={"proof": _shift(bad.paid_amount.proof)})})
    with pytest.raises(ValueError, match="paid_amount"):
        resolve_review(r, bad, EOB_CLM_0008)


def test_resolve_review_rejects_wrong_source():
    r = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_NO_CARC], EOB_CLM_0008).remittance
    fixed = ExtractedRemitLine.model_validate(CLM_0008_LINE_2_REVIEWED)
    with pytest.raises(ValueError, match="source_sha256"):
        resolve_review(r, fixed, EOB_CLM_0019)


@pytest.mark.parametrize("dupes", [
    [CLM_0008_LINE_1, CLM_0008_LINE_1],
    [CLM_0008_LINE_2_NO_CARC, CLM_0008_LINE_2_NO_CARC],
])
def test_assemble_duplicate_line_numbers_go_to_header(dupes):
    result = assemble(CLM_0008_HEADER, dupes, EOB_CLM_0008)
    assert result.remittance is None
    assert "lines.1.line_number: duplicate line number" in result.header_problems[0]


@pytest.mark.parametrize("junk", [None, "junk", [1]])
def test_assemble_non_object_lines_do_not_crash(junk):
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, junk], EOB_CLM_0008)
    assert result.remittance is None
    assert result.header_problems == ["lines.1: line is not an object"]


def test_empty_loc_error_uses_remittance_path():
    result = assemble(CLM_0008_HEADER, [], EOB_CLM_0008)
    assert result.remittance is None
    assert result.header_problems[0].startswith("remittance:")


def test_header_problems_reported_alongside_unidentifiable_line():
    header = {k: v for k, v in CLM_0008_HEADER.items() if k != "payer_id"}
    result = assemble(header, [{"cpt": "x"}], EOB_CLM_0008)
    assert result.remittance is None
    assert any(p.startswith("lines.0.line_number") for p in result.header_problems)
    assert any(p.startswith("payer_id") for p in result.header_problems)
    assert not any(p.startswith("remittance:") for p in result.header_problems)


def test_true_is_not_line_one():
    line = {**CLM_0008_LINE_1, "line_number": True}
    result = assemble(CLM_0008_HEADER, [line], EOB_CLM_0008)
    assert result.remittance is None
