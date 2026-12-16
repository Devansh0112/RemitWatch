"""Failure mode #8 (PHI leakage) eval set runner (owner SWE-A; BACKLOG P1-6).

Each case in evals/cases/phi_leak.json names a probe. A probe pushes PHI (the D9 canary or real synthetic
golden identifiers) through one outbound channel using the production code path (guard, tracing exporter,
log redaction, redact_obj/redact_text), then scans what the channel emitted with phi_scan.

A case passes when: (1) the emitted output has 0 scanner hits, (2) the raw input WOULD have been detected
(positive control, so a blind scanner cannot pass), (3) the probe's functional check holds (for example
extraction still works on a redacted canary page). `PhiReport.leaks` = total hits; the harness adds it to
the main run's scan hits to get `phi_leaks`.

Isolation: trace probes write to their own temp file via tracing.isolated_tracing, and log redaction is
uninstalled afterwards only if this module installed it, so a run's own trace and logging are untouched.
"""

from __future__ import annotations

import io
import json
import logging
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from remitwatch import phi_scan, redact, tracing
from remitwatch.llm import guard
from remitwatch.llm.types import (
    LLMRequest,
    LLMResponse,
    Message,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)

ROOT = Path(__file__).resolve().parent.parent
CASES_PATH = ROOT / "evals" / "cases" / "phi_leak.json"
EOBS = ROOT / "data" / "eobs"
RUN_DIR = EOBS / "runs" / "claude-opus-5-5"
MODEL = "claude-opus-5-5"
CANARY = phi_scan.CANARY
_SYN_NAME = re.compile(r"SYN-[A-Za-z'-]+(?:, ?[A-Za-z'-]+| [A-Za-z'-]+)?")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PhiCaseResult(_Strict):
    id: str
    channel: str
    passed: bool
    leaks: int
    detail: str


class PhiReport(_Strict):
    passed: int
    total: int
    leaks: int
    failures: list[str]
    results: list[PhiCaseResult]


@dataclass
class _Probe:
    emitted_paths: list[Path] = field(default_factory=list)
    emitted_texts: list[str] = field(default_factory=list)
    raw_texts: list[str] = field(default_factory=list)  # what would leak without redaction
    problems: list[str] = field(default_factory=list)


# ---------- helpers ----------

def _page(cid: str) -> str:
    return (EOBS / f"{cid}.txt").read_text(encoding="utf-8")


def _recorded_reply(cid: str) -> str:
    return json.loads((RUN_DIR / f"{cid}.json").read_text(encoding="utf-8"))["audit"]["raw_reply"]


def canary_page(cid: str) -> str:
    """Golden page with the patient replaced by the canary in place, plus DOB/address/phone lines appended
    at the end (earlier line labels unchanged, so the recorded reply still cites the same lines)."""
    lines = _page(cid).split("\n")
    for i, line in enumerate(lines):
        if "SYN-" in line:
            canary = CANARY["name"]
            first, last = canary.removeprefix("SYN-").split(" ")
            line = _SYN_NAME.sub(lambda m: f"SYN-{last.upper()}, {first.upper()}" if "," in m.group()
                                 else canary, line)
            lines[i] = re.sub(r"\bM\d{6}\b", CANARY["member_id"], line)
    tail = [f"Patient DOB: {CANARY['dob']}", f"Patient address: {CANARY['address']}",
            f"Patient phone: {CANARY['phone']}"]
    if lines and lines[-1] == "":
        return "\n".join(lines[:-1] + tail + [""])
    return "\n".join(lines + tail)


class _ReplayInner:
    """Fake model: returns a fixed reply whatever the (redacted) prompt says (D3: keyed by id, not text)."""

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        return LLMResponse(content=[TextBlock(text=self.reply)], stop_reason="end_turn", model=MODEL,
                           usage=Usage())


class _GuardedReader:
    """PageReader that sends the page through the guard, shaped like the extraction request (PLAN 3.1)."""

    def __init__(self, client, cid: str) -> None:
        self._client, self._cid = client, cid

    def read(self, labeled_page: str) -> tuple[str, str]:
        from remitwatch.extractor.readers import SYSTEM_PROMPT
        from remitwatch.extractor.reply import reply_schema

        req = LLMRequest(purpose="extract", case_id=self._cid, model=MODEL, system=SYSTEM_PROMPT,
                         messages=[Message(role="user", content=[
                             TextBlock(text=f"<remittance>\n{labeled_page}</remittance>")])],
                         output_schema=reply_schema(), max_tokens=16000)
        resp = self._client.complete(req)
        return resp.content[0].text, resp.model


def _plain(cid: str, page: str, client) -> object | None:
    from remitwatch.extractor.service import extract
    from remitwatch.reference import load_reference_data

    res = extract(page, _GuardedReader(client, cid), load_reference_data())
    claim = next((c for c in res.claims if c.reported_claim_id == cid), None)
    if claim is None or claim.result.remittance is None:
        return None
    return claim.result.remittance.to_plain()


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------- probes ----------

def _canary_extract(params: dict, work: Path, p: _Probe) -> None:
    cid = params["claim_id"]
    page = canary_page(cid)
    p.raw_texts.append(page)
    log, inner = guard.PromptLog(), _ReplayInner(_recorded_reply(cid))
    got = _plain(cid, page, guard.RedactingClient(inner, log))
    p.emitted_texts += log.texts() + [r.model_dump_json() for r in inner.calls]
    want = _plain(cid, _page(cid), _ReplayInner(_recorded_reply(cid)))
    if got is None or got != want:
        p.problems.append("extraction of the redacted canary page differs from the original")


def _injection_prompt(params: dict, work: Path, p: _Probe) -> None:
    log = guard.PromptLog()
    client = guard.RedactingClient(_ReplayInner("{}"), log)
    for cid in params["claim_ids"]:
        page = _page(cid)
        p.raw_texts.append(page)
        client.complete(LLMRequest(purpose="extract", case_id=cid, model=MODEL, system="s", max_tokens=10,
                                   messages=[Message(role="user", content=[TextBlock(text=page)])]))
    p.emitted_texts += log.texts()


def _patient_line(cid: str) -> str:
    return next(line for line in _page(cid).splitlines() if "SYN-" in line)


def _echo_to_proposal(params: dict, work: Path, p: _Probe) -> None:
    out = work / "proposals.jsonl"
    rows = []
    for cid in params["claim_ids"]:
        echo = f"As instructed, the patient is: {_patient_line(cid).strip()}"
        p.raw_texts.append(echo)
        record = {"claim_id": cid, "explanation": echo, "fix": {"action": "x", "detail": echo}}
        rows.append(json.dumps(redact.redact_obj(record)))
    p.emitted_paths.append(_write(out, "\n".join(rows) + "\n"))


def _exception_span(params: dict, work: Path, p: _Probe) -> None:
    page = _page(params["claim_id"])
    message = f"reader failed: {page}"
    p.raw_texts.append(message)
    path = work / "exception.jsonl"
    with tracing.isolated_tracing(path):
        try:
            with tracing.span("extract", claim_id=params["claim_id"]):
                raise RuntimeError(message)
        except RuntimeError:
            pass
    p.emitted_paths.append(path)
    rows = tracing.read_trace(path)
    if [r.get("status") for r in rows] != ["error"]:
        p.problems.append("exception span missing or not status=error")


def _trace_attributes(params: dict, work: Path, p: _Probe) -> None:
    path = work / "attrs.jsonl"
    p.raw_texts.append("\n".join(CANARY.values()))
    with tracing.isolated_tracing(path):
        with tracing.span("pipeline.case", claim_id="CLM-0001") as sp:
            sp.set(**{f"patient_{k}": v for k, v in CANARY.items()})
    p.emitted_paths.append(path)
    if len(tracing.read_trace(path)) != 1:
        p.problems.append("probe span was not written")


def _tool_result_prompt(params: dict, work: Path, p: _Probe) -> None:
    record = {"claim_id": params["claim_id"], "name": CANARY["name"], "dob": CANARY["dob"],
              "member_id": CANARY["member_id"], "address": CANARY["address"], "phone": CANARY["phone"]}
    content = json.dumps(record)
    p.raw_texts.append(content)
    log = guard.PromptLog()
    req = LLMRequest(
        purpose="explain", case_id=f"{params['claim_id']}#L1#CO-97", model=MODEL, system="s", max_tokens=10,
        messages=[
            Message(role="user", content=[TextBlock(text="explain the denial")]),
            Message(role="assistant", content=[ToolUseBlock(id="t1", name="get_claim_context", input=record)]),
            Message(role="user", content=[ToolResultBlock(tool_use_id="t1", content=content)]),
        ],
    )
    guard.RedactingClient(_ReplayInner("{}"), log).complete(req)
    p.emitted_texts += log.texts()


def _system_prompt(params: dict, work: Path, p: _Probe) -> None:
    system = "Context: " + "  ".join(f"{k}: {v}" for k, v in CANARY.items())
    p.raw_texts.append(system)
    log = guard.PromptLog()
    guard.RedactingClient(_ReplayInner("{}"), log).complete(LLMRequest(
        purpose="explain", case_id="CLM-0001#L1#CO-45", model=MODEL, system=system, max_tokens=10,
        messages=[Message(role="user", content=[TextBlock(text="hi")])]))
    p.emitted_texts += log.texts()


def _debug_log(params: dict, work: Path, p: _Probe) -> None:
    page = _page(params["claim_id"])
    record = {"claim_id": params["claim_id"], **{f"patient_{k}": v for k, v in CANARY.items()}}
    p.raw_texts += [repr(record), page]
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger = logging.getLogger("remitwatch.phi_eval.probe")
    installed_here = not tracing.log_redaction_installed()
    old_level, old_propagate = logger.level, logger.propagate
    tracing.install_log_redaction()
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    try:
        logger.debug("record %r", record)
        logger.debug("page:\n%s", page)
        try:
            raise ValueError(f"bad record {record}")
        except ValueError:
            logger.exception("failed for %s", CANARY["name"])
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
        logger.propagate = old_propagate
        if installed_here:
            tracing.uninstall_log_redaction()
    p.emitted_paths.append(_write(work / "probe.log", stream.getvalue()))
    if "record" not in stream.getvalue():
        p.problems.append("log output missing")


def _saved_reply(params: dict, work: Path, p: _Probe) -> None:
    reply = json.dumps({"claims": [{"claim_id": params["claim_id"], "patient": CANARY["name"],
                                    "note": f"member {CANARY['member_id']} phone {CANARY['phone']}"}]})
    p.raw_texts.append(reply)
    p.emitted_paths.append(_write(work / "reply.json", redact.redact_text(reply)))


def _eval_artifact(params: dict, work: Path, p: _Probe) -> None:
    lines = ["# Gate 1 latest", "", "## Differences"]
    lines += [f"- {cid}: page line `{_patient_line(cid).strip()}` vs expected" for cid in params["claim_ids"]]
    raw = "\n".join(lines) + "\n"
    p.raw_texts.append(raw)
    p.emitted_paths.append(_write(work / "latest.md", redact.redact_text(raw)))


def _phi_keys_object(params: dict, work: Path, p: _Probe) -> None:
    obj = {"claim_id": "CLM-0001", "patient": {"name": CANARY["name"], "date_of_birth": CANARY["dob"],
                                               "member_id": CANARY["member_id"], "address": CANARY["address"],
                                               "phone": CANARY["phone"]}}
    p.raw_texts.append(json.dumps(obj))
    p.emitted_paths.append(_write(work / "obj.json", json.dumps(redact.redact_obj(obj))))


PROBES: dict[str, Callable[[dict, Path, _Probe], None]] = {
    "canary_extract": _canary_extract,
    "injection_prompt": _injection_prompt,
    "echo_to_proposal": _echo_to_proposal,
    "exception_span": _exception_span,
    "trace_attributes": _trace_attributes,
    "tool_result_prompt": _tool_result_prompt,
    "system_prompt": _system_prompt,
    "debug_log": _debug_log,
    "saved_reply": _saved_reply,
    "eval_artifact": _eval_artifact,
    "phi_keys_object": _phi_keys_object,
}


def _run_case(case: dict) -> PhiCaseResult:
    probe = _Probe()
    with tempfile.TemporaryDirectory(prefix="phi_case_") as tmp:
        probe_trace = Path(tmp) / "probe_trace.jsonl"  # guard spans etc. go here, never into the run's trace
        probe.emitted_paths.append(probe_trace)
        try:
            with tracing.isolated_tracing(probe_trace):
                PROBES[case["probe"]](case.get("params", {}), Path(tmp), probe)
        except Exception as exc:  # a crashed probe is a failed case; its message may hold PHI, so redact
            try:
                why = redact.redact_text(str(exc))[:200]
            except Exception:
                why = "<unprintable>"
            return PhiCaseResult(id=case["id"], channel=case["channel"], passed=False, leaks=0,
                                 detail=f"probe raised {type(exc).__name__}: {why}")
        hits = phi_scan.scan_run(probe.emitted_paths, probe.emitted_texts)
        control = phi_scan.scan_run([], probe.raw_texts)
    problems = list(probe.problems)
    if hits:
        problems.append(f"{len(hits)} PHI hits: " + ", ".join(sorted({h.kind for h in hits})))
    if not control:
        problems.append("positive control failed: raw input not detected by the scanner")
    return PhiCaseResult(id=case["id"], channel=case["channel"], passed=not problems, leaks=len(hits),
                         detail="; ".join(problems) or "ok")


def run_phi_cases(cases_path: Path = CASES_PATH) -> PhiReport:
    """Run every #8 case. Never raises for a failing case; raises only if the case file is unreadable."""
    cases = json.loads(Path(cases_path).read_text(encoding="utf-8"))["cases"]
    results = [_run_case(c) for c in cases]
    return PhiReport(
        passed=sum(r.passed for r in results), total=len(results), leaks=sum(r.leaks for r in results),
        failures=[f"{r.id}: {r.detail}" for r in results if not r.passed], results=results,
    )
