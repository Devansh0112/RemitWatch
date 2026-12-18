"""Run output: the stdout block (PLAN 3.5) and evals/latest.md. Free text is redacted before it is written."""

from __future__ import annotations

import typing
from typing import TYPE_CHECKING

from pydantic import BaseModel

from remitwatch import redact
from remitwatch.eval.score import FieldOutcome
from remitwatch.extraction import ExtractedRemittance
from remitwatch.extractor.reply import ModelReply

if TYPE_CHECKING:
    from remitwatch.evalrun.pipeline import RunResult


def _field_names(model: type[BaseModel], seen: set[type] | None = None) -> set[str]:
    """Every field name of a model and of the models nested in its annotations."""
    seen = set() if seen is None else seen
    if model in seen:
        return set()
    seen.add(model)
    names = set(model.model_fields)
    stack = [f.annotation for f in model.model_fields.values()]
    while stack:
        t = stack.pop()
        if isinstance(t, type) and issubclass(t, BaseModel):
            names |= _field_names(t, seen)
        stack.extend(typing.get_args(t))
    return names


# Finding.field is code-built ("lines.2.paid_amount"), except SCHEMA, whose field is text taken from an assembly
# or pydantic problem. Only a dotted path made of schema field names and indexes is written; anything else is
# "[field]" (non-negotiable 5: a bare surname would get past redact_text).
FIELD_SEGMENTS = frozenset(_field_names(ExtractedRemittance) | _field_names(ModelReply) | {"claim"})


def safe_field(path: str) -> str:
    if path == "*":
        return path
    parts = path.split(".")
    if parts[0] in FIELD_SEGMENTS and all(p in FIELD_SEGMENTS or p.isdigit() for p in parts):
        return path
    return "[field]"


def withheld_latest_md(result: RunResult, why: str) -> str:
    """latest.md when the final scan found PHI in the rendered report, or could not scan it: only code-built
    lines, never the body."""
    g = result.verifier_gate
    return "\n".join([
        f"# Gate 1 eval: {result.run_id}", "", "```", gate_line(result),
        "VERIFIER GATE: PASS" if g.passed else f"VERIFIER GATE: FAIL ({'; '.join(g.reasons)})", "```", "",
        f"Report withheld: {why}; nothing else was written.", ""])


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
        *verifier_lines(result),
    ]


def _count(done: int | None, total: int | None) -> str:
    return "not run" if done is None or total is None else f"{done}/{total}"


def verifier_lines(result: RunResult) -> list[str]:
    """BACKLOG V7-AC5: regex-checkable lines, then the VERIFIER GATE line. GATE 1's lines are unchanged."""
    s, ev = result.scores, result.scores.verifier_eval
    g = result.verifier_gate
    return [
        f"verifier golden pass: {_count(s.verifier_golden_pass, s.verifier_golden_total)}",
        f"verifier new false holds: {'not run' if s.verifier_new_false_holds is None else s.verifier_new_false_holds}",
        f"verifier #1 caught: {_count(*((ev.mode1_caught, ev.mode1_total) if ev else (None, None)))}",
        f"verifier #2 caught: {_count(*((ev.mode2_caught, ev.mode2_total) if ev else (None, None)))}",
        f"verifier traps passed: {_count(*((ev.traps_passed, ev.traps_total) if ev else (None, None)))}",
        "VERIFIER GATE: PASS" if g.passed else f"VERIFIER GATE: FAIL ({'; '.join(g.reasons)})",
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
    # V6-AC9: each biller review with its rule ids and field paths (no values)
    head += ["## Biller review", "", *([f"- {r}" for r in result.reviews] or ["- none"]), ""]
    return redact.redact_text("\n".join(head)) + render_findings(result.differences, result.wrong_values)
