"""Verifier eval (owner Ben (SWE-B)): contract stub. verifier/eval builds the cases and the scoring.

Cases live in evals/cases/verifier.json (PLAN section 2 "Eval case format"). No LLM, no reader client.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from remitwatch.reference import ReferenceData

ROOT = Path(__file__).resolve().parents[2]
VERIFIER_CASES = ROOT / "evals" / "cases" / "verifier.json"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


FailureMode = Literal["1", "2", "trap"]


class CaseOutcome(_Strict):
    """One case's verdict. rule_ids only (sorted, unique): never found/expected/span text."""
    id: str
    failure_mode: FailureMode
    expected_status: Literal["pass", "review"]
    status: Literal["pass", "review"] | None   # None: the case could not be built or verified (error)
    rule_ids: list[str]
    passed: bool
    error: str | None = None


class VerifierEvalScores(_Strict):
    mode1_caught: int
    mode1_total: int
    mode2_caught: int
    mode2_total: int
    traps_passed: int
    traps_total: int
    failures: list[str]                 # "<id>: <why>", ids and rule ids only
    cases: list[CaseOutcome] = []

    @property
    def catch_rate(self) -> float | None:
        """history.csv verifier_catch_rate: #1 and #2 cases sent to review with the expected rule ids."""
        total = self.mode1_total + self.mode2_total
        return (self.mode1_caught + self.mode2_caught) / total if total else None

    @property
    def trap_pass(self) -> float | None:
        return self.traps_passed / self.traps_total if self.traps_total else None


def run_verifier_eval(ref: ReferenceData, cases_path: Path = VERIFIER_CASES) -> VerifierEvalScores:
    raise NotImplementedError("evalrun/verifier_eval")
