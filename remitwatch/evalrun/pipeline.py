"""Gate 1 eval pipeline (PLAN section 3.5) plus the verifier stage (Verifier PLAN section 2 "Routing point").

Order: build clients -> per case ingest/extract/VERIFY/match (review skips match and the explainer and lands in
<out>/review_queue.jsonl) -> verifier eval cases -> explain -> score_run (first read of the answer
keys) -> runaway cases -> final differences + findings.md -> PHI scan (run files + every outbound prompt)
+ #8 PHI cases -> gate. Stages backed by SWE-A/SWE-C code that is not built yet
(NotImplementedError/ImportError) score None, and None always fails the gate.

finalize_run (the CLI's last step, after tracing is shut down) renders evals/latest.md and the history
row in memory, scans them together with the finished trace, and writes exactly the bytes it scanned.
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
from remitwatch.agent.models import EXPLAINER_INSTRUCTIONS_VERSION as EXP
from remitwatch.agent.models import AgentOutcome
from remitwatch.eval.score import FieldOutcome, score_page
from remitwatch.evalrun import gate, metrics, report, verifier_eval
from remitwatch.evalrun import history
from remitwatch.evalrun.clients import Clients, build_clients, wrap
from remitwatch.evalrun.gate import GateResult
from remitwatch.evalrun.verifier_eval import VerifierEvalScores
from remitwatch.extraction import ExtractedRemittance, source_hash
from remitwatch.extractor.llm_reader import LLMPageReader
from remitwatch.extractor.readers import INSTRUCTIONS_VERSION as EXT
from remitwatch.extractor.reply import ModelReply
from remitwatch.extractor.service import ExtractionResult, extract
from remitwatch.grading import grade
from remitwatch.llm.guard import PromptLog
from remitwatch.llm.replay import CALLS_FILE, RecordedReplayClient, RecordingClient
from remitwatch.llm.types import Usage
from remitwatch.llm.usage import UsageLedger, load_prices
from remitwatch.matcher import MatchResult, match_remittance
from remitwatch.models import AnswerKey, Claim, _Strict
from remitwatch.reference import ReferenceData, load_reference_data
from remitwatch.verifier import context as verifier_context
from remitwatch.verifier import routing
from remitwatch.verifier.models import ClaimContext, VerifierResult
from remitwatch.verifier.review_queue import ReviewQueue

Mode = Literal["fixture", "live", "replay"]  # "replay" = a recorded live run replayed at $0 (gated like live)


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
    # Added after review (defaults keep older callers valid):
    explain_completed: int | None = None   # denied lines with a completed, pending_approval proposal
    phi_cases_failed: int | None = None    # #8 cases that failed (with or without a leak)
    phi_scan_error: str | None = None      # the final scan of the written files raised (fail closed)
    replay_drift: int | None = None        # replay only: calls whose request differs from the recording
    replay_missing: int | None = None      # replay only: calls with no recording
    replay_allow_drift: bool = False       # replay only: drifted calls were replayed anyway (not gate-eligible)
    replay_ineligible: list[str] = []      # replay only: "recording truncated" / "recording partial"
    # Verifier build (None = not run; a None never passes the VERIFIER GATE):
    verifier_golden_pass: int | None = None       # golden cases whose VerifierResult is "pass"
    verifier_golden_total: int | None = None      # golden cases verified
    verifier_new_false_holds: int | None = None   # "review" although the extraction scores all right
    verifier_eval: VerifierEvalScores | None = None   # evals/cases/verifier.json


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
    recording: Path | None = None   # live: where this run was recorded; replay: the recording replayed
    verifier_gate: GateResult = GateResult(passed=False, reasons=["not evaluated"])
    reviews: list[str] = []         # "<claim_id>: <rule ids> (<fields>)" per biller-review claim; ids/paths only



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
    contexts: dict[str, ClaimContext] | None = None    # None: the context loader is not built
    review_queue: ReviewQueue | None = None
    verifications: dict[str, VerifierResult] = field(default_factory=dict)
    verify_failed: set[str] = field(default_factory=set)   # route_case raised: no verdict (fail closed)
    verifier_built: bool = True     # False once routing raised NotImplementedError/ImportError (a stub branch)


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
    # Span attributes (P1-2 AC2): stage, claim_id, source_sha256 (hash of the ORIGINAL page, not PHI) and
    # instructions_version on every span this module opens.
    for cid in run.case_ids:
        with tracing.span("pipeline.case", stage="pipeline", claim_id=cid, instructions_version=EXT) as case_span:
            with tracing.span("ingest", stage="ingest", claim_id=cid, instructions_version=EXT) as sp:
                page = (EOBS / f"{cid}.txt").read_text(encoding="utf-8")
                sha = source_hash(page)
                sp.set(source_sha256=sha)
            case_span.set(source_sha256=sha)
            run.pages[cid] = page
            with tracing.span("extract", stage="extract", claim_id=cid, instructions_version=EXT) as sp:
                result = extract(page, LLMPageReader(clients.extract, cid, run.model), run.ref)
                sp.set(source_sha256=result.audit.source_sha256, failed=result.audit.failure is not None,
                       claims=len(result.claims))
            run.extractions[cid] = result
            remittance = _route(run, cid, result, page, case_span)
            if remittance is None:
                continue  # review/held -> no MatchResult; grading counts it as missing
            run.remittances[cid] = remittance
            with tracing.span("match", stage="match", claim_id=cid, source_sha256=sha,
                              instructions_version=EXT) as sp:
                run.matches[cid] = match_remittance(remittance.to_plain(), run.ref)
                sp.set(status=run.matches[cid].status)
            case_span.set(status="matched")


def _route(run: _Run, cid: str, result: ExtractionResult, page: str, case_span) -> ExtractedRemittance | None:
    """The verifier routing point: only a "pass" verdict returns a remittance for matching (OD1). route_case
    opens the verify_checks span and queues a review. On a branch where the verifier is still a stub, the
    legacy extraction result is used and the verifier scores stay None, so the VERIFIER GATE fails."""
    if run.verifier_built:
        try:
            verdict, remittance = routing.route_case(cid, result, page, run.ref, (run.contexts or {}).get(cid),
                                                     run.review_queue)
        except NOT_BUILT:
            run.verifier_built = False
        except Exception as exc:  # fail closed: no verdict, no match; the case cannot count as a golden pass
            run.problems.append(f"verify failed for {cid}: {type(exc).__name__}")
            run.verify_failed.add(cid)
            case_span.set(status="review")
            return None
        else:
            run.verifications[cid] = verdict
            if remittance is None:
                case_span.set(status="review")
            return remittance
    claim = next((c for c in result.claims if c.reported_claim_id == cid), None)
    remittance = None if claim is None else claim.result.remittance
    if remittance is None:
        case_span.set(status="held")
    return remittance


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
    with tracing.span("explain", stage="explain", claim_id="*", instructions_version=EXP,
                      run_id=run.run_id) as sp:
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
    explain_completed: int | None = None
    held: dict[str, str] = field(default_factory=dict)   # claim id -> label: why it did not reach the matcher
    golden_pass: int | None = None
    false_holds: int | None = None


def _held_label(run: _Run, cid: str) -> str:
    verdict = run.verifications.get(cid)
    if verdict is not None and verdict.status == "review":
        return "held for biller review: " + ", ".join(sorted({f.rule_id for f in verdict.findings}))
    if cid in run.verify_failed:
        return "held: verify failed"
    return "held by extraction: " + _held_reason(run, cid)


def _held_reason(run: _Run, cid: str) -> str:
    result = run.extractions.get(cid)
    if result is None:
        return "not extracted"
    if result.audit.failure:
        return result.audit.failure
    claim = next((c for c in result.claims if c.reported_claim_id == cid), None)
    if claim is None:
        return "no claim with this id on the page"
    return "; ".join(claim.result.header_problems) or "held for review"


def _explain_label(failure: str, held: dict[str, str]) -> str:
    cid = failure.split(" ", 1)[0]
    if cid in held and failure.endswith(": no outcome"):
        why = ("held for biller review" if held[cid].startswith("held for biller review")
               else "verify failed" if held[cid] == "held: verify failed" else "claim held by extraction")
        return failure[: -len("no outcome")] + f"not explained: {why}"
    return failure


def score_run(run: _Run) -> _Scored:
    """The FIRST and only place the answer keys (oracle.json, expected.json) are read."""
    oracle = json.loads((EOBS / "oracle.json").read_text(encoding="utf-8"))
    key = AnswerKey.model_validate_json((GOLDEN / "expected.json").read_text(encoding="utf-8"))
    key = key.model_copy(update={"claims": {c: key.claims[c] for c in run.case_ids if c in key.claims}})
    outcomes = []
    false_holds = 0
    for cid in run.case_ids:
        expected = ModelReply.model_validate(oracle[cid]).claims[0]
        verdict = run.verifications.get(cid)
        review = verdict is not None and verdict.status == "review"
        outcomes += score_page(expected, run.extractions[cid], run.ref, held=review)  # OD2: review counts as held
        if review:  # a false hold: held although the extraction scores all right (BACKLOG section 2)
            unheld = score_page(expected, run.extractions[cid], run.ref)
            false_holds += bool(unheld) and all(o.outcome == "right" for o in unheld)
    graded = grade(run.matches, key)
    held = {cid: _held_label(run, cid) for cid in run.case_ids if cid not in run.matches}
    # grading.py says "missing from results"; for a held claim, say why (label only, same score)
    graded_diffs = [f"{d.split(' ', 1)[0]} {held[d.split(' ', 1)[0]]}"
                    if d.endswith(" missing from results") and d.split(" ", 1)[0] in held else d
                    for d in graded.differences]
    lines_ok, lines_total = metrics.line_matches(run.matches, key)
    explain = completed = None
    if run.outcomes is not None:
        explain = _stage(run, "explain", lambda: checks.score_explanations(run.outcomes, key))
        denied = {(cid, line.line_number) for cid, claim in key.claims.items()
                  for line in claim.lines if line.denial is not None}
        done = {(o.task.claim_id, o.task.line_number) for o in run.outcomes
                if o.status == "completed" and o.explanation is not None
                and o.explanation.status == "pending_approval"}
        completed = len(denied & done)
    return _Scored(fields=metrics.field_scores(outcomes), claims_matching=graded.claims_matching,
                   lines_matching=lines_ok, lines_total=lines_total, differences=graded_diffs,
                   explain=explain, explain_completed=completed, held=held,
                   golden_pass=sum(v.status == "pass" for v in run.verifications.values()) if run.verifier_built else None,
                   false_holds=false_holds if run.verifier_built else None)


def run_pipeline(mode: Mode = "fixture", *, case_ids: Sequence[str] | None = None,
                 run_dir: Path = Path("data/eobs/runs/claude-opus-5-5"), model: str = "claude-opus-5-5",
                 out_dir: Path = Path("evals/out"), explainer: Callable | None = None,
                 clients: Clients | None = None, run_id: str | None = None,
                 trace_file: Path | None = None, record_dir: Path | None = None,
                 replay_dir: Path | None = None, allow_drift: bool = False) -> RunResult:
    """Optional additions to the PLAN 3.5 signature (B is the only caller): run_id/trace_file (EM-approved);
    record_dir (live: record every call to <record_dir>/<run_id>/), replay_dir + allow_drift (mode "replay")."""
    run_id = run_id or f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{mode}"
    ref = load_reference_data()
    run = _Run(run_id=run_id, mode=mode, model=model, case_ids=_case_ids(case_ids), ref=ref,
               out=Path(out_dir) / run_id)
    run.out.mkdir(parents=True, exist_ok=True)
    run.contexts = _stage(run, "verifier contexts", lambda: verifier_context.load_claim_contexts(GOLDEN))
    run.review_queue = ReviewQueue(run.out / "review_queue.jsonl")  # biller review: a file, no write tool
    ledger, prompt_log = UsageLedger(), PromptLog()
    run_dir = _inputs(Path(run_dir))
    recording: Path | None = None
    replayer: RecordedReplayClient | None = None
    started = datetime.now(timezone.utc)
    if mode == "live":  # a live run always records (the one paid run must be replayable)
        recording = Path(record_dir if record_dir is not None else Path("evals/recordings")) / run_id
        recording.mkdir(parents=True, exist_ok=True)
        _write_manifest(recording, run_id=run_id, model=model, started=started, status="running")
    elif mode == "replay":
        if replay_dir is None:
            raise ValueError("replay mode needs replay_dir")
        recording = Path(replay_dir)
        replayer = RecordedReplayClient(recording / CALLS_FILE, allow_drift=allow_drift)  # malformed -> raises
        ineligible: list[str] = []
        if replayer.truncated:
            run.problems.append("recording truncated: last line dropped")
            ineligible.append("recording truncated")
        manifest_status = _manifest_status(recording)
        if manifest_status != "complete":
            run.problems.append(f"recording partial: manifest status {manifest_status}")
            ineligible.append("recording partial")

    def rebuild(store):
        return build_clients(mode, run_dir=run_dir, model=model, ledger=ledger, prompt_log=prompt_log,
                             store=store, ref=ref,
                             record_path=None if mode != "live" or recording is None else recording / CALLS_FILE,
                             replay=replayer)

    injected = clients is not None
    with tracing.span("eval.run", stage="eval", claim_id="*", instructions_version=EXT,
                      explainer_instructions_version=EXP, run_id=run_id, mode=mode, model=model,
                      cases=len(run.case_ids)) as root:
        # injected inners are wrapped like every other client: redacted, metered, logged for the scan
        if injected and mode == "live":  # injected live inners are recorded too
            clients = Clients(extract=RecordingClient(clients.extract, recording / CALLS_FILE),
                              explain=RecordingClient(clients.explain, recording / CALLS_FILE))
        active = (Clients(extract=wrap(clients.extract, prompt_log, ledger),
                          explain=wrap(clients.explain, prompt_log, ledger)) if injected else rebuild(None))
        _extract_and_match(run, active)
        run.outcomes = _stage(run, "explain", lambda: _explain(run, active, explainer, injected, rebuild))
        scored = score_run(run)
        verifier_scores = _stage(run, "verifier eval", lambda: verifier_eval.run_verifier_eval(ref, contexts=run.contexts))
        if verifier_scores is not None:
            run.problems.extend(f"verifier case {f}" for f in verifier_scores.failures)
        runaway = None
        if run.store is not None:
            runaway = _stage(run, "runaway", lambda: runaway_eval.run_runaway_cases(run.store, ref, RUNAWAY_CASES))

        if replayer is not None:  # every replay problem is a finding, before findings.md is written
            run.problems.extend(f"replay drift: {d}" for d in replayer.drifts)
            run.problems.extend(f"replay missing: {m}" for m in replayer.missing)

        # #8 cases first: they do not read run files, and their failures belong in the final findings.
        cases = _stage(run, "phi scan", lambda: importlib.import_module("remitwatch.phi_eval").run_phi_cases())
        if cases is not None:
            run.problems.extend(f"phi case: {f}" for f in cases.failures)

        # Final free text, built once and written once; only then scanned. findings.md == latest.md's findings.
        differences = scored.differences + run.problems
        if scored.explain is not None:
            differences += [f"explain: {_explain_label(f, scored.held)}" for f in scored.explain.failures]
        if runaway is not None:
            differences += [f"runaway: {f}" for f in runaway.failures]
        findings_md = run.out / "findings.md"
        findings_md.write_text(report.render_findings(differences, scored.fields.wrong_values), encoding="utf-8")
        hits = None
        if cases is not None:
            before = len(run.problems)
            # every file this run wrote (findings.md, proposals.jsonl) + every outbound prompt; the trace is
            # scanned by finalize_run once it is complete
            hits = _stage(run, "phi scan", lambda: phi_scan.scan_run(
                [p for p in sorted(run.out.iterdir()) if p.is_file()], prompt_log.texts()))
            if len(run.problems) > before:  # the scanner itself failed: record it (nothing to rescan with)
                differences += run.problems[before:]
                findings_md.write_text(report.render_findings(differences, scored.fields.wrong_values),
                                       encoding="utf-8")
        if cases is None or hits is None:
            phi_leaks = phi_failed = None
        else:
            phi_leaks = len(hits) + int(cases.leaks)
            phi_failed = int(cases.total) - int(cases.passed)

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
            phi_cases_failed=phi_failed,
            replay_drift=len(replayer.drifts) if replayer is not None else None,
            replay_missing=len(replayer.missing) if replayer is not None else None,
            replay_allow_drift=bool(replayer is not None and allow_drift),
            replay_ineligible=ineligible if replayer is not None else [],
            explain_completed=scored.explain_completed,
            verifier_golden_pass=scored.golden_pass,
            verifier_golden_total=n if scored.golden_pass is not None else None,
            verifier_new_false_holds=scored.false_holds,
            verifier_eval=verifier_scores,
            runaway_pass=(runaway.passed / runaway.total if runaway.total else 0.0) if runaway is not None else None,
            runaway_passed=runaway.passed if runaway is not None else None,
            runaway_total=runaway.total if runaway is not None else None,
        )
        # Fixture mode bills nothing: replay reports 0 tokens, and the scripted explainer's token counts are
        # estimates that drive its budgets, not usage anyone pays for. Tokens are still recorded in `usage`.
        # Replay bills nothing either (recorded responses, no call leaves the process).
        cost = Decimal(0) if mode in ("fixture", "replay") else ledger.cost_usd(load_prices())
        notes = [n for n, on in (("replayed", mode == "fixture"), ("price_unsourced", cost is None),
                                 (f"recorded to {recording}", mode == "live" and recording is not None),
                                 (f"replay of {recording}", mode == "replay"),
                                 ("allow_drift", mode == "replay" and allow_drift)) if on]
        result = RunResult(
            run_id=run_id, mode=mode, model=model, cases=n, scores=scores, cost_usd=cost,
            usage={k: v for k, v in ledger.totals().items()}, differences=differences,
            wrong_values=f.wrong_values, agent_outcomes=run.outcomes or [], trace_file=trace_file,
            gate=GateResult(passed=False, reasons=["not evaluated"]), notes="; ".join(notes),
            recording=recording, reviews=_reviews(run),
        )
        result = _gated(result)
        root.set(gate="PASS" if result.gate.passed else "FAIL",
                 verifier_gate="PASS" if result.verifier_gate.passed else "FAIL")
    if mode == "live" and recording is not None:
        totals = ledger.totals().values()
        _write_manifest(recording, run_id=run_id, model=model, started=started, status="complete",
                        finished=datetime.now(timezone.utc),
                        calls=sum(1 for line in (recording / CALLS_FILE).read_text(encoding="utf-8").splitlines()
                                  if line.strip()) if (recording / CALLS_FILE).exists() else 0,
                        input_tokens=sum(u.input_tokens for u in totals),
                        output_tokens=sum(u.output_tokens for u in totals), cost=cost)
    return result


def _reviews(run: _Run) -> list[str]:
    """V6-AC9: claim id, rule ids and field paths of each review. No found/expected/span text."""
    out = []
    for cid in run.case_ids:
        verdict = run.verifications.get(cid)
        if verdict is not None and verdict.status == "review":
            ids = ", ".join(sorted({f.rule_id for f in verdict.findings}))
            fields = ", ".join(sorted({report.safe_field(f.field) for f in verdict.findings}))
            out.append(f"{cid}: {ids} ({fields})")
    return out


def _gated(result: RunResult) -> RunResult:
    """Evaluate GATE 1 first (the VERIFIER GATE requires it), then the VERIFIER GATE."""
    result = result.model_copy(update={"gate": gate.evaluate(result)})
    return result.model_copy(update={"verifier_gate": gate.evaluate_verifier(result)})


def _manifest_status(recording: Path) -> str:
    try:
        return str(json.loads((recording / "manifest.json").read_text(encoding="utf-8")).get("status"))
    except (OSError, ValueError, AttributeError):
        return "missing"


def _write_manifest(recording: Path, *, run_id: str, model: str, started: datetime, status: str,
                    finished: datetime | None = None, calls: int = 0, input_tokens: int = 0,
                    output_tokens: int = 0, cost: Decimal | None = None) -> None:
    manifest = {
        "run_id": run_id, "git_sha": history._git("rev-parse", "--short", "HEAD") or "unknown",
        "model": model, "instructions_version": EXT, "explainer_instructions_version": EXP,
        "started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished_utc": None if finished is None else finished.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": status, "calls": calls, "input_tokens": input_tokens, "output_tokens": output_tokens,
        "cost_usd": None if cost is None else f"{cost:.4f}", "calls_file": CALLS_FILE,
    }
    (recording / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _with_phi(result: RunResult, phi_leaks: int) -> RunResult:
    scores = result.scores.model_copy(update={"phi_leaks": phi_leaks})
    return _gated(result.model_copy(update={"scores": scores}))


def _scan_error(result: RunResult, error: str) -> RunResult:
    scores = result.scores.model_copy(update={"phi_scan_error": error})
    updated = result.model_copy(update={"scores": scores,
                                        "differences": [*result.differences, f"final phi scan failed: {error}"]})
    return _gated(updated)


def finalize_run(result: RunResult, *, latest_path: Path, history_path: Path) -> RunResult:
    """Last step of a run, after tracing is shut down (the trace is final).

    Renders latest.md and the new history row in memory, scans them with the finished trace, and writes
    exactly the text it scanned. A hit raises phi_leaks (so the gate fails) and the texts are rendered and
    scanned again until the count is stable; PHI never comes from the numeric lines, so that takes at most
    one extra pass. If the stage did not run (phi_leaks None) the gate already fails; the files are written
    and the final scan is still attempted. latest.md fails closed BEFORE it is written: if the scan flags the
    rendered report itself, or cannot run, only the code-built gate lines are written (report.withheld_latest_md)."""
    base = result.scores.phi_leaks
    trace = result.trace_file
    current, row, extra = result, history.build_row(result), 0
    hits_in_latest: list = []
    withheld: str | None = None
    for _ in range(4):
        latest_text = report.render_latest_md(current)
        row = history.rescore_row(row, current)
        history_text, add = history.pending_text(history_path, row)
        paths = [Path(trace)] if trace is not None and Path(trace).exists() else []
        if result.recording is not None and Path(result.recording).is_dir():  # calls.jsonl + manifest.json
            paths += [p for p in sorted(Path(result.recording).iterdir()) if p.is_file()]
        try:
            hits = phi_scan.scan_run(paths, [latest_text, history_text])
            hits_in_latest = [h for h in hits if getattr(h, "source", None) == "text[0]"]
        except Exception as exc:
            withheld = f"final phi scan failed: {type(exc).__name__}"
            if base is None:  # the stage never ran: the gate already fails with "phi scan not run"
                break
            # Fail closed: the written files could not be checked, so the run cannot PASS, and the
            # files say so. (Nothing is re-scanned: the scanner is what failed.)
            current = _scan_error(current, f"{type(exc).__name__}")
            latest_text = report.render_latest_md(current)
            row = history.rescore_row(row, current)
            history_text, add = history.pending_text(history_path, row)
            break
        if base is None or len(hits) == extra:
            break
        extra = len(hits)
        current = _with_phi(result, base + extra)
    if withheld is None and hits_in_latest:
        kinds = ", ".join(sorted({str(getattr(h, "kind", "phi")) for h in hits_in_latest}))
        withheld = f"the final PHI scan flagged it ({kinds})"
    if withheld is not None:  # fail closed BEFORE the write: unchecked or leaking text never reaches the file
        latest_text = report.withheld_latest_md(current, withheld)
    latest_path = Path(latest_path)
    latest_path.parent.mkdir(parents=True, exist_ok=True)
    latest_path.write_text(latest_text, encoding="utf-8")
    history.write_pending(history_path, add)
    return current
