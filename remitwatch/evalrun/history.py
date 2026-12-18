"""Append-only run history (PLAN section 3.5). One row per run; the file is never rewritten."""

from __future__ import annotations

import csv
import io
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from remitwatch.evalrun.pipeline import RunResult

HISTORY_HEADER = (
    "timestamp_utc,git_sha,git_dirty,subject,mode,model,cases,field_accuracy,extraction_wrong_passed,"
    "extraction_wrong_blank,extraction_held_share,match_accuracy_claims,match_accuracy_lines,"
    "explain_pass_rate,phi_leaks,runaway_pass,cost_usd,notes,"
    "verifier_golden_pass,verifier_catch_rate,verifier_trap_pass,verifier_new_false_holds"
)
COLUMNS = HISTORY_HEADER.split(",")
ROOT = Path(__file__).resolve().parents[2]


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _f(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}"


def _i(v: int | None) -> str:
    return "" if v is None else str(v)


def build_row(result: RunResult) -> dict[str, str]:
    s = result.scores
    sha = _git("rev-parse", "--short", "HEAD")
    status = _git("status", "--porcelain", "--untracked-files=no")
    return {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_sha": sha or "unknown",
        "git_dirty": "unknown" if status is None else ("true" if status else "false"),
        "subject": result.subject,
        "mode": result.mode,
        "model": result.model,
        "cases": str(result.cases),
        "field_accuracy": _f(s.field_accuracy),
        "extraction_wrong_passed": _i(s.extraction_wrong_passed),
        "extraction_wrong_blank": _i(s.extraction_wrong_blank),
        "extraction_held_share": _f(s.extraction_held_share),
        "match_accuracy_claims": _f(s.match_accuracy_claims),
        "match_accuracy_lines": _f(s.match_accuracy_lines),
        "explain_pass_rate": _f(s.explain_pass_rate),
        "phi_leaks": _i(s.phi_leaks),
        "runaway_pass": _f(s.runaway_pass),
        "cost_usd": "" if result.cost_usd is None else f"{result.cost_usd:.4f}",
        "notes": result.notes,
        # Verifier eval (OD5): int count / 4dp / 4dp / int; blank when that part did not run.
        "verifier_golden_pass": _i(s.verifier_golden_pass),
        "verifier_catch_rate": _f(None if s.verifier_eval is None else s.verifier_eval.catch_rate),
        "verifier_trap_pass": _f(None if s.verifier_eval is None else s.verifier_eval.trap_pass),
        "verifier_new_false_holds": _i(s.verifier_new_false_holds),
    }


def rescore_row(row: dict[str, str], result: RunResult) -> dict[str, str]:
    """Same row identity (timestamp, sha, dirty), scores taken from `result`."""
    fresh = build_row(result)
    return {**fresh, **{k: row[k] for k in ("timestamp_utc", "git_sha", "git_dirty")}}


def format_row(row: dict[str, str]) -> str:
    buf = io.StringIO()
    csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n").writerow(row)
    return buf.getvalue()


def pending_text(path: Path, row: dict[str, str]) -> tuple[str, str]:
    """(full file text after appending `row`, the exact text that will be appended).

    Fails closed: an existing file whose line 1 is not HISTORY_HEADER raises ValueError, so no row is ever
    written under a header with a different column layout (OD5)."""
    path = Path(path)
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    if old and old.splitlines()[0] != HISTORY_HEADER:
        raise ValueError(f"{path}: line 1 is not the current history header; refusing to append a misaligned row")
    add = ("" if old else HISTORY_HEADER + "\n") + format_row(row)
    if old and not old.endswith("\n"):
        add = "\n" + add
    return old + add, add


def write_pending(path: Path, add: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as f:
        f.write(add)


def append_row(path: Path, result: RunResult) -> dict[str, str]:
    row = build_row(result)
    _, add = pending_text(path, row)
    write_pending(path, add)
    return row
