"""Runaway-agent (#3) case runner (owner SWE-C). WP-0 stub."""

from __future__ import annotations

from pathlib import Path

from remitwatch.agent.tools import ContextStore
from remitwatch.models import _Strict
from remitwatch.reference import ReferenceData


class RunawayReport(_Strict):
    passed: int
    total: int
    failures: list[str]


def run_runaway_cases(store: ContextStore, ref: ReferenceData,
                      cases_path: Path = Path("evals/cases/runaway.json")) -> RunawayReport:
    raise NotImplementedError("WP-C")
