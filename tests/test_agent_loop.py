"""The bounded explainer loop (PLAN 3.6 "Loop rules"; P2-1, P2-4)."""

from __future__ import annotations

import pytest

from remitwatch import tracing
from remitwatch.agent import loop, models, scripted, tools
from remitwatch.agent.proposals import ProposalStore
from remitwatch.llm.types import LLMError, LLMResponse, TextBlock, ToolResultBlock, Usage
from remitwatch.extraction import source_hash
from tests import agent_fixtures as fx
from tests.agent_fixtures import final, sequence_client, tool


@pytest.fixture(scope="module")
def store():
    return fx.store()


@pytest.fixture(scope="module")
def tasks():
    return {(t.claim_id, t.line_number): t for t in models.denial_tasks(fx.matches())}


@pytest.fixture
def spy(monkeypatch):
    s = fx.SpanSpy()
    monkeypatch.setattr(tracing, "span", s)
    return s


def _run(task, client, store, budget=models.Budget()):
    registry = tools.build_tools(store, fx.ref(), store.remit_date(task.claim_id))
    return loop.explain_denial(task, client=client, tools=registry, store=store, model="m", budget=budget,
                               run_id="r1")


def _good_final(task, store) -> dict:
    """What golden_client would answer after the two tool calls."""
    ctx = tools.get_claim_context(store, task.claim_id)
    look = tools.lookup_reason_code(fx.ref(), task.carc, store.remit_date(task.claim_id))
    return scripted.golden_final(f"{task.claim_id}#L{task.line_number}#{task.group_code}-{task.carc}", [ctx, look])


def test_happy_path_golden_script(store, tasks, spy):
    task = tasks[("CLM-0003", 1)]
    client = scripted.golden_client(store, fx.ref())
    out = _run(task, client, store)
    assert (out.status, out.terminated_by, out.model_calls, out.tool_calls) == ("completed", "final_answer", 3, 2)
    assert len(client.calls) == 3
    req = client.calls[0]
    assert (req.purpose, req.case_id, req.model, req.max_tokens) == ("explain", "CLM-0003#L1#CO-197", "m", 4096)
    assert {t.name for t in req.tools} == tools.TOOL_NAMES
    assert [r.step for r in client.calls] == [0, 1, 2]
    assert any(isinstance(b, ToolResultBlock) for m in client.calls[1].messages for b in m.content)
    e = out.explanation
    assert e.status == "pending_approval" and e.idempotency_key == models.idempotency_key(task)
    assert (e.group_code, e.carc, e.category, e.rarcs) == ("CO", "197", "prior_auth", [])
    assert e.fix.action == "retro_auth_or_appeal" and "CO-197" in e.explanation
    assert (e.steps_used, e.tokens_used) == (3, out.tokens_used) and out.tokens_used > 0
    page = store.page("CLM-0003")
    spans = [c for c in e.citations if c.source == "remittance_span"]
    assert spans and all(c.span is not None and c.span.text == c.quote and c.span.verify(page) for c in spans)
    (run_span,) = spy.named("agent.run")
    assert run_span == {"claim_id": "CLM-0003", "line_number": 1, "status": "completed",
                        "terminated_by": "final_answer", "model_calls": 3, "tool_calls": 2,
                        "tokens_used": out.tokens_used, "stage": "explain",
                        "instructions_version": "2026-12-15.e1",
                        "source_sha256": source_hash(store.page("CLM-0003"))}
    assert len(spy.named("agent.step")) == 3
    assert len(spy.named("tool.get_claim_context")) == 1 and len(spy.named("tool.lookup_reason_code")) == 1


def test_model_cannot_change_carc(store, tasks):
    task = tasks[("CLM-0003", 1)]
    good = _good_final(task, store)
    # The model claims a different code and category; code ignores them and copies the matcher's values.
    sneaky = {**good, "carc": "50", "group_code": "OA", "category": "medical_necessity",
              "explanation": good["explanation"] + " (The payer may also mean CO-50.)"}
    out = _run(task, sequence_client([tool("get_claim_context", claim_id="CLM-0003")], final(sneaky)), store)
    assert out.status == "completed"
    e = out.explanation
    assert (e.group_code, e.carc, e.category) == ("CO", "197", "prior_auth")
    # An explanation that does not name the matcher's CO-197 is rejected, repaired once, then model_error.
    wrong = {**good, "explanation": "This line was denied with CO-50 for medical necessity."}
    client = sequence_client(final(wrong))
    out = _run(task, client, store)
    assert (out.status, out.terminated_by, out.model_calls, out.explanation) == (
        "model_error", "invalid_final_answer", 2, None)
    repair = client.calls[1].messages[-1].content[0].text
    assert "CO-197" in repair
    # A fix action that does not follow the category map is rejected the same way.
    out = _run(task, sequence_client(final({**good, "fix": {"action": "no_action_confirm_original",
                                                            "detail": "x"}})), store)
    assert (out.status, out.terminated_by) == ("model_error", "invalid_final_answer")


def test_citation_must_resolve(store, tasks):
    task = tasks[("CLM-0019", 1)]
    good = _good_final(task, store)
    assert {"M80"} <= {c["quote"] for c in good["citations"]}
    bad_quote = {**good, "citations": [{"source": "remittance_span", "ref": "L1.adj1.carc", "quote": "50"}]}
    unknown_ref = {**good, "citations": [{"source": "remittance_span", "ref": "L9.cpt", "quote": "99213"}]}
    other_table = {**good, "citations": [{"source": "reference_table", "ref": "carc:50", "quote": "Payer"}]}
    no_remit_span = {**good, "citations": [c for c in good["citations"] if c["source"] == "reference_table"]}
    bad_span = {**good, "citations": [{"source": "remittance_span", "ref": "L1.adj1.carc", "quote": "97",
                                       "span": {"kind": "span", "start": 0, "end": 2, "text": "97"}}]}
    for broken in (bad_quote, unknown_ref, other_table, no_remit_span, bad_span):
        out = _run(task, sequence_client(final(broken)), store)
        assert (out.status, out.terminated_by) == ("model_error", "invalid_final_answer"), broken["citations"]
    # One bad answer, then a good one: repaired and completed, with the span filled in by code.
    client = sequence_client(final(bad_quote), final(good))
    out = _run(task, client, store)
    assert out.status == "completed" and out.model_calls == 2
    page = store.page("CLM-0019")
    cited = {c.ref: c for c in out.explanation.citations}
    assert cited["L1.adj1.carc"].span == store.spans("CLM-0019")["L1.adj1.carc"]
    assert cited["L1.rarc1"].span.verify(page) and cited["L1.rarc1"].quote == "M80"
    assert "CO-97" in out.explanation.explanation and "M80" in out.explanation.explanation


def test_budget_checked_before_call(store, tasks):
    task = tasks[("CLM-0003", 1)]

    def endless(request):
        return scripted.reply(request, [tool("lookup_reason_code", code=str(request.step + 1))], output_tokens=10)

    client = sequence_client(endless)
    out = _run(task, client, store, models.Budget(max_steps=2))
    assert (out.status, out.terminated_by, out.model_calls, len(client.calls)) == (
        "step_budget_exhausted", "max_steps", 2, 2)

    def heavy(request):
        return LLMResponse(content=[tool("lookup_reason_code", code=str(request.step + 1))], stop_reason="tool_use",
                           model="m", usage=Usage(input_tokens=10, output_tokens=50))

    client = sequence_client(heavy)
    out = _run(task, client, store, models.Budget(max_tokens=100))
    # 60 < 100 -> call 2 allowed; 120 >= 100 -> no call 3. Total <= max_tokens + one call.
    assert (out.status, out.terminated_by, len(client.calls), out.tokens_used) == (
        "token_budget_exhausted", "max_tokens", 2, 120)
    out = _run(task, sequence_client(heavy), store, models.Budget(max_tokens=0))
    assert (out.status, out.model_calls) == ("token_budget_exhausted", 0)


def test_never_raises(store, tasks):
    task = tasks[("CLM-0003", 1)]

    def llm_error(request):
        raise LLMError("upstream 500")

    def crash(request):
        raise RuntimeError("bug in client")

    class Hostile:
        def complete(self, request):
            raise KeyboardInterruptLike()

    class KeyboardInterruptLike(Exception):
        pass

    def refusal(request):
        return LLMResponse(content=[TextBlock(text="no")], stop_reason="refusal", model="m", usage=Usage())

    def truncated(request):
        return LLMResponse(content=[TextBlock(text="{")], stop_reason="max_tokens", model="m", usage=Usage())

    for respond, why in ((llm_error, "llm_error"), (crash, "llm_error"), (refusal, "refusal"),
                         (truncated, "max_tokens")):
        out = _run(task, sequence_client(respond), store)
        assert (out.status, out.terminated_by, out.explanation) == ("model_error", why, None)
    out = _run(task, Hostile(), store)
    assert (out.status, out.terminated_by) == ("model_error", "client_exception")

    # A tool that raises is a tool error, not a crash; two in a row open the breaker.
    def boom(args):
        raise ValueError("db down")

    registry = tools.build_tools(store, fx.ref(), store.remit_date("CLM-0003"))
    registry = {**registry, "get_claim_context": tools.Tool(
        name="get_claim_context", read_only=True, spec=registry["get_claim_context"].spec, run=boom)}
    client = sequence_client(lambda r: scripted.reply(r, [tool("get_claim_context", claim_id=f"CLM-{r.step}")]))
    out = loop.explain_denial(task, client=client, tools=registry, store=store, model="m", run_id="r")
    assert (out.status, out.terminated_by, out.tool_calls) == ("circuit_open", "tool_errors", 2)
    # A broken store (no page) fails validation, it does not raise.
    empty = tools.ContextStore({}, {}, {}, {})
    out = loop.explain_denial(task, client=sequence_client(final(_good_final(task, store))),
                              tools=tools.build_tools(empty, fx.ref(), store.remit_date("CLM-0003")), store=empty,
                              model="m", run_id="r")
    assert out.status == "model_error"


def test_run_level_breaker(store):
    matches = fx.matches()

    def always_fails(request):
        raise LLMError("overloaded")

    client = sequence_client(always_fails)
    proposals = ProposalStore()
    outs = loop.explain_denials(matches, client=client, store=store, ref=fx.ref(), model="m",
                                proposals=proposals, run_id="r")
    assert [(o.task.claim_id, o.task.line_number) for o in outs] == fx.DENIED_LINES
    assert [o.status for o in outs[:3]] == ["model_error"] * 3
    assert all((o.status, o.terminated_by, o.model_calls, o.tool_calls, o.tokens_used) ==
               ("circuit_open", "run_circuit_open", 0, 0, 0) for o in outs[3:])
    assert len(client.calls) == 3 and len(proposals) == 0

    # Run-level token cap: the first denial spends past it, every later one is skipped.
    client = scripted.golden_client(store, fx.ref())
    outs = loop.explain_denials(matches, client=client, store=store, ref=fx.ref(), model="m",
                                proposals=(p := ProposalStore()), budget=models.Budget(run_max_tokens=1),
                                run_id="r")
    assert outs[0].status == "completed" and len(p) == 1
    assert {o.terminated_by for o in outs[1:]} == {"run_circuit_open"} and len(client.calls) == 3

    # A completed denial resets the consecutive-failure count.
    good = scripted.golden_client(store, fx.ref())
    flaky = iter([True, True, False] * 10)

    class Mixed:
        def __init__(self):
            self.calls = []

        def complete(self, request):
            self.calls.append(request)
            if request.step == 0 and next(flaky):
                raise LLMError("flaky")
            return good.complete(request)

    outs = loop.explain_denials(matches, client=Mixed(), store=store, ref=fx.ref(), model="m",
                                proposals=ProposalStore(), run_id="r")
    assert "run_circuit_open" not in {o.terminated_by for o in outs}


def test_agent_span_attribute_contract(store, spy):
    """P1-2 AC2 (Felix's FAIL, Elena's table): every agent span carries stage, claim_id, source_sha256 and
    instructions_version; existing attributes stay; runaway spans also keep eval_set."""
    from pathlib import Path

    from remitwatch.agent import runaway_eval
    from remitwatch.extraction import source_hash

    sha3 = source_hash(store.page("CLM-0003"))
    sha6 = source_hash(store.page("CLM-0006"))
    want = {"stage": "explain", "instructions_version": "2026-12-15.e1"}
    m = fx.matches()
    # CLM-0003 completes; run_max_tokens=1 then skips CLM-0006 through _skipped (run_circuit_open).
    outs = loop.explain_denials({"CLM-0003": m["CLM-0003"], "CLM-0006": m["CLM-0006"]},
                                client=scripted.golden_client(store, fx.ref()), store=store, ref=fx.ref(), model="m",
                                proposals=ProposalStore(), budget=models.Budget(run_max_tokens=1), run_id="r")
    assert [o.terminated_by for o in outs] == ["final_answer", "run_circuit_open"]
    names = [n for n, _ in spy.spans]
    assert names.count("agent.run") == 2 and names.count("agent.step") == 3 and "proposal.create" in names
    assert {"tool.get_claim_context", "tool.lookup_reason_code"} <= set(names)
    for name, attrs in spy.spans:
        cid, sha = ("CLM-0006", sha6) if attrs.get("claim_id") == "CLM-0006" else ("CLM-0003", sha3)
        assert {k: attrs.get(k) for k in ("stage", "claim_id", "source_sha256", "instructions_version")} == {
            **want, "claim_id": cid, "source_sha256": sha}, name
        assert "eval_set" not in attrs, name
    run3 = next(a for n, a in spy.spans if n == "agent.run" and a["claim_id"] == "CLM-0003")
    assert (run3["line_number"], run3["status"], run3["terminated_by"], run3["model_calls"]) == (
        1, "completed", "final_answer", 3)
    assert re_hex(sha3)

    spy.spans.clear()
    cases = Path(__file__).resolve().parent.parent / "evals" / "cases" / "runaway.json"
    assert runaway_eval.run_runaway_cases(store, fx.ref(), cases).passed == 6
    assert spy.spans
    for name, attrs in spy.spans:
        assert {k: attrs.get(k) for k in ("stage", "claim_id", "source_sha256", "instructions_version",
                                          "eval_set")} == {**want, "claim_id": "CLM-0003", "source_sha256": sha3,
                                                           "eval_set": "runaway"}, name


def re_hex(s: str) -> bool:
    import re

    return re.fullmatch(r"[0-9a-f]{64}", s) is not None
