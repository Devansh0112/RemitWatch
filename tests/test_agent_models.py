"""Explainer data contracts: inert status, idempotency key, tasks only from the matcher (P2-1, P2-3)."""

from __future__ import annotations

import hashlib

import pytest
from pydantic import ValidationError

from remitwatch.agent import models
from tests import agent_fixtures as fx


def _explanation(**over) -> models.DenialExplanation:
    task = models.DenialTask(claim_id="CLM-0003", line_number=1, group_code="CO", carc="197", rarcs=[],
                             category="prior_auth")
    data = dict(claim_id="CLM-0003", line_number=1, group_code="CO", carc="197", rarcs=[], category="prior_auth",
                explanation="CO-197", citations=[models.Citation(source="reference_table", ref="carc:197", quote="q")],
                fix=models.ProposedFix(action="retro_auth_or_appeal", detail="d"),
                idempotency_key=models.idempotency_key(task), agent_run_id="r", steps_used=3, tokens_used=1)
    data.update(over)
    return models.DenialExplanation(**data)


def test_status_literal_only_pending():
    assert _explanation().status == "pending_approval"
    for other in ("approved", "submitted", "done", ""):
        with pytest.raises(ValidationError):
            _explanation(status=other)
    with pytest.raises(ValidationError):
        models.DenialExplanation.model_validate({**_explanation().model_dump(), "status": "approved"})


def test_idempotency_key_derivation():
    task = models.DenialTask(claim_id="CLM-0019", line_number=1, group_code="CO", carc="97", rarcs=["M80"],
                             category="bundling")
    want = hashlib.sha256(b"CLM-0019|1|CO|97|2026-12-15.e1").hexdigest()
    assert models.idempotency_key(task) == want
    # rarcs/category do not change the identity of the denial; group, carc, line and claim do.
    assert models.idempotency_key(task.model_copy(update={"rarcs": [], "category": None})) == want
    for change in ({"claim_id": "CLM-0022"}, {"line_number": 2}, {"group_code": "OA"}, {"carc": "16"}):
        assert models.idempotency_key(task.model_copy(update=change)) != want


def test_denial_tasks_from_match_only():
    tasks = models.denial_tasks(fx.matches())
    assert [(t.claim_id, t.line_number) for t in tasks] == fx.DENIED_LINES
    by = {(t.claim_id, t.line_number): t for t in tasks}
    assert by[("CLM-0019", 1)] == models.DenialTask(claim_id="CLM-0019", line_number=1, group_code="CO",
                                                     carc="97", rarcs=["M80"], category="bundling")
    assert by[("CLM-0008", 2)].carc == "50" and by[("CLM-0008", 2)].category == "medical_necessity"
    key = fx.answer_key()
    for (cid, n), t in by.items():
        (exp,) = [l.denial for l in key.claims[cid].lines if l.line_number == n]
        assert (t.group_code, t.carc, t.rarcs, t.category) == (exp.group_code, exp.carc, exp.rarcs, exp.category)
    # Input order does not matter; output order is fixed.
    shuffled = dict(reversed(list(fx.matches().items())))
    assert models.denial_tasks(shuffled) == tasks
    assert models.denial_tasks({}) == []


def test_budget_defaults():
    """Tech Lead ruling (DECISIONS, I2): thinking on claude-opus-5-5 counts toward max_tokens."""
    b = models.Budget()
    assert (b.max_steps, b.max_tokens, b.max_output_per_call, b.max_tool_errors, b.max_repeat_calls,
            b.run_max_consecutive_failures, b.run_max_tokens) == (6, 20_000, 4096, 2, 2, 3, 180_000)
