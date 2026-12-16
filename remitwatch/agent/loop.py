"""Bounded explainer loop (PLAN section 3.6 "Loop rules"; owner SWE-C). WP-0 stubs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from remitwatch.agent.models import AgentOutcome, Budget, DenialTask
from remitwatch.agent.tools import ContextStore, Tool
from remitwatch.llm.types import LLMClient
from remitwatch.matcher import MatchResult
from remitwatch.reference import ReferenceData

if TYPE_CHECKING:  # proposals.py is created by SWE-C in WP-C
    from remitwatch.agent.proposals import ProposalStore


def explain_denial(task: DenialTask, *, client: LLMClient, tools: dict[str, Tool], store: ContextStore,
                   model: str, budget: Budget = Budget(), run_id: str) -> AgentOutcome:
    """Never raises."""
    raise NotImplementedError("WP-C")


def explain_denials(matches: dict[str, MatchResult], *, client: LLMClient, store: ContextStore,
                    ref: ReferenceData, model: str, proposals: ProposalStore, budget: Budget = Budget(),
                    run_id: str) -> list[AgentOutcome]:
    raise NotImplementedError("WP-C")
