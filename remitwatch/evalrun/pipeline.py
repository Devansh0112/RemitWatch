"""Gate 1 eval pipeline (PLAN section 3.5).

Order: build clients -> per case ingest/extract/match -> explain -> score_run (first read of the answer
keys) -> PHI scan + PHI cases -> runaway cases -> gate. Stages backed by SWE-A/SWE-C code that is not
built yet (NotImplementedError/ImportError) score None, and None always fails the gate.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal

from remitwatch import phi_scan, tracing
from remitwatch.agent import checks, runaway_eval, tools
from remitwatch.agent.models import AgentOutcome
from remitwatch.eval.score import FieldOutcome, score_page
from remitwatch.evalrun import gate, metrics, report
from remitwatch.evalrun.clients import Clients, build_clients
from remitwatch.evalrun.gate import GateResult
from remitwatch.extraction import ExtractedRemittance
from remitwatch.extractor.llm_reader import LLMPageReader
from remitwatch.extractor.reply import ModelReply
from remitwatch.extractor.service import ExtractionResult, extract
from remitwatch.grading import grade
from remitwatch.llm.guard import PromptLog
from remitwatch.llm.types import Usage
from remitwatch.llm.usage import UsageLedger, load_prices
from remitwatch.matcher import MatchResult, match_remittance
from remitwatch.models import AnswerKey, Claim, _Strict
from remitwatch.reference import ReferenceData, load_reference_data

Mode = Literal["fixture", "live"]


class StageScores(_Strict):
    field_accuracy: float
    field_right: int
    field_total: int
    extraction_wrong_passed: int
    extraction_wrong_blank: int
    extraction_held_share: float
    match_accuracy_claims: float
    claims_matching: int
    match_accuracy_lines: float
    lines_matching: int
    lines_total: int
    explain_pass_rate: float | None
    explain_passed: int | None
    explain_total: int | None
    phi_leaks: int | None
    runaway_pass: float | None
    runaway_passed: int | None
    runaway_total: int | None


class RunResult(_Strict):
    run_id: str
    mode: Mode
    subject: Literal["remitwatch"] = "remitwatch"
    model: str
    cases: int
    scores: StageScores
    cost_usd: Decimal | None
    usage: dict[str, Usage]
    differences: list[str]
    wrong_values: list[FieldOutcome]
    agent_outcomes: list[AgentOutcome]
    trace_file: Path | None
    gate: GateResult
    notes: str



ROOT = Path(__file__).resolve().parents[2]
EOBS = ROOT / "data" / "eobs"
RUNAWAY_CASES = ROOT / "evals" / "cases" / "runaway.json"
GOLDEN = ROOT / "data" / "golden"
NOT_BUILT = (NotImplementedError, ImportError)


def _inputs(p: Path) -> Path:
    """Input paths resolve against the repo; output paths stay relative to the caller's cwd."""
    return p if p.is_absolute() else ROOT / p


@dataclass
class _Run:
    """Everything gathered before scoring. Holds no answer-key data."""
    run_id: str
    mode: str
    model: str
    case_ids: list[str]
    ref: ReferenceData
    out: Path
    pages: dict[str, str] = field(default_factory=dict)
    extractions: dict[str, ExtractionResult] = field(default_factory=dict)
    remittances: dict[str, ExtractedRemittance] = field(default_factory=dict)
    matches: dict[str, MatchResult] = field(default_factory=dict)
    store: object | None = None
    outcomes: list[AgentOutcome] | None = None
    problems: list[str] = field(default_factory=list)


def _stage(run: _Run, name: str, fn: Callable[[], object]) -> object | None:
    """Run one A/C-backed stage. Not built yet (stub) -> None; any other error -> None plus a recorded problem.
    A None score always fails the gate (gate.evaluate), so neither state can count as a pass."""
    try:
        return fn()
    except NOT_BUILT:
        return None
    except Exception as exc:
        run.problems.append(f"{name} failed: {type(exc).__name__}: {exc}")
        return None


def _case_ids(case_ids: Sequence[str] | None) -> list[str]:
    if case_ids:
        return list(case_ids)
    return sorted(p.stem for p in EOBS.glob("CLM-*.txt"))


def _extract_and_match(run: _Run, clients: Clients) -> None:
    for cid in run.case_ids:
        with tracing.span("pipeline.case", claim_id=cid) as case_span:
            with tracing.span("ingest", claim_id=cid):
                page = (EOBS / f"{cid}.txt").read_text(encoding="utf-8")
            run.pages[cid] = page
            with tracing.span("extract", claim_id=cid) as sp:
                result = extract(page, LLMPageReader(clients.extract, cid, run.model), run.ref)
                sp.set(failed=result.audit.failure is not None, claims=len(result.claims))
            run.extractions[cid] = result
            claim = next((c for c in result.claims if c.reported_claim_id == cid), None)
            remittance = None if claim is None else claim.result.remittance
            if remittance is None:
                case_span.set(status="held")
                continue  # no remittance -> no MatchResult; grading counts it as missing
            run.remittances[cid] = remittance
            with tracing.span("match", claim_id=cid) as sp:
                run.matches[cid] = match_remittance(remittance.to_plain(), run.ref)
                sp.set(status=run.matches[cid].status)
            case_span.set(status="matched")


def _build_store(run: _Run) -> object:
    claims_raw = json.loads((GOLDEN / "claims.json").read_text(encoding="utf-8"))
    claims = {c["claim_id"]: Claim.model_validate(c) for c in claims_raw if c["claim_id"] in run.pages}
    return tools.ContextStore(claims=claims, matches=run.matches, remittances=run.remittances, pages=run.pages)


def _explain(run: _Run, clients: Clients, explainer: Callable | None, injected: bool, rebuild: Callable) -> list:
    run.store = _build_store(run)
    explain_client = clients.explain if injected else rebuild(run.store).explain
    proposals_mod = importlib.import_module("remitwatch.agent.proposals")
    proposals = proposals_mod.ProposalStore(run.out / "proposals.jsonl")
    fn = explainer or importlib.import_module("remitwatch.agent").explain_denials
    with tracing.span("explain", run_id=run.run_id) as sp:
        outcomes = fn(run.matches, client=explain_client, store=run.store, ref=run.ref, model=run.model,
                      proposals=proposals, run_id=run.run_id)
        sp.set(outcomes=len(outcomes))
    return list(outcomes)


@dataclass
class _Scored:
    fields: metrics.FieldScores
    claims_matching: int
    lines_matching: int
    lines_total: int
    differences: list[str]
    explain: object | None


def score_run(run: _Run) -> _Scored:
    """The FIRST and only place the answer keys (oracle.json, expected.json) are read."""
    oracle = json.loads((EOBS / "oracle.json").read_text(encoding="utf-8"))
    key = AnswerKey.model_validate_json((GOLDEN / "expected.json").read_text(encoding="utf-8"))
    key = key.model_copy(update={"claims": {c: key.claims[c] for c in run.case_ids if c in key.claims}})
    outcomes = []
    for cid in run.case_ids:
        expected = ModelReply.model_validate(oracle[cid]).claims[0]
        outcomes += score_page(expected, run.extractions[cid], run.ref)
    graded = grade(run.matches, key)
    lines_ok, lines_total = metrics.line_matches(run.matches, key)
    explain = None
    if run.outcomes is not None:
        explain = _stage(run, "explain", lambda: checks.score_explanations(run.outcomes, key))
    return _Scored(fields=metrics.field_scores(outcomes), claims_matching=graded.claims_matching,
                   lines_matching=lines_ok, lines_total=lines_total, differences=list(graded.differences),
                   explain=explain)


def _phi(run: _Run, prompt_log: PromptLog, trace_file: Path | None, findings: str) -> int:
    (run.out / "findings.md").write_text(findings, encoding="utf-8")
    paths = [p for p in sorted(run.out.iterdir()) if p.is_file()]
    if trace_file is not None and Path(trace_file).exists():
        paths.insert(0, Path(trace_file))
    hits = phi_scan.scan_run(paths, prompt_log.texts())
    cases = importlib.import_module("remitwatch.phi_eval").run_phi_cases()
    return len(hits) + int(cases.leaks)


def run_pipeline(mode: Mode = "fixture", *, case_ids: Sequence[str] | None = None,
                 run_dir: Path = Path("data/eobs/runs/claude-opus-5-5"), model: str = "claude-opus-5-5",
                 out_dir: Path = Path("evals/out"), explainer: Callable | None = None,
                 clients: Clients | None = None, run_id: str | None = None,
                 trace_file: Path | None = None) -> RunResult:
    """run_id and trace_file are optional additions to the PLAN 3.5 signature (B is the only caller):
    the CLI picks run_id first so it can name traces/<run_id>.jsonl, and the PHI scan needs that path."""
    run_id = run_id or f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{mode}"
    ref = load_reference_data()
    run = _Run(run_id=run_id, mode=mode, model=model, case_ids=_case_ids(case_ids), ref=ref,
               out=Path(out_dir) / run_id)
    run.out.mkdir(parents=True, exist_ok=True)
    ledger, prompt_log = UsageLedger(), PromptLog()
    run_dir = _inputs(Path(run_dir))

    def rebuild(store):
        return build_clients(mode, run_dir=run_dir, model=model, ledger=ledger, prompt_log=prompt_log,
                             store=store, ref=ref)

    injected = clients is not None
    with tracing.span("eval.run", run_id=run_id, mode=mode, model=model, cases=len(run.case_ids)) as root:
        active = clients if injected else rebuild(None)
        _extract_and_match(run, active)
        run.outcomes = _stage(run, "explain", lambda: _explain(run, active, explainer, injected, rebuild))
        scored = score_run(run)
        differences = scored.differences + run.problems
        findings = report.render_findings(differences, scored.fields.wrong_values)
        phi_leaks = _stage(run, "phi scan", lambda: _phi(run, prompt_log, trace_file, findings))
        runaway = None
        if run.store is not None:
            runaway = _stage(run, "runaway", lambda: runaway_eval.run_runaway_cases(run.store, ref, RUNAWAY_CASES))
        differences = scored.differences + run.problems  # problems from the later stages too
        if scored.explain is not None:
            differences += [f"explain: {f}" for f in scored.explain.failures]
        if runaway is not None:
            differences += [f"runaway: {f}" for f in runaway.failures]

        f = scored.fields
        n = len(run.case_ids)
        ex = scored.explain
        scores = StageScores(
            field_accuracy=f.accuracy, field_right=f.right, field_total=f.total,
            extraction_wrong_passed=f.wrong_passed, extraction_wrong_blank=f.wrong_blank,
            extraction_held_share=f.held_share,
            match_accuracy_claims=scored.claims_matching / n if n else 0.0, claims_matching=scored.claims_matching,
            match_accuracy_lines=scored.lines_matching / scored.lines_total if scored.lines_total else 0.0,
            lines_matching=scored.lines_matching, lines_total=scored.lines_total,
            explain_pass_rate=(ex.passed / ex.total if ex.total else 0.0) if ex is not None else None,
            explain_passed=ex.passed if ex is not None else None,
            explain_total=ex.total if ex is not None else None,
            phi_leaks=phi_leaks,
            runaway_pass=(runaway.passed / runaway.total if runaway.total else 0.0) if runaway is not None else None,
            runaway_passed=runaway.passed if runaway is not None else None,
            runaway_total=runaway.total if runaway is not None else None,
        )
        # Fixture mode bills nothing: replay reports 0 tokens, and the scripted explainer's token counts are
        # estimates that drive its budgets, not usage anyone pays for. Tokens are still recorded in `usage`.
        cost = Decimal(0) if mode == "fixture" else ledger.cost_usd(load_prices())
        notes = [n for n, on in (("replayed", mode == "fixture"), ("price_unsourced", cost is None)) if on]
        result = RunResult(
            run_id=run_id, mode=mode, model=model, cases=n, scores=scores, cost_usd=cost,
            usage={k: v for k, v in ledger.totals().items()}, differences=differences,
            wrong_values=f.wrong_values, agent_outcomes=run.outcomes or [], trace_file=trace_file,
            gate=GateResult(passed=False, reasons=["not evaluated"]), notes="; ".join(notes),
        )
        result = result.model_copy(update={"gate": gate.evaluate(result)})
        root.set(gate="PASS" if result.gate.passed else "FAIL")
    return result
