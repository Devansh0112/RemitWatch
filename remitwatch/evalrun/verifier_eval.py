"""Verifier eval (owner Ben (SWE-B)): contract stub. verifier/eval builds the cases and the scoring.

Cases live in evals/cases/verifier.json (PLAN section 2 "Eval case format"). No LLM, no reader client.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from remitwatch.reference import ReferenceData

ROOT = Path(__file__).resolve().parents[2]
VERIFIER_CASES = ROOT / "evals" / "cases" / "verifier.json"


class VerifierEvalScores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode1_caught: int
    mode1_total: int
    mode2_caught: int
    mode2_total: int
    traps_passed: int
    traps_total: int
    failures: list[str]


def run_verifier_eval(ref: ReferenceData, cases_path: Path = VERIFIER_CASES) -> VerifierEvalScores:
    raise NotImplementedError("evalrun/verifier_eval")
