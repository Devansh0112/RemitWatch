"""Shared fakes for SWE-B's eval-harness tests (no network, no SDK)."""

from __future__ import annotations

from types import SimpleNamespace

from remitwatch.llm.types import LLMError, LLMRequest, LLMResponse, TextBlock, Usage

ROOT_RUN = "data/eobs/runs/claude-opus-5-5"


class FakeClient:
    """LLMClient returning a fixed response (or raising), recording every request."""

    def __init__(self, text: str = '{"claims": []}', stop_reason: str = "end_turn", model: str = "m",
                 usage: Usage | None = None, error: Exception | None = None, content=None):
        self.calls: list[LLMRequest] = []
        self._text, self._stop, self._model = text, stop_reason, model
        self._usage = usage or Usage()
        self._error = error
        self._content = content

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        if self._error is not None:
            raise self._error
        content = self._content if self._content is not None else [TextBlock(text=self._text)]
        return LLMResponse(content=content, stop_reason=self._stop, model=self._model, usage=self._usage)


class FakeSDKMessages:
    """Stands in for anthropic's messages / beta.messages resource."""

    def __init__(self, blocks=None, stop_reason="end_turn", model="claude-opus-5-5", usage=(11, 7), error=None):
        self.calls: list[dict] = []
        self._blocks = blocks if blocks is not None else [SimpleNamespace(type="text", text="{}")]
        self._stop, self._model, self._usage, self._error = stop_reason, model, usage, error

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return SimpleNamespace(stop_reason=self._stop, model=self._model, content=self._blocks,
                               usage=SimpleNamespace(input_tokens=self._usage[0], output_tokens=self._usage[1]))


def fake_sdk(messages: FakeSDKMessages, beta: FakeSDKMessages | None = None):
    return SimpleNamespace(messages=messages, beta=SimpleNamespace(messages=beta or messages))


__all__ = ["FakeClient", "FakeSDKMessages", "fake_sdk", "LLMError"]


def good_scores(**over):
    from remitwatch.evalrun.pipeline import StageScores

    base = dict(field_accuracy=1.0, field_right=584, field_total=584, extraction_wrong_passed=0,
                extraction_wrong_blank=0, extraction_held_share=0.0, match_accuracy_claims=1.0, claims_matching=50,
                match_accuracy_lines=1.0, lines_matching=64, lines_total=64, explain_pass_rate=1.0, explain_passed=9,
                explain_total=9, phi_leaks=0, runaway_pass=1.0, runaway_passed=6, runaway_total=6,
                explain_completed=9, phi_cases_failed=0)
    return StageScores(**{**base, **over})


def make_result(mode="fixture", gate=None, **score_over):
    from decimal import Decimal

    from remitwatch.evalrun.gate import GateResult
    from remitwatch.evalrun.pipeline import RunResult

    return RunResult(run_id="20261215T000000Z-fixture", mode=mode, model="claude-opus-5-5", cases=50,
                     scores=good_scores(**score_over), cost_usd=Decimal("0") if mode == "fixture" else None,
                     usage={"extract": Usage()}, differences=[], wrong_values=[], agent_outcomes=[],
                     trace_file=None, gate=gate or GateResult(passed=True, reasons=[]),
                     notes="replayed" if mode == "fixture" else "")


# ---------- fakes for the A/C stages (B never imports A/C logic in its own tests) ----------

class FakeStore:
    def __init__(self, claims, matches, remittances, pages):
        self.claims, self.matches, self.remittances, self.pages = claims, matches, remittances, pages


class FakeProposalStore:
    def __init__(self, path=None):
        self.path = path


def denied_lines() -> list[tuple[str, int]]:
    from pathlib import Path

    from remitwatch.models import AnswerKey

    key = AnswerKey.model_validate_json(
        (Path(__file__).resolve().parent.parent / "data" / "golden" / "expected.json").read_text())
    return sorted((cid, l.line_number) for cid, c in key.claims.items() for l in c.lines if l.denial is not None)


def completed_outcomes():
    """One completed, pending_approval outcome per denied line in the answer key (shape only)."""
    from remitwatch.agent.models import AgentOutcome, Citation, DenialExplanation, DenialTask, ProposedFix

    out = []
    for cid, n in denied_lines():
        task = DenialTask(claim_id=cid, line_number=n, group_code="CO", carc="197", rarcs=[], category="prior_auth")
        exp = DenialExplanation(
            claim_id=cid, line_number=n, group_code="CO", carc="197", rarcs=[], category="prior_auth",
            explanation="CO-197", citations=[Citation(source="reference_table", ref="carc:197", quote="q")],
            fix=ProposedFix(action="retro_auth_or_appeal", detail="d"), idempotency_key="0" * 64,
            agent_run_id="r", steps_used=3, tokens_used=0)
        out.append(AgentOutcome(task=task, status="completed", terminated_by="final_answer", model_calls=3,
                                tool_calls=2, tokens_used=0, explanation=exp))
    return out


def fake_outcomes(n=9):
    from remitwatch.agent.models import AgentOutcome, DenialTask

    return [AgentOutcome(task=DenialTask(claim_id=f"CLM-{i:04d}", line_number=1, group_code="CO", carc="197",
                                         rarcs=[], category="prior_auth"),
                         status="completed", terminated_by="final_answer", model_calls=3, tool_calls=2,
                         tokens_used=0, explanation=None) for i in range(1, n + 1)]


def install_stage_fakes(monkeypatch, *, explain=True, phi=True, runaway=True, phi_hits=0, case_leaks=0,
                        runaway_passed=6, cases_passed=13, cases_total=13, case_failures=(),
                        runaway_failures=(), outcomes=None):
    """Replace every A/C entry point the pipeline calls with a thin fake. Returns a dict of captured calls."""
    import sys
    from types import SimpleNamespace

    from remitwatch import phi_scan
    from remitwatch.agent import checks, runaway_eval, scripted, tools

    seen: dict = {}
    monkeypatch.setattr(tools, "ContextStore", FakeStore)
    monkeypatch.setitem(sys.modules, "remitwatch.agent.proposals", SimpleNamespace(ProposalStore=FakeProposalStore))
    monkeypatch.setattr(scripted, "golden_client", lambda store, ref: FakeClient(model="scripted"))
    if explain:
        prepared = completed_outcomes() if outcomes is None else outcomes  # read the key now, not mid-run

        def explainer(matches, *, client, store, ref, model, proposals, run_id, **kw):
            seen["explain"] = dict(client=client, store=store, proposals=proposals, run_id=run_id, matches=matches)
            return prepared

        seen["explainer"] = explainer
        monkeypatch.setattr(checks, "score_explanations",
                            lambda outcomes, key: checks.ExplainScore(passed=len(outcomes), total=9, failures=[]))
    if phi:
        def scan_run(paths, texts):
            seen.setdefault("scans", []).append((list(paths), list(texts)))
            seen["scan"] = seen["scans"][0]
            return ["hit"] * phi_hits

        monkeypatch.setattr(phi_scan, "scan_run", scan_run)
        monkeypatch.setitem(sys.modules, "remitwatch.phi_eval",
                            SimpleNamespace(run_phi_cases=lambda: SimpleNamespace(
                                leaks=case_leaks, passed=cases_passed, total=cases_total,
                                failures=list(case_failures))))
    if runaway:
        monkeypatch.setattr(runaway_eval, "run_runaway_cases",
                            lambda store, ref, cases_path=None: seen.setdefault("order", []).append("runaway") or
                            runaway_eval.RunawayReport(passed=runaway_passed, total=6,
                                                       failures=list(runaway_failures)))
    return seen


def install_not_built(monkeypatch):
    """Force the pre-integration state (A/C entry points raise NotImplementedError), whatever is merged."""
    import remitwatch.agent as agent_pkg
    from remitwatch import phi_scan
    from remitwatch.agent import runaway_eval, tools

    def not_built(*a, **k):
        raise NotImplementedError("not built")

    monkeypatch.setattr(tools, "ContextStore", not_built)
    monkeypatch.setattr(agent_pkg, "explain_denials", not_built)
    monkeypatch.setattr(phi_scan, "scan_run", not_built)
    monkeypatch.setattr(runaway_eval, "run_runaway_cases", not_built)
    import sys
    from types import SimpleNamespace

    monkeypatch.setitem(sys.modules, "remitwatch.phi_eval", SimpleNamespace(run_phi_cases=not_built))


class SpanSpy:
    """Stands in for tracing.span: records each span's name with its open-time and set() attributes.
    Used instead of a trace file so the test needs no unmerged tracing code."""

    def __init__(self):
        self.spans: list[tuple[str, dict]] = []

    def __call__(self, name, **attrs):
        from contextlib import contextmanager

        record = dict(attrs)
        self.spans.append((name, record))

        class _Handle:
            def set(self, **more):
                record.update(more)

            def fail(self, exc, status="error"):
                record["status"] = status

        @contextmanager
        def cm():
            yield _Handle()

        return cm()

    def named(self, name):
        return [attrs for n, attrs in self.spans if n == name]


def install_verifier_fakes(monkeypatch, *, golden_review=None, eval_scores=None, review_findings=None):
    """Fake the verifier stage the pipeline calls (Chloe's routing/context, the case eval). Returns captured calls.
    golden_review: {claim_id: [rule ids]} sent to review; every other claim passes with its extracted remittance.
    review_findings: {claim_id: [Finding]} sent to review with exactly these findings (field/found/expected/span)."""
    from remitwatch.evalrun import pipeline
    from remitwatch.evalrun.verifier_eval import VerifierEvalScores
    from remitwatch.extraction import source_hash
    from remitwatch.verifier.models import VERIFIER_VERSION, Finding, VerifierResult

    golden_review = golden_review or {}
    seen: dict = {"route": [], "match": [], "queued": []}

    def route_case(claim_id, extraction, page, ref, context, queue):
        seen["route"].append((claim_id, context, queue))
        ids = sorted(set(golden_review.get(claim_id, [])))
        findings = (review_findings or {}).get(claim_id) or [
            Finding(field="lines.1.paid_amount", rule_id=i, expected=None, found=None, source_span=None) for i in ids]
        ids = ids or sorted({f.rule_id for f in findings})
        verdict = VerifierResult(
            claim_id=claim_id, source_sha256=source_hash(page), verifier_version=VERIFIER_VERSION,
            status="review" if ids else "pass", findings=findings)
        if ids:
            seen["queued"].append(claim_id)
            return verdict, None
        claim = next(c for c in extraction.claims if c.reported_claim_id == claim_id)
        return verdict, claim.result.remittance

    real_match = pipeline.match_remittance

    def match(remittance, ref):
        seen["match"].append(remittance.claim_id)
        return real_match(remittance, ref)

    scores = eval_scores or VerifierEvalScores(mode1_caught=13, mode1_total=13, mode2_caught=14, mode2_total=14,
                                               traps_passed=11, traps_total=11, failures=[])
    monkeypatch.setattr(pipeline.routing, "route_case", route_case)
    monkeypatch.setattr(pipeline.verifier_context, "load_claim_contexts", lambda d: {"CLM-0001": "ctx-CLM-0001"})
    monkeypatch.setattr(pipeline.verifier_eval, "run_verifier_eval", lambda ref, **kw: scores)
    monkeypatch.setattr(pipeline, "match_remittance", match)
    return seen
