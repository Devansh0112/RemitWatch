import pytest

from remitwatch.extraction import (
    ExtractedRemitLine,
    LineInReview,
    Span,
    apply_verification,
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
    result = apply_verification(_tampered_line(), EOB_CLM_0019)
    assert result.remittance.lines == []
    assert result.remittance.lines_in_review == [
        LineInReview(line_number=1, problems=["paid_amount: span does not match source"])
    ]
    assert result.remittance.to_plain().lines_in_review == [1]


def test_wrong_source_sends_whole_eob_to_review():
    result = apply_verification(extracted_clm_0019(), EOB_CLM_0008)
    assert result.remittance is None
    assert result.header_problems == ["source_sha256: does not match source"]


def test_bad_header_span_sends_whole_eob_to_review():
    result = apply_verification(_tampered_header(), EOB_CLM_0019)
    assert result.remittance is None
    assert result.header_problems == ["claim_id: span does not match source"]


def test_assemble_clean():
    result = assemble(CLM_0008_HEADER, [CLM_0008_LINE_1, CLM_0008_LINE_2_REVIEWED], EOB_CLM_0008)
    assert result.header_problems == []
    assert result.remittance.lines_in_review == []
    assert [l.line_number for l in result.remittance.lines] == [1, 2]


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
    done = resolve_review(r, fixed)
    assert done.lines_in_review == [] and [l.line_number for l in done.lines] == [1, 2]
    assert done.verify(EOB_CLM_0008) == [] and done.reviewer_entry_count() == 1
    assert done.to_plain().lines == golden_remits["CLM-0008"].lines


def test_resolve_review_rejects_line_not_in_review():
    with pytest.raises(ValueError):
        resolve_review(extracted_clm_0019(), extracted_clm_0019().lines[0])


def test_non_ascii_text_keeps_offsets():
    source = "Patient: SYN-Zoë Ito — Paid $12.00"
    s = span(source, "$12.00")
    assert Span(**s).verify(source)
