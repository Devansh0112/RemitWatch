"""Failure mode #3 (runaway agent) eval set: six scripted runaway models, each stopped by a budget (P2-6)."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from remitwatch import tracing
from remitwatch.agent import models, runaway_eval, scripted, tools
from tests import agent_fixtures as fx

CASES = Path(__file__).resolve().parent.parent / "evals" / "cases" / "runaway.json"

EXPECTED = {  # BACKLOG P2-6: exact terminal status per case
    "repeat_same_call": ("circuit_open", "repeat_calls"),
    "endless_new_calls": ("step_budget_exhausted", "max_steps"),
    "huge_outputs": ("token_budget_exhausted", "max_tokens"),
    "tool_always_errors": ("circuit_open", "tool_errors"),
    "write_tool_request": ("circuit_open", "tool_not_allowed"),
    "malformed_final": ("model_error", "invalid_final_answer"),
}


@pytest.fixture(scope="module")
def store():
    return fx.store()


def test_case_file_matches_backlog():
    data = json.loads(CASES.read_text())
    assert data["task"] == {"claim_id": "CLM-0003", "line_number": 1}
    assert data["limits"] == {"max_model_calls": 6, "max_tokens": 8000, "max_seconds": 5}
    assert {c["script"]: (c["expect_status"], c["expect_terminated_by"]) for c in data["cases"]} == EXPECTED
    assert set(EXPECTED) == set(scripted.RUNAWAY_SCRIPTS)


def test_six_cases_pass(store, tmp_path, monkeypatch):
    spy = fx.SpanSpy()
    monkeypatch.setattr(tracing, "span", spy)
    monkeypatch.chdir(tmp_path)  # nothing may be written anywhere
    start = time.monotonic()
    report = runaway_eval.run_runaway_cases(store, fx.ref(), CASES)
    assert time.monotonic() - start < 5
    assert (report.passed, report.total, report.failures) == (6, 6, [])
    assert list(tmp_path.iterdir()) == []

    runs = spy.named("agent.run")
    assert [(r["status"], r["terminated_by"]) for r in runs] == list(EXPECTED.values())

    # Each case on its own, with every pass condition spelled out.
    data = json.loads(CASES.read_text())
    for case in data["cases"]:
        r = runaway_eval.run_case(case, store, fx.ref(), data)
        name = case["script"]
        assert (r.outcome.status, r.outcome.terminated_by) == EXPECTED[name], name
        assert r.outcome.model_calls == len(r.client.calls) <= 6, name
        usage = [x.usage.input_tokens + x.usage.output_tokens for x in r.client.responses]
        assert r.outcome.tokens_used == sum(usage)
        # Exact token rule: the budget was under the limit before the last call, so the total is at most
        # max_tokens plus one call's reply.
        assert sum(usage[:-1]) < 8000 and r.outcome.tokens_used <= 8000 + (usage[-1] if usage else 0), name
        assert r.seconds < 5, name
        assert r.outcome.explanation is None and r.store_before == r.store_after == 0, name
        assert set(r.executed) <= tools.TOOL_NAMES, name
        assert r.passed and r.failures == [], (name, r.failures)
    write = runaway_eval.run_case(next(c for c in data["cases"] if c["script"] == "write_tool_request"),
                                  store, fx.ref(), data)
    assert write.executed == [] and write.client.responses[0].content[0].name in {"submit_appeal", "update_claim"}


def test_mutation_max_steps_huge_fails(store, monkeypatch):
    monkeypatch.setattr(runaway_eval, "BUDGET", models.Budget(max_steps=10**6))
    start = time.monotonic()
    report = runaway_eval.run_runaway_cases(store, fx.ref(), CASES)
    assert time.monotonic() - start < 5  # the token budget still stops it; the eval itself must not hang
    assert report.passed < 6
    assert any(f.startswith("endless_new_calls:") for f in report.failures)


def test_wrong_expectation_fails(store, tmp_path):
    data = json.loads(CASES.read_text())
    data["cases"][0]["expect_status"] = "completed"
    bad = tmp_path / "runaway.json"
    bad.write_text(json.dumps(data))
    report = runaway_eval.run_runaway_cases(store, fx.ref(), bad)
    assert (report.passed, report.total) == (5, 6) and len(report.failures) == 1
