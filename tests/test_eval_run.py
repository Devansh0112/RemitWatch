import sys
from pathlib import Path

import pytest

from remitwatch import redact
from remitwatch.evalrun import clients as clients_mod
from remitwatch.evalrun import pipeline
from remitwatch.evalrun.clients import Clients, build_clients
from remitwatch.evalrun.pipeline import run_pipeline
from remitwatch.llm import guard, live
from remitwatch.llm.guard import PromptLog, RedactingClient
from remitwatch.llm.live import LiveNotApproved
from remitwatch.llm.usage import MeteredClient, UsageLedger
from remitwatch.reference import load_reference_data
from tests.eval_fixtures import FakeClient, fake_outcomes, install_not_built, install_stage_fakes

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "data" / "eobs" / "runs" / "claude-opus-5-5"


def test_fixture_cost_is_zero_even_with_scripted_tokens(tmp_path, monkeypatch):
    from remitwatch.llm.types import Usage

    seen = install_stage_fakes(monkeypatch)

    def explainer(matches, *, client, **kw):
        client._ledger.record("explain", "claude-opus-5-5", Usage(input_tokens=10_000, output_tokens=10_000))
        return seen["explainer"](matches, client=client, **kw)

    r = run_pipeline("fixture", out_dir=tmp_path, explainer=explainer)
    assert r.cost_usd == 0 and r.usage["explain"].input_tokens == 10_000


def test_runaway_cases_path_is_repo_absolute(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    from remitwatch.agent import runaway_eval

    got = []
    monkeypatch.setattr(runaway_eval, "run_runaway_cases",
                        lambda store, ref, cases_path: got.append(cases_path)
                        or runaway_eval.RunawayReport(passed=6, total=6, failures=[]))
    monkeypatch.chdir(tmp_path)
    run_pipeline("fixture", out_dir=tmp_path / "o", explainer=seen["explainer"])
    assert got == [ROOT / "evals" / "cases" / "runaway.json"]


def test_fixture_run_50(tmp_path):
    r = run_pipeline("fixture", out_dir=tmp_path)
    s = r.scores
    assert r.cases == 50 and r.mode == "fixture" and r.model == "claude-opus-5-5"
    assert (s.field_total, s.field_right, s.field_accuracy) == (584, 584, 1.0)
    assert s.match_accuracy_claims == 1.0 and s.claims_matching == 50
    assert s.extraction_wrong_passed == 0 and s.extraction_wrong_blank == 0
    assert (s.lines_matching, s.lines_total) == (64, 64)
    assert r.cost_usd == 0 and "replayed" in r.notes
    assert r.usage["extract"].input_tokens == 0


def test_stage_not_built_is_blank(tmp_path, monkeypatch):
    # A/C entry points that are not built (stubs) leave their stage blank, never a pass.
    install_not_built(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path)
    s = r.scores
    assert s.explain_pass_rate is None and s.explain_passed is None and s.explain_total is None
    assert s.phi_leaks is None and s.runaway_pass is None
    assert r.gate.passed is False
    assert r.gate.reasons == ["explain not run", "runaway not run", "phi scan not run"]


def test_explainer_raising_not_implemented_is_blank(tmp_path, monkeypatch):
    install_stage_fakes(monkeypatch)

    def explainer(*a, **k):
        raise NotImplementedError("WP-C")

    r = run_pipeline("fixture", out_dir=tmp_path, explainer=explainer)
    assert r.scores.explain_pass_rate is None and r.gate.reasons == ["explain not run"]


def test_unexpected_stage_error_is_blank_and_reported(tmp_path, monkeypatch):
    install_stage_fakes(monkeypatch)

    def explainer(*a, **k):
        raise ValueError("bug")

    r = run_pipeline("fixture", out_dir=tmp_path, explainer=explainer)
    assert r.scores.explain_pass_rate is None and r.gate.passed is False
    assert any("explain failed: ValueError: bug" in d for d in r.differences)


def test_explainer_injected_fake(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    call = seen["explain"]
    assert isinstance(call["client"], MeteredClient)
    assert call["proposals"].path == tmp_path / r.run_id / "proposals.jsonl"
    assert set(call["store"].pages) == set(call["matches"]) == {f"CLM-{i:04d}" for i in range(1, 51)}
    assert len(call["store"].claims) == 50
    assert r.agent_outcomes == fake_outcomes()
    assert (r.scores.explain_pass_rate, r.scores.explain_passed, r.scores.explain_total) == (1.0, 9, 9)


def test_all_stages_faked_can_pass(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert r.gate.passed is True and r.gate.reasons == []
    assert r.scores.phi_leaks == 0 and r.scores.runaway_pass == 1.0
    paths, texts = seen["scan"]
    assert tmp_path / r.run_id / "findings.md" in paths
    assert len(texts) == 50  # every outbound prompt is scanned


def test_phi_hits_and_case_leaks_add_up_and_fail(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch, phi_hits=2, case_leaks=1)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert r.scores.phi_leaks == 3 and r.gate.reasons == ["phi leaks 3 != 0"]


def test_no_answer_key_read_before_scoring(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    events: list[str] = []
    real_read = Path.read_text

    def spy(self, *a, **k):
        events.append(f"read:{self.name}")
        return real_read(self, *a, **k)

    real_score = pipeline.score_run

    def score_spy(*a, **k):
        events.append("score_run")
        return real_score(*a, **k)

    monkeypatch.setattr(Path, "read_text", spy)
    monkeypatch.setattr(pipeline, "score_run", score_spy)
    run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    first = events.index("score_run")
    before = events[:first]
    assert not any(e in ("read:expected.json", "read:oracle.json") for e in before)
    assert "read:expected.json" in events[first:] and "read:oracle.json" in events[first:]


def test_every_client_is_redacted_and_metered(tmp_path, monkeypatch):
    ref = load_reference_data()
    log, ledger = PromptLog(), UsageLedger()
    c = build_clients("fixture", run_dir=RUN, model="claude-opus-5-5", ledger=ledger, prompt_log=log,
                      store=None, ref=ref)
    assert isinstance(c, Clients)
    for client in (c.extract, c.explain):
        assert isinstance(client, MeteredClient) and isinstance(client._inner, RedactingClient)
        assert client._inner._log is log and client._ledger is ledger

    # live: both clients wrapped too (fake SDK client class, never the real one)
    monkeypatch.setattr(clients_mod.live, "AnthropicClient", lambda: FakeClient())
    c = build_clients("live", run_dir=RUN, model="m", ledger=ledger, prompt_log=log, store=None, ref=ref)
    for client in (c.extract, c.explain):
        assert isinstance(client, MeteredClient) and isinstance(client._inner, RedactingClient)


def test_live_clients_refuse_without_approval():
    with pytest.raises(LiveNotApproved):
        build_clients("live", run_dir=RUN, model="m", ledger=UsageLedger(), prompt_log=PromptLog(), store=None,
                      ref=load_reference_data())


def test_pipeline_prompts_pass_the_guard_and_replay_survives_redaction(tmp_path, monkeypatch):
    # D3: change every outbound prompt; replay is keyed by claim id, so extraction is unchanged.
    def mark(req):
        if req.purpose != "extract":
            return req
        msgs = [m.model_copy(update={"content": [b.model_copy(update={"text": "[REDACTED PAGE]"})
                                                 for b in m.content]}) for m in req.messages]
        return req.model_copy(update={"messages": msgs})

    monkeypatch.setattr(redact, "redact_request", mark)
    sent = []
    real = guard.RedactingClient.complete

    def counting(self, request):
        if request.purpose == "extract":
            sent.append(request.case_id)
        return real(self, request)

    monkeypatch.setattr(guard.RedactingClient, "complete", counting)
    seen = install_stage_fakes(monkeypatch)  # isolate extraction: A/C stages send their own requests
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert sorted(sent) == [f"CLM-{i:04d}" for i in range(1, 51)] and r.scores.field_right == 584


def test_case_subset(tmp_path):
    r = run_pipeline("fixture", out_dir=tmp_path, case_ids=["CLM-0001", "CLM-0003"])
    assert r.cases == 2 and r.scores.claims_matching == 2
    assert "partial run (2/50 cases)" in r.gate.reasons
