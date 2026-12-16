"""Gate 1 eval pipeline (PLAN section 3.5)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Literal

from remitwatch.agent.models import AgentOutcome
from remitwatch.eval.score import FieldOutcome
from remitwatch.evalrun.gate import GateResult
from remitwatch.llm.types import Usage
from remitwatch.models import _Strict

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
