import csv
import subprocess
from pathlib import Path

from remitwatch.evalrun import history
from remitwatch.evalrun.history import HISTORY_HEADER, append_row
from tests.eval_fixtures import make_result

ROOT = Path(__file__).resolve().parent.parent


VERIFIER_COLUMNS = ["verifier_golden_pass", "verifier_catch_rate", "verifier_trap_pass", "verifier_new_false_holds"]


def test_header_exact():
    assert HISTORY_HEADER.split(",")[3] == "subject"
    assert HISTORY_HEADER.split(",")[-4:] == VERIFIER_COLUMNS
    # Line 1 of evals/history.csv is migrated once on verifier/eval (OD5); until then it is the Gate 1 header.
    line1 = (ROOT / "evals" / "history.csv").read_text().splitlines()[0]
    assert line1 in (HISTORY_HEADER, ",".join(HISTORY_HEADER.split(",")[:-4]))


def test_append_one_row_header_once(tmp_path):
    p = tmp_path / "h.csv"
    append_row(p, make_result())
    append_row(p, make_result())
    lines = p.read_text().splitlines()
    assert lines[0] == HISTORY_HEADER and lines.count(HISTORY_HEADER) == 1 and len(lines) == 3


def test_never_rewrites(tmp_path):
    p = tmp_path / "h.csv"
    p.write_text(HISTORY_HEADER + "\nold,row\n")
    append_row(p, make_result())
    text = p.read_text()
    assert text.startswith(HISTORY_HEADER + "\nold,row\n") and len(text.splitlines()) == 3


def test_fixture_row_values(tmp_path):
    row = append_row(tmp_path / "h.csv", make_result())
    assert list(row) == HISTORY_HEADER.split(",")
    assert row["cost_usd"] == "0.0000" and "replayed" in row["notes"]
    assert row["model"] == "claude-opus-5-5" and row["subject"] == "remitwatch" and row["mode"] == "fixture"
    assert row["field_accuracy"] == "1.0000" and row["cases"] == "50" and row["phi_leaks"] == "0"
    assert row["git_dirty"] in ("true", "false") and row["git_sha"]
    assert row["timestamp_utc"].endswith("Z")
    with open(tmp_path / "h.csv", newline="") as f:
        assert list(csv.DictReader(f))[0] == row


def test_verifier_columns_blank_until_wired(tmp_path):
    row = append_row(tmp_path / "h.csv", make_result())
    assert [row[k] for k in VERIFIER_COLUMNS] == ["", "", "", ""]


def test_blank_only_for_stage_not_run(tmp_path):
    row = append_row(tmp_path / "h.csv", make_result(explain_pass_rate=None, phi_leaks=None, runaway_pass=None))
    assert row["explain_pass_rate"] == row["phi_leaks"] == row["runaway_pass"] == ""
    assert all(row[k] != "" for k in ("field_accuracy", "match_accuracy_lines", "cost_usd"))


def test_git_sha_unknown_on_error(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise FileNotFoundError("git")

    monkeypatch.setattr(history.subprocess, "run", boom)
    row = append_row(tmp_path / "h.csv", make_result())
    assert row["git_sha"] == "unknown"


def test_not_gitignored():
    for rel in ("evals/history.csv", "evals/latest.md", "evals/cases/x.json"):
        r = subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT)
        assert r.returncode == 1, rel
    for rel in ("traces/x.jsonl", "evals/out/x"):
        assert subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT).returncode == 0, rel
