"""Append-only run history (PLAN section 3.5). One row per run; the file is never rewritten."""

from __future__ import annotations

import csv
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from remitwatch.evalrun.pipeline import RunResult

HISTORY_HEADER = (
    "timestamp_utc,git_sha,git_dirty,subject,mode,model,cases,field_accuracy,extraction_wrong_passed,"
    "extraction_wrong_blank,extraction_held_share,match_accuracy_claims,match_accuracy_lines,"
    "explain_pass_rate,phi_leaks,runaway_pass,cost_usd,notes"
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


def append_row(path: Path, result: RunResult) -> dict[str, str]:
    s = result.scores
    sha = _git("rev-parse", "--short", "HEAD")
    status = _git("status", "--porcelain", "--untracked-files=no")
    row = {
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
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as f:
        if new:
            f.write(HISTORY_HEADER + "\n")
        csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n").writerow(row)
    return row
