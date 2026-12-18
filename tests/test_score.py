import subprocess
import sys
from pathlib import Path

import pytest

from remitwatch.eval.score import format_report, score_page, summarize
from remitwatch.extractor import extract
from remitwatch.extractor.reply import ModelReply, Quote, QuotedValue
from remitwatch.reference import load_reference_data
from tests.oracle_fixtures import claim_ids, oracle, page

REF = load_reference_data()
# verifier/grounding: extraction no longer holds on rules (PLAN section 1); these holds come back when verifier/eval
# passes score_page(held=verdict.status == "review") (OD2). strict: the marker must be removed at integration.
_HOLD_MOVED = pytest.mark.xfail(strict=True, reason="hold moved to the verifier; verifier/eval wires score_page(held=)")
ROOT = Path(__file__).resolve().parent.parent


class _Replay:
    def __init__(self, claim):
        self.raw = ModelReply(claims=[claim]).model_dump_json()

    def read(self, labeled_page):
        return self.raw, "test"


def _review(cid, result) -> bool:
    """OD2: the verifier's verdict decides held. On a branch where the verifier is still a stub, extraction's
    own holds are all there is (held=False adds nothing)."""
    try:
        from remitwatch.verifier.context import load_claim_contexts
        from remitwatch.verifier.core import verify

        context = load_claim_contexts(ROOT / "data" / "golden").get(cid)
        return verify(result, claim_id=cid, page=page(cid), ref=REF, context=context).status == "review"
    except (NotImplementedError, ImportError):
        return False


def _score(cid, claim):
    result = extract(page(cid), _Replay(claim), REF)
    return score_page(oracle(cid), result, REF, held=_review(cid, result))


def _by(outcomes, field, line=None):
    return [o.outcome for o in outcomes if o.field == field and o.line_number == line]


def test_oracle_run_scores_all_right():
    outcomes = [o for cid in claim_ids() for o in _score(cid, oracle(cid))]
    assert outcomes and {o.outcome for o in outcomes} == {"right"}
    report = summarize(outcomes)
    assert (report.wrong_passed, report.wrong_blank, report.held_share) == (0, 0, 0.0)


@_HOLD_MOVED
def test_wrong_value_caught_by_balance():
    claim = oracle("CLM-0001")
    line = claim.lines[0]
    line.paid_amount = line.allowed_amount.model_copy(deep=True)
    outcomes = _score("CLM-0001", claim)
    assert _by(outcomes, "paid_amount", 1) == ["held"]
    assert summarize(outcomes).wrong_passed == 0


def test_wrong_value_that_passed():
    # Known limit (spec, Risks): procedure codes swapped between two lines pass every check.
    claim = oracle("CLM-0007")
    l1, l2 = claim.lines
    l1.cpt, l2.cpt = l2.cpt, l1.cpt
    outcomes = _score("CLM-0007", claim)
    assert _by(outcomes, "cpt", 1) == ["wrong"] and _by(outcomes, "cpt", 2) == ["wrong"]
    report = summarize(outcomes)
    assert report.wrong_passed == 2
    assert {o.field for o in report.wrong_values} == {"cpt"}


@_HOLD_MOVED
def test_adjustment_from_another_line_is_held_not_passed():
    claim = oracle("CLM-0001")
    pr = claim.lines[0].adjustments[1].group_code
    claim.lines[0].adjustments[0].group_code = pr.model_copy(deep=True)
    outcomes = _score("CLM-0001", claim)
    assert _by(outcomes, "adjustments", 1) == ["held"]
    assert summarize(outcomes).wrong_passed == 0


def test_wrong_blank():
    claim = oracle("CLM-0001")
    claim.lines[0].allowed_amount = None
    outcomes = _score("CLM-0001", claim)
    assert _by(outcomes, "allowed_amount", 1) == ["wrong_blank"]
    report = summarize(outcomes)
    assert (report.wrong_passed, report.wrong_blank) == (0, 1)


def test_printed_value_where_blank_expected_is_wrong():
    claim = oracle("CLM-0019")
    q = claim.lines[0].paid_amount
    claim.lines[0].allowed_amount = QuotedValue(value=q.value, quote=Quote(**q.quote.model_dump()))
    assert _by(_score("CLM-0019", claim), "allowed_amount", 1) == ["wrong"]


@_HOLD_MOVED
def test_line_in_review_is_held():
    claim = oracle("CLM-0008")
    claim.lines[1].adjustments = []
    outcomes = _score("CLM-0008", claim)
    assert _by(outcomes, "paid_amount", 2) == ["held"]
    # line 1 is right (extraction-only hold) or held with the whole remittance (verifier review, OD1); never wrong
    assert _by(outcomes, "paid_amount", 1) in (["right"], ["held"]) and summarize(outcomes).wrong_passed == 0


@_HOLD_MOVED
def test_dropped_line_is_held():
    claim = oracle("CLM-0008")
    claim.lines = claim.lines[:1]
    outcomes = _score("CLM-0008", claim)
    assert {o.outcome for o in outcomes} == {"held"}
    assert summarize(outcomes).held_share == 1.0


def test_format_report_leads_with_three_numbers():
    outcomes = _score("CLM-0001", oracle("CLM-0001"))
    text = format_report(summarize(outcomes), model="test", run_date="2026-12-15")
    head = text.splitlines()[:8]
    joined = "\n".join(head)
    assert "Wrong values that passed every check: 0" in joined
    assert "Wrong blanks: 0" in joined
    assert "Held for review: 0.0%" in joined


def test_run_accuracy_oracle_script():
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_accuracy.py"), "--reader", "oracle"],
        check=True, capture_output=True, text=True,
    ).stdout
    assert "Wrong values that passed every check: 0" in out


@_HOLD_MOVED
def test_extra_claim_on_page_is_wrong():
    claim = oracle("CLM-0001")
    other = oracle("CLM-0001")
    other.claim_id.value = "CLM-9999"

    class _Two:
        def read(self, labeled_page):
            return ModelReply(claims=[claim, other]).model_dump_json(), "test"

    outcomes = score_page(oracle("CLM-0001"), extract(page("CLM-0001"), _Two(), REF), REF)
    # the extra claim's ID is not proven by the page, so it went to review: held, not passed
    assert [o.outcome for o in outcomes if o.field == "extra_claim"] == ["held"]
    assert {o.outcome for o in outcomes if o.field != "extra_claim"} == {"right"}


def test_replay_reruns_extraction_on_saved_replies(tmp_path):
    from remitwatch.extractor.readers import OracleReader
    from tests.oracle_fixtures import oracle_reply

    ids = claim_ids()
    reader = OracleReader({c: page(c) for c in ids}, {c: oracle_reply(c) for c in ids})
    runs = tmp_path / "saved-model"
    runs.mkdir()
    for cid in ids:
        result = extract(page(cid), reader, REF)
        # make the saved result itself look held, so only a re-run can score it right
        held = result.model_copy(update={"claims": []})
        (runs / f"{cid}.json").write_text(held.model_dump_json())
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_accuracy.py"), "--replay", str(runs)],
        check=True, capture_output=True, text=True, cwd=tmp_path,
    ).stdout
    assert "Held for review: 0.0%" in out
    (ROOT / "docs" / "reports" / "extraction-accuracy-saved-model.md").unlink()


def test_held_flag_marks_every_field_held():
    # OD2: a verifier review counts as held, even when the assembled remittance exists.
    outcomes = score_page(oracle("CLM-0002"), extract(page("CLM-0002"), _Replay(oracle("CLM-0002")), REF), REF,
                          held=True)
    assert outcomes and {o.outcome for o in outcomes} == {"held"}
    assert summarize(outcomes).held_share == 1.0


def test_held_flag_default_is_unchanged():
    result = extract(page("CLM-0002"), _Replay(oracle("CLM-0002")), REF)
    assert score_page(oracle("CLM-0002"), result, REF) == score_page(oracle("CLM-0002"), result, REF, held=False)
