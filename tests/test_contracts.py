"""WP-0 contract test: every shared module imports and exposes the PLAN section 3 signatures.

Checks names, parameter lists, defaults and the fixed contract types/constants. It does not pin stub
bodies of A- or C-owned entry points (those change when WP-A/WP-C land); each owner tests their logic.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import socket
import typing
from pathlib import Path

import pytest
from pydantic import ValidationError

from remitwatch import phi_scan, redact, tracing
from remitwatch.agent import checks, loop, models, runaway_eval, scripted, tools
from remitwatch.evalrun import history
from remitwatch.llm import guard, types


def _params(fn) -> list[tuple[str, str, object]]:
    return [
        (p.name, p.kind.name, p.default)
        for p in inspect.signature(fn).parameters.values()
    ]


E = inspect.Parameter.empty
POS = "POSITIONAL_OR_KEYWORD"
KW = "KEYWORD_ONLY"


# ---------- 3.1 llm/types.py ----------

def test_llm_types_shapes():
    assert typing.get_args(types.Purpose) == ("extract", "explain")
    assert types.Usage().input_tokens == 0 and types.Usage().output_tokens == 0
    with pytest.raises(ValidationError):
        types.Usage(input_tokens=1, extra=2)
    msg = types.Message(
        role="assistant",
        content=[
            {"type": "text", "text": "hi"},
            {"type": "tool_use", "id": "t1", "name": "lookup_reason_code", "input": {"code": "197"}},
            {"type": "tool_result", "tool_use_id": "t1", "content": "{}"},
        ],
    )
    assert [type(b) for b in msg.content] == [types.TextBlock, types.ToolUseBlock, types.ToolResultBlock]
    assert msg.content[2].is_error is False
    req = types.LLMRequest(
        purpose="extract", case_id="CLM-0001", model="m", system="s",
        messages=[types.Message(role="user", content=[types.TextBlock(text="x")])], max_tokens=10,
    )
    assert req.tools == [] and req.output_schema is None and req.effort == "low" and req.step == 0
    with pytest.raises(ValidationError):
        types.LLMRequest(purpose="other", case_id="c", model="m", system="s", messages=[], max_tokens=1)
    resp = types.LLMResponse(content=[types.TextBlock(text="{}")], stop_reason="end_turn", model="m",
                             usage=types.Usage())
    assert resp.stop_reason == "end_turn"
    with pytest.raises(ValidationError):
        types.LLMResponse(content=[], stop_reason="stop", model="m", usage=types.Usage())
    assert typing.get_args(types.LLMResponse.model_fields["stop_reason"].annotation) == (
        "end_turn", "tool_use", "max_tokens", "refusal")
    assert issubclass(types.LLMError, Exception)
    assert types.ToolSpec(name="n", description="d", input_schema={}).name == "n"
    assert _params(types.LLMClient.complete) == [("self", POS, E), ("request", POS, E)]


# ---------- 3.2 redact.py ----------

def test_redact_constants_and_identity_bodies():
    assert redact.PLACEHOLDERS == {"name": "[NAME]", "dob": "[DOB]", "member_id": "[MEMBER_ID]",
                                   "address": "[ADDRESS]", "phone": "[PHONE]"}
    assert redact.ALLOWLIST == frozenset({"120 MAIN ST", "PO BOX 4400", "2200 Harbor Way",
                                          "1-800-555-0140", "1-800-555-0190"})
    assert redact.PHI_KEYS == frozenset({"name", "patient_name", "dob", "date_of_birth", "member_id",
                                         "address", "phone"})
    assert issubclass(redact.RedactionError, Exception)
    assert _params(redact.redact_text) == [("text", POS, E)]
    assert _params(redact.redact_obj) == [("obj", POS, E)]
    assert _params(redact.redact_request) == [("req", POS, E)]
    # WP-0 contract body is identity (A replaces it).
    assert redact.redact_text("abc\n") == "abc\n"


# ---------- 3.3 llm/guard.py ----------

class _Echo:
    def __init__(self):
        self.seen: list[types.LLMRequest] = []

    def complete(self, request: types.LLMRequest) -> types.LLMResponse:
        self.seen.append(request)
        return types.LLMResponse(content=[types.TextBlock(text="ok")], stop_reason="end_turn",
                                 model=request.model, usage=types.Usage())


def test_guard_contract_body():
    assert _params(guard.RedactingClient.__init__) == [("self", POS, E), ("inner", POS, E), ("log", POS, None)]
    log = guard.PromptLog()
    assert log.requests == [] and log.texts() == []
    inner = _Echo()
    client = guard.RedactingClient(inner, log)
    req = types.LLMRequest(purpose="explain", case_id="CLM-0001#L1#CO-197", model="m", system="s",
                           messages=[types.Message(role="user", content=[types.TextBlock(text="x")])],
                           max_tokens=5)
    assert client.complete(req).content[0].text == "ok"
    assert len(inner.seen) == 1 and log.requests == inner.seen
    assert log.texts() == [inner.seen[0].model_dump_json()]
    guard.RedactingClient(_Echo()).complete(req)  # log is optional


# ---------- 3.4 tracing.py ----------

def test_tracing_contract(tmp_path: Path, monkeypatch):
    # Signatures plus "unconfigured = disabled"; WP-A's own tests cover the real exporter.
    monkeypatch.delenv(tracing.TRACE_ENV, raising=False)
    assert tracing.TRACE_ENV == "REMITWATCH_TRACE_FILE"
    assert _params(tracing.configure_tracing) == [("path", POS, None)]
    assert tracing.configure_tracing() is None
    with tracing.span("eval.run", run_id="r1", cases=50) as handle:
        assert isinstance(handle, tracing.SpanHandle)
        handle.set(status="ok", calls=1)
        handle.fail(ValueError("boom"))
    assert _params(tracing.SpanHandle.fail) == [("self", POS, E), ("exc", POS, E), ("status", POS, "error")]
    assert _params(tracing.read_trace) == [("path", POS, E)]
    assert tracing.shutdown_tracing() is None
    assert _params(tracing.install_log_redaction) == []
    assert list(tmp_path.iterdir()) == []


def test_phi_scan_entry_point_signature():
    assert _params(phi_scan.scan_run) == [("paths", POS, E), ("texts", POS, E)]


# ---------- 3.5 evalrun/history.py header ----------

def test_history_header_exact():
    assert history.HISTORY_HEADER == (
        "timestamp_utc,git_sha,git_dirty,subject,mode,model,cases,field_accuracy,extraction_wrong_passed,"
        "extraction_wrong_blank,extraction_held_share,match_accuracy_claims,match_accuracy_lines,"
        "explain_pass_rate,phi_leaks,runaway_pass,cost_usd,notes,"
        "verifier_golden_pass,verifier_catch_rate,verifier_trap_pass,verifier_new_false_holds"
    )


# ---------- 3.6 agent ----------

def test_agent_models_contract():
    assert typing.get_args(models.Status) == ("completed", "step_budget_exhausted", "token_budget_exhausted",
                                              "circuit_open", "model_error")
    assert models.CATEGORY_TO_FIX == {
        "prior_auth": "retro_auth_or_appeal", "medical_necessity": "correct_dx_resubmit_or_appeal",
        "timely_filing": "appeal_with_filing_proof", "duplicate": "no_action_confirm_original",
        "bundling": "corrected_claim_modifier_25", "missing_info": "add_provider_id_resubmit",
        "coding_mismatch": "fix_dx_corrected_claim", "eligibility": "reverify_eligibility_rebill",
    }
    assert set(typing.get_args(models.FixAction)) == set(models.CATEGORY_TO_FIX.values())
    assert models.EXPLAINER_INSTRUCTIONS_VERSION == "2026-12-15.e1"
    b = models.Budget()
    # Field set and order are the contract. The numbers are SWE-C's (live budgets per the Tech Lead's I2
    # ruling, now (6, 20_000, 4096, 2, 2, 3, 180_000)) and are pinned in tests/test_agent_models.py on
    # gate1/explainer-agent, so this file stays green on every branch before and after that merge.
    assert list(models.Budget.model_fields) == ["max_steps", "max_tokens", "max_output_per_call", "max_tool_errors",
                                                "max_repeat_calls", "run_max_consecutive_failures", "run_max_tokens"]
    assert all(isinstance(getattr(b, f), int) and getattr(b, f) > 0 for f in models.Budget.model_fields)
    assert b.max_steps == 6 and b.max_tool_errors == 2 and b.max_repeat_calls == 2  # unchanged by I2
    with pytest.raises(ValidationError):
        b.max_steps = 99  # frozen
    task = models.DenialTask(claim_id="CLM-0003", line_number=1, group_code="CO", carc="197",
                             rarcs=["N54"], category="prior_auth")
    key = hashlib.sha256(b"x").hexdigest()
    exp = models.DenialExplanation(
        claim_id="CLM-0003", line_number=1, group_code="CO", carc="197", rarcs=["N54"], category="prior_auth",
        explanation="CO-197", citations=[models.Citation(source="reference_table", ref="carc:197", quote="q")],
        fix=models.ProposedFix(action="retro_auth_or_appeal", detail="d"), idempotency_key=key,
        agent_run_id="r", steps_used=3, tokens_used=10)
    assert exp.status == "pending_approval"
    with pytest.raises(ValidationError):
        models.DenialExplanation(**{**exp.model_dump(), "status": "approved"})
    with pytest.raises(ValidationError):
        models.DenialExplanation(**{**exp.model_dump(), "idempotency_key": "nothex"})
    with pytest.raises(ValidationError):
        models.DenialExplanation(**{**exp.model_dump(), "citations": []})
    out = models.AgentOutcome(task=task, status="completed", terminated_by="final_answer", model_calls=3,
                              tool_calls=2, tokens_used=10, explanation=exp)
    assert out.explanation is exp or out.explanation == exp
    assert _params(models.idempotency_key) == [("task", POS, E)]
    assert _params(models.denial_tasks) == [("matches", POS, E)]


def test_agent_tools_contract():
    assert set(tools.TOOL_NAMES) == {"get_claim_context", "lookup_reason_code"}
    assert isinstance(tools.TOOL_NAMES, frozenset)
    assert dataclasses.is_dataclass(tools.Tool)
    assert [f.name for f in dataclasses.fields(tools.Tool)] == ["name", "read_only", "spec", "run"]
    assert tools.Tool.__dataclass_params__.frozen
    assert _params(tools.ContextStore.__init__) == [("self", POS, E), ("claims", POS, E), ("matches", POS, E),
                                                    ("remittances", POS, E), ("pages", POS, E)]
    assert _params(tools.ContextStore.page) == [("self", POS, E), ("claim_id", POS, E)]
    assert _params(tools.ContextStore.spans) == [("self", POS, E), ("claim_id", POS, E)]
    assert _params(tools.get_claim_context) == [("store", POS, E), ("claim_id", POS, E)]
    assert _params(tools.lookup_reason_code) == [("ref", POS, E), ("code", POS, E), ("on", POS, E)]
    assert _params(tools.build_tools) == [("store", POS, E), ("ref", POS, E), ("on", POS, E)]


def test_agent_loop_and_rest_contract():
    assert _params(loop.explain_denial) == [
        ("task", POS, E), ("client", KW, E), ("tools", KW, E), ("store", KW, E), ("model", KW, E),
        ("budget", KW, models.Budget()), ("run_id", KW, E)]
    assert _params(loop.explain_denials) == [
        ("matches", POS, E), ("client", KW, E), ("store", KW, E), ("ref", KW, E), ("model", KW, E),
        ("proposals", KW, E), ("budget", KW, models.Budget()), ("run_id", KW, E)]
    import remitwatch.agent as agent

    assert agent.explain_denials is loop.explain_denials

    client = scripted.ScriptedClient(lambda r: None)
    assert client.calls == []
    assert _params(scripted.golden_client) == [("store", POS, E), ("ref", POS, E)]
    assert set(scripted.RUNAWAY_SCRIPTS) == {"repeat_same_call", "endless_new_calls", "huge_outputs",
                                             "tool_always_errors", "write_tool_request", "malformed_final"}

    assert checks.ExplainScore(passed=9, total=9, failures=[]).total == 9
    assert _params(checks.score_explanations) == [("outcomes", POS, E), ("key", POS, E)]
    assert runaway_eval.RunawayReport(passed=6, total=6, failures=[]).passed == 6
    assert _params(runaway_eval.run_runaway_cases) == [
        ("store", POS, E), ("ref", POS, E), ("cases_path", POS, Path("evals/cases/runaway.json"))]


# ---------- conftest guards ----------

def test_socket_guard_raises():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="network"):
            s.connect(("127.0.0.1", 9))
        with pytest.raises(RuntimeError, match="network"):
            s.connect_ex(("127.0.0.1", 9))
    finally:
        s.close()


def test_api_key_env_cleared():
    import os

    assert "ANTHROPIC_API_KEY" not in os.environ
    assert "EVAL_LIVE_APPROVED" not in os.environ


# ---------- Verifier contracts: ClaimResult.reply (PLAN section 2) ----------

class _Raw:
    def __init__(self, raw: str):
        self.raw = raw

    def read(self, labeled_page: str) -> tuple[str, str]:
        return self.raw, "fixed"


def test_claim_result_carries_the_reply_claim():
    from remitwatch.extractor.service import ClaimResult, extract
    from remitwatch.reference import load_reference_data
    from tests.oracle_fixtures import oracle_reply, page

    reply = oracle_reply("CLM-0001")
    out = extract(page("CLM-0001"), _Raw(reply.model_dump_json()), load_reference_data())
    assert [c.reply for c in out.claims] == reply.claims
    # Duplicate claim ids still carry the claim the model reported.
    dup = reply.model_copy(update={"claims": [reply.claims[0], reply.claims[0]]})
    out = extract(page("CLM-0001"), _Raw(dup.model_dump_json()), load_reference_data())
    assert [c.reply for c in out.claims] == dup.claims
    # Saved runs written before `reply` existed still load (defaults).
    legacy = ClaimResult.model_validate({"reported_claim_id": "X", "result": {"remittance": None}})
    assert legacy.reply is None and legacy.totals_checked is False
