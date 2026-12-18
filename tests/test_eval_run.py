import sys
from pathlib import Path

import pytest

from remitwatch import redact
from remitwatch.evalrun import clients as clients_mod
from remitwatch.evalrun import history, pipeline
from remitwatch.evalrun.clients import Clients, build_clients
from remitwatch.evalrun.pipeline import run_pipeline
from remitwatch.llm import guard, live
from remitwatch.llm.guard import PromptLog, RedactingClient
from remitwatch.llm.live import LiveNotApproved
from remitwatch.llm.usage import MeteredClient, UsageLedger
from remitwatch.reference import load_reference_data
from tests.eval_fixtures import (
    FakeClient,
    completed_outcomes,
    denied_lines,
    fake_outcomes,
    install_not_built,
    install_stage_fakes,
    install_verifier_fakes,
)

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
    assert r.agent_outcomes == completed_outcomes()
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


def test_failed_phi_case_without_leak_fails_gate(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch, cases_passed=12, cases_total=13, case_leaks=0,
                               case_failures=["canary_page_extracts: functional check failed"])
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert r.scores.phi_leaks == 0 and r.scores.phi_cases_failed == 1
    assert r.gate.passed is False and "phi cases failed 1" in r.gate.reasons
    assert "phi case: canary_page_extracts: functional check failed" in r.differences


def test_explain_completed_counts_denied_lines(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert r.scores.explain_completed == 9 == len(denied_lines())
    seen = install_stage_fakes(monkeypatch, outcomes=fake_outcomes())  # completed but no proposal
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert r.scores.explain_completed == 0 and "explain completed 0/9" in r.gate.reasons


def test_scan_sees_final_findings_after_runaway(tmp_path, monkeypatch):
    from remitwatch.evalrun import report

    seen = install_stage_fakes(monkeypatch, runaway_passed=5, runaway_failures=["endless_new_calls: too many"])
    from remitwatch import phi_scan

    real_scan = phi_scan.scan_run

    def scan(paths, texts):
        seen.setdefault("order", []).append("scan")
        seen["findings_at_scan"] = (tmp_path / seen["run_id"] / "findings.md").read_text()
        return real_scan(paths, texts)

    monkeypatch.setattr(phi_scan, "scan_run", scan)
    real_run = pipeline.run_pipeline

    def run(*a, **k):
        seen["run_id"] = k["run_id"]
        return real_run(*a, **k)

    r = run(mode="fixture", out_dir=tmp_path, explainer=seen["explainer"], run_id="RID")
    assert seen["order"].index("runaway") < seen["order"].index("scan")
    assert "runaway: endless_new_calls: too many" in r.differences
    assert seen["findings_at_scan"] == report.render_findings(r.differences, r.wrong_values)
    assert (tmp_path / "RID" / "findings.md").read_text() == seen["findings_at_scan"]


def test_finalize_writes_exactly_what_it_scanned(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    trace = tmp_path / "t.jsonl"
    trace.write_text('{"name": "eval.run"}\n')
    r = run_pipeline("fixture", out_dir=tmp_path / "o", explainer=seen["explainer"], trace_file=trace)
    hist = tmp_path / "h.csv"
    hist.write_text(history.HISTORY_HEADER + "\nold,row\n")
    latest = tmp_path / "evals" / "latest.md"
    final = pipeline.finalize_run(r, latest_path=latest, history_path=hist)
    paths, texts = seen["scans"][-1]
    assert trace in paths
    assert texts == [latest.read_text(), hist.read_text()]
    assert hist.read_text().startswith(history.HISTORY_HEADER + "\nold,row\n")
    assert final.gate.passed is True and "GATE 1: PASS" in latest.read_text()
    # latest.md's findings section is byte-equal to the scanned findings.md
    assert latest.read_text().endswith((tmp_path / "o" / r.run_id / "findings.md").read_text())


def test_finalize_hit_fails_gate_and_files_say_so(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path / "o", explainer=seen["explainer"])
    from remitwatch import phi_scan

    def scan(paths, texts):
        seen.setdefault("final", []).append(list(texts))
        return ["hit"] if any("Gate 1 eval" in t for t in texts) else []

    monkeypatch.setattr(phi_scan, "scan_run", scan)
    latest, hist = tmp_path / "latest.md", tmp_path / "h.csv"
    final = pipeline.finalize_run(r, latest_path=latest, history_path=hist)
    assert final.scores.phi_leaks == 1 and final.gate.passed is False
    assert "GATE 1: FAIL (phi leaks 1 != 0)" in latest.read_text()
    assert seen["final"][-1] == [latest.read_text(), hist.read_text()]
    assert hist.read_text().splitlines()[1].split(",")[14] == "1"  # phi_leaks column


def test_finalize_without_scanner_keeps_not_run(tmp_path, monkeypatch):
    install_not_built(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path / "o")
    final = pipeline.finalize_run(r, latest_path=tmp_path / "l.md", history_path=tmp_path / "h.csv")
    assert final.scores.phi_leaks is None and "phi scan not run" in final.gate.reasons
    assert (tmp_path / "l.md").exists() and (tmp_path / "h.csv").exists()


def test_injected_clients_are_wrapped(tmp_path, monkeypatch):
    from remitwatch.llm.replay import ReplayClient, load_extraction_replays

    install_not_built(monkeypatch)
    calls = []
    real = guard.RedactingClient.complete
    monkeypatch.setattr(guard.RedactingClient, "complete", lambda self, req: calls.append(1) or real(self, req))
    replies, model = load_extraction_replays(RUN)
    r = run_pipeline("fixture", out_dir=tmp_path,
                     clients=Clients(extract=ReplayClient(replies, model), explain=FakeClient()))
    assert len(calls) == 50 and r.scores.field_right == 584


def test_finalize_scan_error_fails_closed(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path / "o", explainer=seen["explainer"])
    assert r.gate.passed is True
    from remitwatch import phi_scan

    def broken(paths, texts):
        raise RuntimeError("scanner blind")

    monkeypatch.setattr(phi_scan, "scan_run", broken)
    latest, hist = tmp_path / "latest.md", tmp_path / "h.csv"
    final = pipeline.finalize_run(r, latest_path=latest, history_path=hist)
    assert final.gate.passed is False and "phi scan error" in final.gate.reasons
    text = latest.read_text()
    assert "GATE 1: FAIL (phi scan error)" in text and "GATE 1: PASS" not in text
    assert "final phi scan failed: RuntimeError" in text
    assert "Report withheld" in text and "## Biller review" not in text  # unchecked body never written


def test_pipeline_span_attribute_contract(tmp_path, monkeypatch):
    # P1-2 AC2 (TRIAL_INTEGRATION.md "Eval round 1 fixes"): B-opened spans carry stage, claim_id,
    # source_sha256 (hash of the ORIGINAL page) and instructions_version, byte-exact.
    from remitwatch import tracing
    from remitwatch.agent.models import EXPLAINER_INSTRUCTIONS_VERSION as EXP
    from remitwatch.extraction import source_hash
    from remitwatch.extractor.readers import INSTRUCTIONS_VERSION as EXT
    from tests.eval_fixtures import SpanSpy

    seen = install_stage_fakes(monkeypatch)
    spy = SpanSpy()
    monkeypatch.setattr(tracing, "span", spy)
    cids = ["CLM-0001", "CLM-0003"]
    run_pipeline("fixture", out_dir=tmp_path, case_ids=cids, explainer=seen["explainer"],
                 trace_file=tmp_path / "t.jsonl")
    (root,) = spy.named("eval.run")
    assert (root["stage"], root["claim_id"], root["instructions_version"],
            root["explainer_instructions_version"]) == ("eval", "*", EXT, EXP)
    assert "source_sha256" not in root
    (ex,) = spy.named("explain")
    assert (ex["stage"], ex["claim_id"], ex["instructions_version"]) == ("explain", "*", EXP)
    assert "source_sha256" not in ex
    for stage, name in (("pipeline", "pipeline.case"), ("ingest", "ingest"), ("extract", "extract"),
                        ("match", "match")):
        spans = spy.named(name)
        assert [s["claim_id"] for s in spans] == cids, name
        for s in spans:
            page = (ROOT / "data" / "eobs" / f"{s['claim_id']}.txt").read_text(encoding="utf-8")
            assert s["stage"] == stage and s["instructions_version"] == EXT, name
            assert s["source_sha256"] == source_hash(page), name


def _verifier_built() -> bool:
    try:
        from remitwatch.verifier.context import load_claim_contexts
        load_claim_contexts(ROOT / "data" / "golden")
    except NotImplementedError:
        return False
    return True


integration = pytest.mark.skipif(not _verifier_built(), reason="needs the real verifier (verifier-integration)")


def test_review_claim_skips_match_and_explainer(tmp_path, monkeypatch):
    # V6-AC6 / PLAN routing point: a review claim never reaches match_remittance or the explainer
    seen = install_stage_fakes(monkeypatch)
    v = install_verifier_fakes(monkeypatch, golden_review={"CLM-0003": ["R-ORDER"]})
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert len(v["route"]) == 50 and v["route"][0][1] == "ctx-CLM-0001"
    queue = v["route"][0][2]
    assert queue.path == tmp_path / r.run_id / "review_queue.jsonl"
    assert "CLM-0003" not in v["match"] and len(v["match"]) == 49 and len(set(v["match"])) == 49
    assert "CLM-0003" not in seen["explain"]["matches"] and v["queued"] == ["CLM-0003"]
    s = r.scores
    assert (s.verifier_golden_pass, s.verifier_golden_total, s.verifier_new_false_holds) == (49, 50, 1)
    assert s.extraction_held_share > 0  # OD2: the review counts as held
    assert "CLM-0003 held for biller review: R-ORDER" in r.differences
    assert r.reviews == ["CLM-0003: R-ORDER (lines.1.paid_amount)"]
    assert r.verifier_gate.passed is False and "verifier golden pass 49/50" in r.verifier_gate.reasons


def test_all_pass_fills_verifier_scores_and_gate(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    v = install_verifier_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert len(v["match"]) == 50 and r.reviews == []
    assert (r.scores.verifier_golden_pass, r.scores.verifier_new_false_holds) == (50, 0)
    assert r.gate.passed and r.verifier_gate.passed, r.verifier_gate.reasons
    hist = tmp_path / "h.csv"
    final = pipeline.finalize_run(r, latest_path=tmp_path / "latest.md", history_path=hist)
    row = hist.read_text().splitlines()[1].split(",")
    assert row[-4:] == ["50", "1.0000", "1.0000", "0"]
    latest = (tmp_path / "latest.md").read_text()
    assert "VERIFIER GATE: PASS" in latest and "## Biller review\n\n- none" in latest
    assert final.verifier_gate.passed


def test_verifier_eval_failures_fail_the_verifier_gate_only(tmp_path, monkeypatch):
    from remitwatch.evalrun.verifier_eval import VerifierEvalScores

    seen = install_stage_fakes(monkeypatch)
    install_verifier_fakes(monkeypatch, eval_scores=VerifierEvalScores(
        mode1_caught=12, mode1_total=13, mode2_caught=14, mode2_total=14, traps_passed=11, traps_total=11,
        failures=["H4: missing ['CODE-CARC'] (got [])"]))
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert r.gate.passed and not r.verifier_gate.passed
    assert r.verifier_gate.reasons == ["verifier #1 caught 12/13"]
    assert "verifier case H4: missing ['CODE-CARC'] (got [])" in r.differences


def test_verifier_crash_on_one_claim_fails_closed(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    v = install_verifier_fakes(monkeypatch)
    fake = pipeline.routing.route_case

    def route(cid, *a):
        if cid == "CLM-0005":
            raise ValueError("boom")
        return fake(cid, *a)
    monkeypatch.setattr(pipeline.routing, "route_case", route)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert "CLM-0005" not in v["match"] and "verify failed for CLM-0005: ValueError" in r.differences
    assert "CLM-0005 held: verify failed" in r.differences  # A->B NIT 10: not "held by extraction"
    assert r.scores.verifier_golden_pass == 49 and not r.verifier_gate.passed


def test_held_claim_is_labelled_held_for_biller_review(tmp_path, monkeypatch):
    # The Gate 1 RCA labels, now from the verifier: "<cid> held for biller review: <sorted rule ids>", and its
    # denied line is "not explained: held for biller review" (labels only; grading still counts the miss).
    from remitwatch.agent import checks

    seen = install_stage_fakes(monkeypatch)
    install_verifier_fakes(monkeypatch, golden_review={"CLM-0027": ["R-TOTALS", "R-COVERAGE"]})
    monkeypatch.setattr(checks, "score_explanations", lambda outcomes, key: checks.ExplainScore(
        passed=8, total=9, failures=["CLM-0027 line 1: no outcome"]))
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert "CLM-0027 held for biller review: R-COVERAGE, R-TOTALS" in r.differences
    assert not any(d == "CLM-0027 missing from results" for d in r.differences)
    assert "explain: CLM-0027 line 1: not explained: held for biller review" in r.differences
    assert r.scores.claims_matching == 49  # no gate effect: still a miss


@pytest.mark.skipif(_verifier_built(), reason="stub-branch behaviour only")
def test_stub_verifier_keeps_gate1_and_fails_the_verifier_gate(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    assert r.gate.passed is True and r.scores.verifier_golden_pass is None and r.scores.verifier_eval is None
    assert r.verifier_gate.reasons == ["verifier not run", "verifier eval not run"]


@integration
def test_verify_checks_span_under_every_case(tmp_path, monkeypatch):
    # OBS-AC1/AC2: one verify_checks per pipeline.case, after extract and before match; keys == SPAN_ATTRS
    from remitwatch import tracing
    from remitwatch.verifier.trace import SPAN_ATTRS
    from tests.eval_fixtures import SpanSpy

    seen = install_stage_fakes(monkeypatch)
    spy = SpanSpy()
    monkeypatch.setattr(tracing, "span", spy)
    run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    names = [n for n, _ in spy.spans if n in ("pipeline.case", "ingest", "extract", "verify_checks", "match")]
    per_case = " ".join(names).split("pipeline.case")[1:]
    assert len(per_case) == 50
    assert all(c.split() == ["ingest", "extract", "verify_checks", "match"] for c in per_case)
    for name, attrs in spy.spans:
        if name == "verify_checks":
            assert set(attrs) == SPAN_ATTRS and attrs["status"] == "pass"


@integration
def test_real_verifier_fixture_run(tmp_path, monkeypatch):
    seen = install_stage_fakes(monkeypatch)
    r = run_pipeline("fixture", out_dir=tmp_path, explainer=seen["explainer"])
    s = r.scores
    assert (s.verifier_golden_pass, s.verifier_golden_total, s.verifier_new_false_holds) == (50, 50, 0)
    assert s.verifier_eval.failures == [] and r.verifier_gate.passed, r.verifier_gate.reasons
    assert not (tmp_path / r.run_id / "review_queue.jsonl").exists() or \
        (tmp_path / r.run_id / "review_queue.jsonl").read_text() == ""


# ---------- V6-AC8: latest.md PHI canary (A->B #2) ----------

def _canary_findings():
    from remitwatch.extraction import Span
    from remitwatch.phi_scan import CANARY
    from remitwatch.verifier.models import Finding

    surname = CANARY["name"].split(" ")[-1]
    span_text = f"{CANARY['name']} {CANARY['dob']}"
    from remitwatch.verifier.models import finding_key

    return sorted([
        Finding(field=f"lines.1.{surname}", rule_id="SPAN-MISMATCH", expected=CANARY["member_id"],
                found=CANARY["name"], source_span=Span(start=0, end=len(span_text), text=span_text)),
        Finding(field=f"lines.1.{surname.lower()}", rule_id="SCHEMA", expected=None, found=surname, source_span=None),
        Finding(field=CANARY["name"], rule_id="R-TOTALS", expected=None, found=None, source_span=None),
    ], key=finding_key)


def _canary_pieces() -> list[str]:
    from remitwatch.phi_scan import CANARY

    surname = CANARY["name"].split(" ")[-1]
    return [CANARY["name"], surname, surname.lower(), CANARY["member_id"], CANARY["dob"]]


def test_review_field_paths_are_allowlisted():
    from remitwatch.evalrun import report

    for ok in ("*", "remit_date", "claim.total_paid", "lines.2.paid_amount", "lines.2.adjustments.0.carc",
               "lines.1.rarcs.0", "payer_claim_control_number", "payer_id", "lines.1", "lines.1.adjustments",
               "lines.1.adjustments.1", "claim.total_billed"):
        assert report.safe_field(ok) == ok
    for bad in ("lines.1.Testpatient", "lines.1.testpatient", "SYN-Canary Testpatient", "lines.1.paid amount",
                "1.lines", "", "lines..1"):
        assert report.safe_field(bad) == "[field]", bad


def test_latest_md_canary_never_written(tmp_path, monkeypatch):
    # V6-AC8: the D9 canary in a finding's field, found, expected and span text, run through the REAL scanner
    from remitwatch import phi_scan

    real_scan = phi_scan.scan_run
    seen = install_stage_fakes(monkeypatch)
    monkeypatch.setattr(phi_scan, "scan_run", real_scan)
    install_verifier_fakes(monkeypatch, review_findings={"CLM-0003": _canary_findings()})
    r = run_pipeline("fixture", out_dir=tmp_path / "o", explainer=seen["explainer"])
    latest, hist = tmp_path / "latest.md", tmp_path / "h.csv"
    final = pipeline.finalize_run(r, latest_path=latest, history_path=hist)
    text = latest.read_text()
    assert "CLM-0003: R-TOTALS, SCHEMA, SPAN-MISMATCH ([field])" in text
    for piece in _canary_pieces():
        assert piece.lower() not in text.lower()
        for p in (tmp_path / "o" / r.run_id).iterdir():
            assert piece.lower() not in p.read_text().lower(), p.name
    assert final.scores.phi_leaks == 0


def test_latest_md_with_phi_is_withheld_before_write(tmp_path, monkeypatch):
    # fail closed BEFORE the write: whatever reaches latest.md, a scan hit in it means the body is never written
    from remitwatch import phi_scan
    from remitwatch.phi_scan import CANARY

    real_scan = phi_scan.scan_run
    seen = install_stage_fakes(monkeypatch)
    monkeypatch.setattr(phi_scan, "scan_run", real_scan)
    r = run_pipeline("fixture", out_dir=tmp_path / "o", explainer=seen["explainer"])
    surname = CANARY["name"].split(" ")[-1]  # a bare surname: redact_text alone does not catch it
    leaky = r.model_copy(update={"reviews": [f"CLM-0003: R-TOTALS (lines.1.{surname})"],
                                 "differences": [*r.differences, f"note {surname.lower()}"]})
    latest = tmp_path / "latest.md"
    final = pipeline.finalize_run(leaky, latest_path=latest, history_path=tmp_path / "h.csv")
    text = latest.read_text()
    for piece in _canary_pieces():
        assert piece.lower() not in text.lower()
    assert "withheld" in text and final.scores.phi_leaks > 0
    assert not final.gate.passed and not final.verifier_gate.passed
    assert "VERIFIER GATE: FAIL" in text and real_scan([latest], []) == []


def test_held_labels_one_per_cause():
    # A->B NIT 10: each label keeps its own test (biller review, verify crash, extraction)
    from types import SimpleNamespace

    from remitwatch.extraction import source_hash
    from remitwatch.verifier.models import VERIFIER_VERSION, Finding, VerifierResult

    review = VerifierResult(claim_id="CLM-0001", source_sha256=source_hash("p"), verifier_version=VERIFIER_VERSION,
                            status="review", findings=[Finding(field="*", rule_id="R-TOTALS", expected=None,
                                                               found=None, source_span=None)])
    run = SimpleNamespace(verifications={"CLM-0001": review}, verify_failed={"CLM-0002"}, extractions={})
    assert pipeline._held_label(run, "CLM-0001") == "held for biller review: R-TOTALS"
    assert pipeline._held_label(run, "CLM-0002") == "held: verify failed"
    assert pipeline._held_label(run, "CLM-0003") == "held by extraction: not extracted"
    held = {c: pipeline._held_label(run, c) for c in ("CLM-0001", "CLM-0002", "CLM-0003")}
    assert pipeline._explain_label("CLM-0002 line 1: no outcome", held) == "CLM-0002 line 1: not explained: verify failed"
    assert pipeline._explain_label("CLM-0003 line 1: no outcome", held) == \
        "CLM-0003 line 1: not explained: claim held by extraction"
