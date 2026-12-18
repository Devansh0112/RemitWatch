"""Record a live run (fake SDK, never the network) and replay it at $0 (record/replay feature)."""

import csv
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from remitwatch.agent.models import AgentOutcome, Citation, DenialExplanation, DenialTask, ProposedFix
from remitwatch.evalrun import pipeline
from remitwatch.evalrun.pipeline import finalize_run, run_pipeline
from remitwatch.llm import live
from remitwatch.llm.replay import RecordingClient, request_sha256
from remitwatch.llm.types import LLMError, LLMRequest, Message, TextBlock, ToolResultBlock, ToolSpec, ToolUseBlock
from tests.eval_fixtures import install_stage_fakes

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "data" / "eobs" / "runs" / "claude-opus-5-5"
REAL_ANTHROPIC_CLIENT = live.AnthropicClient
MARKER = "SYN-Recordcanary"


class Crash(BaseException):
    """Stands in for the process dying mid-run."""


class FakeLiveSDK:
    """Fake anthropic client: extraction returns the saved Opus reply; explain plays 3 turns with thinking."""

    def __init__(self, crash_after=None, phi_in_final=False):
        self.calls = 0
        self.crash_after, self.phi_in_final = crash_after, phi_in_final
        self.replies = {p.stem: json.loads(p.read_text())["audit"]["raw_reply"] for p in RUN.glob("CLM-*.json")}
        self.beta = SimpleNamespace(messages=self)
        self.messages = self

    def create(self, **kw):
        self.calls += 1
        if self.crash_after is not None and self.calls > self.crash_after:
            raise Crash()
        think = SimpleNamespace(type="thinking", thinking="", signature=f"sig{self.calls:04d}AAAAAAAAAAAAAAAA")
        usage = SimpleNamespace(input_tokens=100, output_tokens=50)
        if "tools" not in kw:  # extraction
            cid = re.search(r"CLM-\d{4}", kw["messages"][0]["content"]).group(0)
            blocks = [think, SimpleNamespace(type="text", text=self.replies[cid])]
            return SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5", content=blocks, usage=usage)
        turn = sum(1 for m in kw["messages"] if m["role"] == "assistant")
        if turn < 2:
            name = "get_claim_context" if turn == 0 else "lookup_reason_code"
            tool = SimpleNamespace(type="tool_use", id=f"tu{turn}", name=name, input={"q": turn})
            return SimpleNamespace(stop_reason="tool_use", model="claude-opus-5-5", content=[think, tool], usage=usage)
        text = "Denied." + (f" Patient {MARKER} called." if self.phi_in_final else "")
        return SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5",
                               content=[SimpleNamespace(type="redacted_thinking", data="ZZZZopaqueZZZZZZZZZZ"),
                                        SimpleNamespace(type="text", text=text)], usage=usage)


def multi_turn_explainer(matches, *, client, store, ref, model, proposals, run_id, **kw):
    """A tiny stand-in for the explain loop: 3 model turns per matcher denial through the real client stack."""
    out = []
    for cid in sorted(matches):
        for line in matches[cid].lines:
            for d in line.denials:
                task = DenialTask(claim_id=cid, line_number=line.line_number, group_code=d.group_code, carc=d.carc,
                                  rarcs=list(line.remarks), category=d.category)
                msgs = [Message(role="user", content=[TextBlock(text=f"Explain {cid} line {line.line_number}")])]
                status, exp = "model_error", None
                for step in range(3):
                    req = LLMRequest(purpose="explain", case_id=f"{cid}#L{line.line_number}#{d.group_code}-{d.carc}",
                                     model=model, system="sys", messages=msgs, step=step, max_tokens=4096,
                                     tools=[ToolSpec(name="get_claim_context", description="d", input_schema={})])
                    try:
                        resp = client.complete(req)
                    except LLMError:
                        break
                    uses = [b for b in resp.content if isinstance(b, ToolUseBlock)]
                    if uses:
                        msgs = [*msgs, Message(role="assistant", content=resp.content),
                                Message(role="user", content=[ToolResultBlock(tool_use_id=uses[0].id, content="{}")])]
                        continue
                    status = "completed"
                    exp = DenialExplanation(
                        claim_id=cid, line_number=line.line_number, group_code=d.group_code, carc=d.carc,
                        rarcs=list(line.remarks), category=d.category, explanation="x",
                        citations=[Citation(source="reference_table", ref=f"carc:{d.carc}", quote="q")],
                        fix=ProposedFix(action="retro_auth_or_appeal", detail="d"), idempotency_key="a" * 64,
                        agent_run_id=run_id, steps_used=3, tokens_used=0)
                out.append(AgentOutcome(task=task, status=status, terminated_by="t", model_calls=step + 1,
                                        tool_calls=0, tokens_used=0, explanation=exp))
    return out


def _fake_live(monkeypatch, sdk):
    monkeypatch.setattr(live, "AnthropicClient", lambda *a: REAL_ANTHROPIC_CLIENT(sdk))


def _record(tmp_path, monkeypatch, sdk=None, **kw):
    seen = install_stage_fakes(monkeypatch)
    _fake_live(monkeypatch, sdk or FakeLiveSDK(**kw))
    r = run_pipeline("live", out_dir=tmp_path / "o", explainer=multi_turn_explainer, run_id="REC",
                     record_dir=tmp_path / "rec")
    return r, seen


def _no_live(monkeypatch):
    def refuse(*a):
        raise AssertionError("replay must never build a live client")

    monkeypatch.setattr(live, "AnthropicClient", refuse)


def test_recording_client_writes_one_line_per_call(tmp_path):
    from tests.eval_fixtures import FakeClient

    path = tmp_path / "calls.jsonl"
    rc = RecordingClient(FakeClient(text="hi", model="m"), path)
    req = LLMRequest(purpose="extract", case_id="CLM-0001", model="m", system="s", max_tokens=1,
                     messages=[Message(role="user", content=[TextBlock(text="p")])])
    rc.complete(req)
    with pytest.raises(LLMError):
        RecordingClient(FakeClient(error=LLMError("boom")), path).complete(req)
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    assert len(rows) == 2
    assert rows[0]["purpose"] == "extract" and rows[0]["case_id"] == "CLM-0001" and rows[0]["step"] == 0
    assert rows[0]["request"] == json.loads(req.model_dump_json()) and rows[0]["request_sha256"] == request_sha256(req)
    assert rows[0]["response"]["content"] == [{"type": "text", "text": "hi"}] and rows[0]["error"] is None
    assert rows[1]["response"] is None and "boom" in rows[1]["error"]


def test_record_live_then_replay_identical(tmp_path, monkeypatch):
    live_r, _ = _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    rows = [json.loads(l) for l in (rec / "calls.jsonl").read_text().splitlines()]
    assert sum(r["purpose"] == "extract" for r in rows) == 50 and sum(r["purpose"] == "explain" for r in rows) == 27
    blocks = [b["type"] for r in rows for b in r["response"]["content"]]
    assert {"thinking", "redacted_thinking", "tool_use", "text"} <= set(blocks)
    # thinking blocks from turn 1 are sent back unchanged in turn 2's recorded request
    turn2 = next(r for r in rows if r["purpose"] == "explain" and r["step"] == 1)
    assert turn2["request"]["messages"][1]["content"][0]["type"] == "thinking"
    manifest = json.loads((rec / "manifest.json").read_text())
    assert manifest["status"] == "complete" and manifest["calls"] == 77 and manifest["run_id"] == "REC"
    assert manifest["input_tokens"] == 7700 and manifest["output_tokens"] == 3850
    assert manifest["instructions_version"] == "2026-12-15.1" and manifest["explainer_instructions_version"] == "2026-12-15.e1"
    assert live_r.recording == rec and live_r.gate.passed is True

    _no_live(monkeypatch)
    rep = run_pipeline("replay", out_dir=tmp_path / "o2", explainer=multi_turn_explainer, replay_dir=rec)
    same = lambda sc: sc.model_dump(exclude={"replay_drift", "replay_missing", "replay_allow_drift"})  # noqa: E731
    assert rep.mode == "replay" and same(rep.scores) == same(live_r.scores) and rep.gate == live_r.gate
    assert (rep.scores.replay_drift, rep.scores.replay_missing) == (0, 0)
    assert rep.cost_usd == 0 and live_r.cost_usd > 0
    assert f"replay of {rec}" in rep.notes and f"recorded to {rec}" in live_r.notes


def test_replay_drift_fails_closed_unless_allowed(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    lines = (rec / "calls.jsonl").read_text().splitlines()
    i = next(n for n, l in enumerate(lines) if '"case_id": "CLM-0003"' in l or '"case_id":"CLM-0003"' in l)
    row = json.loads(lines[i]); row["request_sha256"] = "0" * 64; lines[i] = json.dumps(row)
    (rec / "calls.jsonl").write_text("\n".join(lines) + "\n")
    _no_live(monkeypatch)
    r = run_pipeline("replay", out_dir=tmp_path / "o2", explainer=multi_turn_explainer, replay_dir=rec)
    assert r.scores.replay_drift == 1 and "replay drift 1" in r.gate.reasons and r.gate.passed is False
    assert "replay drift: extract CLM-0003 step 0" in r.differences
    r2 = run_pipeline("replay", out_dir=tmp_path / "o3", explainer=multi_turn_explainer, replay_dir=rec,
                      allow_drift=True)
    assert r2.scores.replay_drift == 1 and r2.gate.passed is False
    assert "not gate-eligible (--allow-drift)" in r2.gate.reasons and "replay drift 1" not in r2.gate.reasons
    assert r2.scores.field_right == 584  # the drifted call was replayed anyway


def test_replay_missing_call_is_a_case_error(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    lines = [l for l in (rec / "calls.jsonl").read_text().splitlines() if '"CLM-0005"' not in l]
    (rec / "calls.jsonl").write_text("\n".join(lines) + "\n")
    _no_live(monkeypatch)
    r = run_pipeline("replay", out_dir=tmp_path / "o2", explainer=multi_turn_explainer, replay_dir=rec)
    assert r.scores.replay_missing == 1 and "replay missing 1" in r.gate.reasons
    assert "replay missing: extract CLM-0005 step 0" in r.differences
    assert r.scores.claims_matching == 49  # CLM-0005 failed as a case; the run went on


def test_crash_mid_run_keeps_partial_recording(tmp_path, monkeypatch):
    with pytest.raises(Crash):
        _record(tmp_path, monkeypatch, crash_after=7)
    rec = tmp_path / "rec" / "REC"
    rows = [json.loads(l) for l in (rec / "calls.jsonl").read_text().splitlines()]
    assert len(rows) == 7 and all(r["response"] for r in rows)
    assert json.loads((rec / "manifest.json").read_text())["status"] == "running"


def test_phi_in_recording_fails_gate(tmp_path, monkeypatch):
    from remitwatch import phi_scan

    r, seen = _record(tmp_path, monkeypatch, phi_in_final=True)

    def scan(paths, texts):  # stands in for SWE-A's scanner: flags the planted name in any scanned file
        files = [p for p in paths if Path(p).is_file()]
        return [p for p in files if MARKER in Path(p).read_text()] + [t for t in texts if MARKER in t]

    monkeypatch.setattr(phi_scan, "scan_run", scan)
    final = finalize_run(r, latest_path=tmp_path / "latest.md", history_path=tmp_path / "h.csv")
    assert MARKER in (tmp_path / "rec" / "REC" / "calls.jsonl").read_text()  # stored byte-exact, not redacted
    assert final.scores.phi_leaks >= 1 and final.gate.passed is False


def test_history_mode_and_recording_path(tmp_path, monkeypatch):
    r, _ = _record(tmp_path, monkeypatch)
    finalize_run(r, latest_path=tmp_path / "latest.md", history_path=tmp_path / "h.csv")
    with open(tmp_path / "h.csv", newline="") as f:
        row = list(csv.DictReader(f))[0]  # notes is no longer the last column (OD5)
    assert row["mode"] == "live" and f"recorded to {tmp_path / 'rec' / 'REC'}" in row["notes"]


_REPLAY_CHILD = """
import runpy, socket, sys
attempts = []
def guard(self, *a, **k):
    attempts.append(a)
    raise OSError("network disabled")
socket.socket.connect = guard
socket.socket.connect_ex = guard
sys.argv = [{script!r}, '--replay', {rec!r}, '--history', {hist!r}, '--out', {out!r}, '--trace', {trace!r}]
code = 0
try:
    runpy.run_path({script!r}, run_name='__main__')
except SystemExit as e:
    code = e.code
assert 'anthropic' not in sys.modules, 'anthropic imported'
assert not attempts, 'socket used'
print('CHILD-OK')
sys.exit(code)
"""


def test_replay_cli_never_imports_anthropic_or_opens_a_socket(tmp_path, monkeypatch):
    import os

    _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    code = _REPLAY_CHILD.format(script=str(ROOT / "scripts" / "run_eval.py"), rec=str(rec),
                                hist=str(tmp_path / "h.csv"), out=str(tmp_path / "o2"), trace=str(tmp_path / "t.jsonl"))
    env = {k: v for k, v in os.environ.items() if k not in ("EVAL_LIVE_APPROVED", "ANTHROPIC_API_KEY")}
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, timeout=120)
    assert "CHILD-OK" in out.stdout, out.stdout + out.stderr
    assert "mode: replay" in out.stdout and out.returncode in (0, 1)


def _truncate_last_line(rec: Path, keep: int = 40):
    text = (rec / "calls.jsonl").read_text()
    lines = text.splitlines()
    lines[-1] = lines[-1][:keep]  # killed mid-write: no closing brace, no newline
    (rec / "calls.jsonl").write_text("\n".join(lines))
    return lines[-2]


def test_truncated_final_line_is_dropped_and_not_gate_eligible(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    _truncate_last_line(rec)
    _no_live(monkeypatch)
    r = run_pipeline("replay", out_dir=tmp_path / "o2", explainer=multi_turn_explainer, replay_dir=rec)
    assert "recording truncated: last line dropped" in r.differences
    assert "not gate-eligible (recording truncated)" in r.gate.reasons and r.gate.passed is False
    assert r.scores.field_right == 584  # everything before the cut still replays


def test_malformed_line_elsewhere_fails_closed(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    lines = (rec / "calls.jsonl").read_text().splitlines()
    lines[3] = lines[3][:30]
    (rec / "calls.jsonl").write_text("\n".join(lines) + "\n")
    _no_live(monkeypatch)
    with pytest.raises(ValueError, match="line 4"):
        run_pipeline("replay", out_dir=tmp_path / "o2", explainer=multi_turn_explainer, replay_dir=rec)


def test_running_manifest_replays_but_is_partial(tmp_path, monkeypatch):
    _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    m = json.loads((rec / "manifest.json").read_text()); m["status"] = "running"
    (rec / "manifest.json").write_text(json.dumps(m))
    _no_live(monkeypatch)
    r = run_pipeline("replay", out_dir=tmp_path / "o2", explainer=multi_turn_explainer, replay_dir=rec)
    assert "recording partial: manifest status running" in r.differences
    assert "not gate-eligible (recording partial)" in r.gate.reasons and r.gate.passed is False
    (rec / "manifest.json").unlink()
    r2 = run_pipeline("replay", out_dir=tmp_path / "o3", explainer=multi_turn_explainer, replay_dir=rec)
    assert "not gate-eligible (recording partial)" in r2.gate.reasons


def test_crashed_recording_replays_as_partial_and_truncated(tmp_path, monkeypatch):
    with pytest.raises(Crash):
        _record(tmp_path, monkeypatch, crash_after=7)
    rec = tmp_path / "rec" / "REC"
    _truncate_last_line(rec)
    _no_live(monkeypatch)
    r = run_pipeline("replay", out_dir=tmp_path / "o2", explainer=multi_turn_explainer, replay_dir=rec)
    assert {"not gate-eligible (recording truncated)", "not gate-eligible (recording partial)"} <= set(r.gate.reasons)


def test_live_always_records(tmp_path, monkeypatch):
    install_stage_fakes(monkeypatch)
    _fake_live(monkeypatch, FakeLiveSDK())
    monkeypatch.chdir(tmp_path)
    r = run_pipeline("live", out_dir=tmp_path / "o", explainer=multi_turn_explainer, run_id="DEF",
                     case_ids=["CLM-0001"])
    assert r.recording == Path("evals/recordings") / "DEF"
    assert len((tmp_path / "evals/recordings/DEF/calls.jsonl").read_text().splitlines()) == 1
    # injected live clients are recorded too
    from remitwatch.evalrun.clients import Clients

    inner = REAL_ANTHROPIC_CLIENT(FakeLiveSDK())
    r2 = run_pipeline("live", out_dir=tmp_path / "o", explainer=multi_turn_explainer, run_id="INJ",
                      case_ids=["CLM-0001"], clients=Clients(extract=inner, explain=inner),
                      record_dir=tmp_path / "rec")
    assert len((tmp_path / "rec/INJ/calls.jsonl").read_text().splitlines()) == 1


def test_cli_unreadable_recording_is_a_usage_error(tmp_path, monkeypatch):
    import importlib.util

    _record(tmp_path, monkeypatch)
    rec = tmp_path / "rec" / "REC"
    lines = (rec / "calls.jsonl").read_text().splitlines()
    lines[0] = "{not json"
    (rec / "calls.jsonl").write_text("\n".join(lines) + "\n")
    spec = importlib.util.spec_from_file_location("run_eval_cli2", ROOT / "scripts" / "run_eval.py")
    cli = importlib.util.module_from_spec(spec); spec.loader.exec_module(cli)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--replay", str(rec), "--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o3")]) == 2
