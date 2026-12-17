import builtins
import importlib.util
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from remitwatch import tracing
from remitwatch.llm import live
from remitwatch.llm.replay import ReplayClient, load_extraction_replays
from tests.eval_fixtures import install_not_built, install_stage_fakes, install_verifier_fakes


def _verifier_built() -> bool:
    try:
        from remitwatch.verifier.context import load_claim_contexts
        load_claim_contexts(ROOT / "data" / "golden")
    except NotImplementedError:
        return False
    return True

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "run_eval.py"
PY = sys.executable

LINE_PATTERNS = [
    r"subject: remitwatch", r"mode: (fixture|live)", r"model: \S+", r"cases: \d+",
    r"extraction field accuracy: \d\.\d{4} \(\d+/\d+\)", r"extraction wrong passed: \d+",
    r"extraction wrong blank: \d+", r"extraction held share: \d\.\d{4}",
    r"match accuracy \(claims\): \d\.\d{4} \(\d+/\d+\)", r"match accuracy \(lines\): \d\.\d{4} \(\d+/\d+\)",
    r"explain pass rate: (\d\.\d{4} \(\d+/\d+\)|not run)", r"phi leaks: (\d+|not run)",
    r"runaway pass: (\d+/\d+|not run)", r"cost usd: (\d+\.\d{4}|unsourced)",
    r"trace file: (traces/\S+\.jsonl|\S+\.jsonl|none)", r"GATE 1: (PASS|FAIL \(.+\))",
    # VERIFIER GATE block (BACKLOG V7-AC5)
    r"verifier golden pass: (\d+/\d+|not run)", r"verifier new false holds: (\d+|not run)",
    r"verifier #1 caught: (\d+/\d+|not run)", r"verifier #2 caught: (\d+/\d+|not run)",
    r"verifier traps passed: (\d+/\d+|not run)", r"VERIFIER GATE: (PASS|FAIL \(.+\))",
]
GATE1 = 15  # index of the GATE 1 line in the block


def _passed(block) -> bool:
    return block[GATE1] == "GATE 1: PASS" and block[-1] == "VERIFIER GATE: PASS"


def _load_cli():
    spec = importlib.util.spec_from_file_location("run_eval_cli", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _check_block(text: str):
    lines = [l for l in text.splitlines() if l.strip()]
    block = lines[-len(LINE_PATTERNS):]
    assert len(block) == len(LINE_PATTERNS)
    for pat, line in zip(LINE_PATTERNS, block):
        assert re.fullmatch(pat, line), (pat, line)
    return block


def test_stdout_lines_regex(tmp_path):
    out = subprocess.run([PY, str(SCRIPT), "--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")],
                         cwd=tmp_path, capture_output=True, text=True, timeout=120)
    block = _check_block(out.stdout)
    assert block[4] == "extraction field accuracy: 1.0000 (584/584)"
    assert block[8] == "match accuracy (claims): 1.0000 (50/50)"
    assert block[9] == "match accuracy (lines): 1.0000 (64/64)"
    # Subprocess: whatever A/C code is merged runs for real, so check consistency, not a fixed verdict.
    assert out.returncode == (0 if _passed(block) else 1)
    assert len((tmp_path / "h.csv").read_text().splitlines()) == 2


_NO_ANTHROPIC = """
import runpy, sys
sys.argv = [{script!r}, '--live', '--history', {hist!r}, '--out', {out!r}]
code = 0
try:
    runpy.run_path({script!r}, run_name='__main__')
except SystemExit as e:
    code = e.code
assert 'anthropic' not in sys.modules, 'anthropic was imported'
sys.exit(code)
"""


@pytest.mark.parametrize("approved", [False, True])
def test_live_refused_without_both_gates(tmp_path, approved):
    import os

    env = {k: v for k, v in os.environ.items() if k not in ("EVAL_LIVE_APPROVED", "ANTHROPIC_API_KEY")}
    if approved:
        env["EVAL_LIVE_APPROVED"] = date.today().isoformat()  # stdin is not a TTY -> still refused
    code = _NO_ANTHROPIC.format(script=str(SCRIPT), hist=str(tmp_path / "h.csv"), out=str(tmp_path / "o"))
    out = subprocess.run([PY, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, timeout=60)
    assert out.returncode == 2, out.stdout + out.stderr
    assert "refused" in out.stderr
    assert "cost ceiling" in out.stdout  # printed before any check result
    assert not (tmp_path / "h.csv").exists()


def test_live_refused_when_prompt_not_yes(tmp_path, monkeypatch):
    cli = _load_cli()
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    prompts = []
    monkeypatch.setattr(builtins, "input", lambda p: prompts.append(p) or "n")
    built = []
    monkeypatch.setattr(live, "AnthropicClient", lambda *a: built.append(1))
    assert cli.main(["--live", "--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")]) == 2
    assert built == [] and re.fullmatch(r"Run live Gate 1 \(est\. <= \$\d+\.\d{2}, expected ~\$\d+\.\d{2}\)\? \[y/N\] ", prompts[0])


def test_live_proceeds_only_with_flag_env_and_yes(tmp_path, monkeypatch, capsys):
    # The real SDK is never touched: AnthropicClient is replaced by the replay client.
    cli = _load_cli()
    replies, model = load_extraction_replays(ROOT / "data" / "eobs" / "runs" / "claude-opus-5-5")
    monkeypatch.setattr(live, "AnthropicClient", lambda *a: ReplayClient(replies, model))
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(builtins, "input", lambda p: "y")
    monkeypatch.chdir(tmp_path)
    code = cli.main(["--live", "--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")])
    out = capsys.readouterr().out
    block = _check_block(out)
    assert block[1] == "mode: live" and code == (0 if _passed(block) else 1)
    assert ",live," in (tmp_path / "h.csv").read_text()
    rec = re.search(r"^recording: (evals/recordings/\S+-live)$", out, re.M)
    assert rec and (tmp_path / rec.group(1) / "calls.jsonl").is_file()
    assert (tmp_path / rec.group(1) / "manifest.json").is_file()


def test_exit_code_on_fail(tmp_path, monkeypatch):
    cli = _load_cli()
    monkeypatch.chdir(tmp_path)
    args = ["--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")]
    with pytest.MonkeyPatch.context() as mp:
        install_not_built(mp)
        assert cli.main(args) == 1
    seen = install_stage_fakes(monkeypatch)
    monkeypatch.setattr(cli.pipeline, "run_pipeline", _with_explainer(cli.pipeline.run_pipeline, seen["explainer"]))
    with pytest.MonkeyPatch.context() as mp:
        assert cli.main(args) == (0 if _verifier_built() else 1)  # GATE 1 PASS; VERIFIER GATE needs the verifier
        install_verifier_fakes(mp)
        assert cli.main(args) == 0
        install_verifier_fakes(mp, golden_review={"CLM-0001": ["R-ORDER"]})
        assert cli.main(args) == 1  # GATE 1 may pass; a golden review fails the VERIFIER GATE
    assert cli.main(args + ["--cases", "CLM-0001"]) == 1  # partial run never passes
    assert cli.main(args + ["--cases", "CLM-9999"]) == 2  # usage error


def _with_explainer(fn, explainer):
    def run(*a, **k):
        return fn(*a, explainer=explainer, **k)

    return run


def test_writes_latest_md_and_trace(tmp_path, monkeypatch, capsys):
    cli = _load_cli()
    monkeypatch.chdir(tmp_path)
    asked = []

    def configure(path=None):
        asked.append(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text("")
        return Path(path)

    monkeypatch.setattr(tracing, "configure_tracing", configure)
    cli.main(["--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")])
    block = _check_block(capsys.readouterr().out)
    (trace,) = asked
    assert trace.parent == Path("traces") and trace.suffix == ".jsonl"
    assert block[14] == f"trace file: {trace}"
    latest = (tmp_path / "evals" / "latest.md").read_text()
    assert "GATE 1: " in latest and "## Differences" in latest and "## Wrong values" in latest
    assert "VERIFIER GATE: " in latest and "## Biller review" in latest


def test_makefile_targets():
    text = (ROOT / "Makefile").read_text()
    assert 'eval:\n\t"$(PY)" scripts/run_eval.py $(if $(REPLAY),--replay "$(REPLAY)") $(EVAL_ARGS)' in text
    assert 'eval-live:\n\t"$(PY)" scripts/run_eval.py --live $(EVAL_ARGS)' in text
    # every recipe that runs the interpreter quotes it (the repo lives under "Claude files")
    for line in text.splitlines():
        if line.startswith("\t") and "$(PY)" in line:
            assert '"$(PY)"' in line, line


def _make(*args, cwd=ROOT, timeout=120):
    import os

    env = {k: v for k, v in os.environ.items() if k not in ("PY", "EVAL_LIVE_APPROVED", "ANTHROPIC_API_KEY")}
    return subprocess.run(["make", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def test_make_default_py_resolves():
    out = _make("-n", "eval")
    assert out.returncode == 0, out.stderr
    want = '".venv/bin/python"' if (ROOT / ".venv" / "bin" / "python").exists() else '"python3"'
    assert out.stdout.strip() == f"{want} scripts/run_eval.py"
    rep = _make("-n", "eval", "REPLAY=evals/recordings/R 1")
    assert rep.stdout.strip() == f'{want} scripts/run_eval.py --replay "evals/recordings/R 1"'


def test_make_eval_with_space_in_path(tmp_path):
    # The real interpreter path contains a space ("Claude files"); make must pass it through unsplit.
    if " " not in str(ROOT):
        pytest.skip("checkout path has no space; this check needs one (the real repo is under 'Claude files')")
    py = sys.executable
    dry = _make("-n", "eval", f"PY={py}")
    assert dry.returncode == 0 and dry.stdout.strip() == f'"{py}" scripts/run_eval.py'

    latest = ROOT / "evals" / "latest.md"
    before = latest.read_bytes() if latest.exists() else None
    try:
        args = f"--history {tmp_path}/h.csv --out {tmp_path}/o --trace {tmp_path}/t.jsonl"
        out = _make("eval", f"PY={py}", f"EVAL_ARGS={args}")
    finally:
        if before is None:
            latest.unlink(missing_ok=True)
        else:
            latest.write_bytes(before)
    block = _check_block(out.stdout)
    assert block[4] == "extraction field accuracy: 1.0000 (584/584)"
    assert block[GATE1].startswith("GATE 1: ") and block[-1].startswith("VERIFIER GATE: ")
    assert "No such file or directory" not in out.stderr
    assert len((tmp_path / "h.csv").read_text().splitlines()) == 2


def test_cli_installs_log_redaction_before_running(tmp_path, monkeypatch):
    cli = _load_cli()
    monkeypatch.chdir(tmp_path)
    order = []
    monkeypatch.setattr(tracing, "install_log_redaction", lambda: order.append("install"))
    real = cli.pipeline.run_pipeline
    monkeypatch.setattr(cli.pipeline, "run_pipeline", lambda *a, **k: order.append("run") or real(*a, **k))
    install_not_built(monkeypatch)
    cli.main(["--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")])
    assert order[:2] == ["install", "run"]


def test_cli_live_confirmation_unlocks_the_client(tmp_path, monkeypatch):
    # After the CLI's "y", AnthropicClient() needs no second prompt; before it, it refuses.
    cli = _load_cli()
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    prompts = []
    monkeypatch.setattr(builtins, "input", lambda p: prompts.append(p) or "y")
    seen = []
    monkeypatch.setattr(cli.pipeline, "run_pipeline", lambda *a, **k: seen.append(live.confirmed()) or 1 / 0)
    traces = ROOT / "traces"
    before = set(traces.iterdir()) if traces.exists() else set()
    with pytest.raises(ZeroDivisionError):
        cli.main(["--live", "--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o"),
                  "--trace", str(tmp_path / "t.jsonl")])
    assert seen == [True] and len(prompts) == 1
    after = set(traces.iterdir()) if traces.exists() else set()
    assert after == before  # nothing written into the checkout


def test_live_prints_expected_cost_beside_ceiling(tmp_path, monkeypatch, capsys):
    cli = _load_cli()
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    assert cli.main(["--live", "--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")]) == 2
    out = capsys.readouterr().out
    assert re.search(r"live cost ceiling \(hard bound\): \$\d+\.\d{2}", out)
    m = re.search(r"live cost expected: ~\$(\d+\.\d{2})", out)
    assert m and 1.5 < float(m.group(1)) < 3.0  # ~$1.20 recorded extraction + ~$0.85 explainer


def test_replay_flag_validation(tmp_path, monkeypatch, capsys):
    cli = _load_cli()
    monkeypatch.chdir(tmp_path)
    args = ["--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o")]
    assert cli.main(args + ["--replay", str(tmp_path / "nope")]) == 2  # no calls.jsonl
    assert cli.main(args + ["--replay", str(tmp_path), "--live"]) == 2  # replay and live are exclusive
    assert cli.main(args + ["--allow-drift"]) == 2                        # only meaningful with --replay


def test_live_cli_records_under_evals_recordings(tmp_path, monkeypatch):
    cli = _load_cli()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("EVAL_LIVE_APPROVED", date.today().isoformat())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(builtins, "input", lambda p: "y")
    got = {}
    monkeypatch.setattr(cli.pipeline, "run_pipeline", lambda *a, **k: got.update(k) or 1 / 0)
    with pytest.raises(ZeroDivisionError):
        cli.main(["--live", "--history", str(tmp_path / "h.csv"), "--out", str(tmp_path / "o"),
                  "--trace", str(tmp_path / "t.jsonl")])
    assert got["record_dir"] == Path("evals/recordings") and got["run_id"].endswith("-live")
