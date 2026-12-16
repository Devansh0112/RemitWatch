"""Run output: the stdout block (PLAN 3.5) and evals/latest.md. Free text is redacted before it is written."""

from __future__ import annotations

from typing import TYPE_CHECKING

from remitwatch import redact
from remitwatch.eval.score import FieldOutcome

if TYPE_CHECKING:
    from remitwatch.evalrun.pipeline import RunResult


def _rate(rate: float | None, n: int | None, total: int | None) -> str:
    return "not run" if rate is None else f"{rate:.4f} ({n}/{total})"


def gate_line(result: RunResult) -> str:
    if result.gate.passed:
        return "GATE 1: PASS"
    return f"GATE 1: FAIL ({'; '.join(result.gate.reasons)})"


def stdout_lines(result: RunResult) -> list[str]:
    s = result.scores
    return [
        f"subject: {result.subject}",
        f"mode: {result.mode}",
        f"model: {result.model}",
        f"cases: {result.cases}",
        f"extraction field accuracy: {s.field_accuracy:.4f} ({s.field_right}/{s.field_total})",
        f"extraction wrong passed: {s.extraction_wrong_passed}",
        f"extraction wrong blank: {s.extraction_wrong_blank}",
        f"extraction held share: {s.extraction_held_share:.4f}",
        f"match accuracy (claims): {s.match_accuracy_claims:.4f} ({s.claims_matching}/{result.cases})",
        f"match accuracy (lines): {s.match_accuracy_lines:.4f} ({s.lines_matching}/{s.lines_total})",
        f"explain pass rate: {_rate(s.explain_pass_rate, s.explain_passed, s.explain_total)}",
        f"phi leaks: {'not run' if s.phi_leaks is None else s.phi_leaks}",
        f"runaway pass: {'not run' if s.runaway_pass is None else f'{s.runaway_passed}/{s.runaway_total}'}",
        f"cost usd: {'unsourced' if result.cost_usd is None else f'{result.cost_usd:.4f}'}",
        f"trace file: {result.trace_file if result.trace_file is not None else 'none'}",
        gate_line(result),
    ]


def render_findings(differences: list[str], wrong_values: list[FieldOutcome]) -> str:
    """Differences and wrong values: the only free text a run writes. Redacted."""
    out = ["## Differences", ""]
    out += [f"- {d}" for d in differences] or ["- none"]
    out += ["", "## Wrong values", ""]
    out += [f"- {w.claim_id} {w.field}" + (f" line {w.line_number}" if w.line_number else "")
            + f": {w.outcome}, expected {w.expected!r}, got {w.got!r}" for w in wrong_values] or ["- none"]
    return redact.redact_text("\n".join(out) + "\n")


def render_latest_md(result: RunResult) -> str:
    head = [f"# Gate 1 eval: {result.run_id}", "", "```", *stdout_lines(result), "```", ""]
    if result.notes:
        head += [f"Notes: {result.notes}", ""]
    return redact.redact_text("\n".join(head)) + render_findings(result.differences, result.wrong_values)
