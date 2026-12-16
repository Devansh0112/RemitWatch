"""Plain-code checks on explainer outcomes (owner SWE-C). WP-0 stub."""

from __future__ import annotations

from remitwatch.agent.models import AgentOutcome
from remitwatch.models import AnswerKey, _Strict


class ExplainScore(_Strict):
    passed: int
    total: int
    failures: list[str]


def score_explanations(outcomes: list[AgentOutcome], key: AnswerKey) -> ExplainScore:
    """total = denied lines in key (9)."""
    raise NotImplementedError("WP-C")
