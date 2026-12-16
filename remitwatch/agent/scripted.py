"""Scripted LLM clients for tests and fixture-mode eval (D5; owner SWE-C). WP-0 stubs."""

from __future__ import annotations

from collections.abc import Callable

from remitwatch.agent.tools import ContextStore
from remitwatch.llm.types import LLMRequest, LLMResponse
from remitwatch.reference import ReferenceData


class ScriptedClient:
    """LLMClient; .calls records every request it received."""

    def __init__(self, respond: Callable[[LLMRequest], LLMResponse]) -> None:
        self._respond = respond
        self.calls: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError("WP-C")


def golden_client(store: ContextStore, ref: ReferenceData) -> ScriptedClient:
    """step0 get_claim_context, step1 lookup_reason_code(carc), step2 final JSON."""
    raise NotImplementedError("WP-C")


def _not_built() -> ScriptedClient:
    raise NotImplementedError("WP-C")


RUNAWAY_SCRIPTS: dict[str, Callable[[], ScriptedClient]] = {
    name: _not_built
    for name in ("repeat_same_call", "endless_new_calls", "huge_outputs", "tool_always_errors",
                 "write_tool_request", "malformed_final")
}
