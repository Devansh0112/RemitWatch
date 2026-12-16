"""Client stack for the eval run (PLAN 3.1). Every client, fixture and live, is
MeteredClient(RedactingClient(inner, prompt_log), ledger): redaction is never optional."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from remitwatch.agent import scripted
from remitwatch.llm import live
from remitwatch.llm.guard import PromptLog, RedactingClient
from remitwatch.llm.replay import ReplayClient, load_extraction_replays
from remitwatch.llm.types import LLMClient, LLMError, LLMRequest, LLMResponse
from remitwatch.llm.usage import MeteredClient, UsageLedger
from remitwatch.reference import ReferenceData

if TYPE_CHECKING:
    from remitwatch.agent.tools import ContextStore


@dataclass(frozen=True)
class Clients:
    extract: LLMClient
    explain: LLMClient


class _NoStoreYet:
    """Fixture explain client before the ContextStore exists; the pipeline rebuilds it once it does."""

    def complete(self, request: LLMRequest) -> LLMResponse:
        raise LLMError("fixture explain client needs a ContextStore")


def wrap(inner: LLMClient, prompt_log: PromptLog, ledger: UsageLedger) -> MeteredClient:
    return MeteredClient(RedactingClient(inner, prompt_log), ledger)


def build_clients(mode: str, *, run_dir: Path, model: str, ledger: UsageLedger, prompt_log: PromptLog,
                  store: ContextStore | None, ref: ReferenceData) -> Clients:
    if mode == "fixture":
        replies, recorded_model = load_extraction_replays(run_dir)
        extract_inner: LLMClient = ReplayClient(replies, recorded_model)
        explain_inner: LLMClient = _NoStoreYet() if store is None else scripted.golden_client(store, ref)
    elif mode == "live":
        extract_inner = live.AnthropicClient()  # raises LiveNotApproved without today's approval
        explain_inner = live.AnthropicClient()
    else:
        raise ValueError(f"unknown mode {mode!r}")
    return Clients(extract=wrap(extract_inner, prompt_log, ledger), explain=wrap(explain_inner, prompt_log, ledger))
