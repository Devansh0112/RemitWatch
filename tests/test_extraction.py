import hashlib
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from remitwatch.extraction import (
    ExtractedAdjustment,
    ExtractedRemitLine,
    ExtractedRemittance,
    Extracted,
    LineInReview,
    ReviewerEntry,
    Span,
    source_hash,
)
from remitwatch.models import Adjustment, Money, RemitLine, Remittance
from tests.eob_fixtures import (
    EOB_CLM_0008,
    EOB_CLM_0019,
    EOB_CLM_0019_NO_ALLOWED,
    extracted_clm_0019,
    extracted_clm_0019_no_allowed,
    span,
)

def test_round_trip_matches_golden(golden_remits):
    assert extracted_clm_0019().to_plain() == golden_remits["CLM-0019"]


def test_all_fixture_spans_verify():
    ex = extracted_clm_0019()
    assert ex.source_sha256 == source_hash(EOB_CLM_0019)
    for p in [ex.claim_id.proof, ex.payer_id.proof, ex.remit_date.proof,
              ex.payer_claim_control_number.proof, ex.lines[0].billed_amount.proof,
              ex.lines[0].paid_amount.proof, ex.lines[0].adjustments[0].amount.proof]:
        assert p.verify(EOB_CLM_0019)


def test_span_helper_nth_occurrence():
    assert span(EOB_CLM_0008, "$0.00", 1)["start"] > span(EOB_CLM_0008, "$0.00", 0)["start"]


def test_not_printed_allowed_stays_none():
    assert "—" in EOB_CLM_0019_NO_ALLOWED
    assert extracted_clm_0019_no_allowed().verify(EOB_CLM_0019_NO_ALLOWED) == []
    plain = extracted_clm_0019_no_allowed().to_plain()
    assert plain.lines[0].allowed_amount is None


def test_value_without_proof_fails():
    with pytest.raises(ValidationError):
        Extracted[Money].model_validate({"value": "1.00"})


def test_money_rejects_three_decimals():
    with pytest.raises(ValidationError):
        Extracted[Money].model_validate(
            {"value": "1.005", "proof": {"kind": "span", "start": 0, "end": 5, "text": "1.005"}})


@pytest.mark.parametrize("bad", [
    {"start": 5, "end": 5, "text": ""}, {"start": 0, "end": 3, "text": "ab"},
    {"start": -1, "end": 1, "text": "ab"}])
def test_malformed_spans_fail(bad):
    with pytest.raises(ValidationError):
        Span(**bad)


def test_reviewer_entry_needs_timezone():
    with pytest.raises(ValidationError):
        ReviewerEntry(reviewer_id="STAFF-07", entered_at=datetime(2026, 12, 14, 10, 0))


def test_mirror_fields_match_plain():
    assert set(ExtractedAdjustment.model_fields) == set(Adjustment.model_fields)
    assert set(ExtractedRemitLine.model_fields) == set(RemitLine.model_fields)
    assert set(ExtractedRemittance.model_fields) == set(Remittance.model_fields) | {"source_sha256"}


def test_source_hash():
    assert source_hash("abc") == hashlib.sha256(b"abc").hexdigest()


def test_line_both_ready_and_in_review_refused():
    data = extracted_clm_0019().model_dump(mode="json")
    data["lines_in_review"] = [{"line_number": 1, "problems": ["x"]}]
    with pytest.raises(ValidationError):
        ExtractedRemittance.model_validate(data)


def test_reviewer_id_not_empty():
    with pytest.raises(ValidationError):
        ReviewerEntry(reviewer_id="", entered_at=datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc))


def test_strict_line_number_rejects_bool():
    with pytest.raises(ValidationError):
        LineInReview(line_number=True, problems=["x"])
    data = extracted_clm_0019().model_dump(mode="json")
    data["lines"][0]["line_number"] = True
    with pytest.raises(ValidationError):
        ExtractedRemittance.model_validate(data)


def test_extracted_duplicate_line_numbers_refused():
    data = extracted_clm_0019().model_dump(mode="json")
    data["lines"] = data["lines"] * 2
    with pytest.raises(ValidationError, match="duplicate"):
        ExtractedRemittance.model_validate(data)
    data = extracted_clm_0019().model_dump(mode="json")
    data["lines"] = []
    data["lines_in_review"] = [{"line_number": 2, "problems": ["x"]}] * 2
    with pytest.raises(ValidationError, match="duplicate"):
        ExtractedRemittance.model_validate(data)
