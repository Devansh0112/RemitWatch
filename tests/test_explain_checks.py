"""Deterministic explain checks against the answer key (P2-5 AC2-AC4); no LLM judge."""

from __future__ import annotations

import pytest

from remitwatch.agent import checks, loop, models, scripted
from remitwatch.agent.proposals import ProposalStore
from tests import agent_fixtures as fx


@pytest.fixture(scope="module")
def outcomes():
    store = fx.store()
    return loop.explain_denials(fx.matches(), client=scripted.golden_client(store, fx.ref()), store=store,
                                ref=fx.ref(), model="m", proposals=ProposalStore(), run_id="r")


def _swap(outcomes, i, **changes):
    o = outcomes[i]
    e = o.explanation.model_copy(update=changes)
    return [*outcomes[:i], o.model_copy(update={"explanation": e}), *outcomes[i + 1:]]


def test_score_explanations_9_of_9(outcomes):
    score = checks.score_explanations(outcomes, fx.answer_key())
    assert (score.passed, score.total, score.failures) == (9, 9, [])


def test_wrong_fix_action_fails(outcomes):
    key = fx.answer_key()
    bad = _swap(outcomes, 0, fix=models.ProposedFix(action="no_action_confirm_original", detail="d"))
    score = checks.score_explanations(bad, key)
    assert (score.passed, score.total) == (8, 9)
    assert len(score.failures) == 1 and "CLM-0003" in score.failures[0] and "fix" in score.failures[0]


def test_other_failures_counted(outcomes):
    key = fx.answer_key()
    i19 = next(i for i, o in enumerate(outcomes) if o.task.claim_id == "CLM-0019")
    cases = [
        _swap(outcomes, i19, explanation="Denied with CO-97."),              # remark M80 missing
        _swap(outcomes, i19, carc="50"),                                      # carc differs from the key
        _swap(outcomes, i19, idempotency_key="0" * 64),                       # key not derived from the task
        _swap(outcomes, i19, citations=[models.Citation(source="remittance_span", ref="L1.adj1.carc",
                                                         quote="97", span=None)]),  # unresolved span
        [o for o in outcomes if o.task.claim_id != "CLM-0019"],              # missing denial
        [*outcomes[:i19], outcomes[i19].model_copy(update={"status": "model_error", "explanation": None}),
         *outcomes[i19 + 1:]],                                                # not completed
    ]
    for bad in cases:
        score = checks.score_explanations(bad, key)
        assert (score.passed, score.total) == (8, 9) and len(score.failures) == 1, score.failures
    # A proposal for a line the key says is paid also counts against the score.
    extra_task = outcomes[0].task.model_copy(update={"claim_id": "CLM-0001"})
    extra = outcomes[0].model_copy(update={
        "task": extra_task, "explanation": outcomes[0].explanation.model_copy(update={"claim_id": "CLM-0001"})})
    score = checks.score_explanations([*outcomes, extra], key)
    assert score.passed == 8 and any("CLM-0001" in f for f in score.failures)
