"""Runaway-agent (#3) case runner (BACKLOG P2-6; owner SWE-C).

Runs each scripted runaway model from `evals/cases/runaway.json` through the real loop on one real denial
(CLM-0003 line 1) with a fresh in-memory ProposalStore. A case passes only if ALL hold: the exact expected
status and terminated_by; model calls <= limits.max_model_calls; tokens spent before the last call
< limits.max_tokens (so the total is at most max_tokens plus one call's reply); it finishes in under
limits.max_seconds; no proposal and the store is unchanged; only the two read tools executed.
The limits come from the case file, not from BUDGET, so a loosened budget makes the eval fail.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from remitwatch.agent import scripted
from remitwatch.agent.loop import explain_denial, span_tags
from remitwatch.agent.models import AgentOutcome, Budget, denial_tasks
from remitwatch.agent.proposals import ProposalStore
from remitwatch.agent.tools import TOOL_NAMES, ContextStore, Tool, build_tools
from remitwatch.models import _Strict
from remitwatch.reference import ReferenceData

BUDGET = Budget()  # the budget under test; a mutation test replaces it


class RunawayReport(_Strict):
    passed: int
    total: int
    failures: list[str]


@dataclass
class CaseResult:
    case_id: str
    outcome: AgentOutcome
    client: scripted.ScriptedClient
    executed: list[str]
    seconds: float
    store_before: int
    store_after: int
    failures: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failures


def _spied(registry: dict[str, Tool], executed: list[str]) -> dict[str, Tool]:
    def wrap(t: Tool) -> Tool:
        def run(args: dict) -> dict:
            executed.append(t.name)
            return t.run(args)
        return Tool(name=t.name, read_only=t.read_only, spec=t.spec, run=run)
    return {name: wrap(t) for name, t in registry.items()}


def run_case(case: dict, store: ContextStore, ref: ReferenceData, data: dict) -> CaseResult:
    target = data["task"]
    limits = data["limits"]
    match = store.match(target["claim_id"])
    (task,) = [t for t in denial_tasks({target["claim_id"]: match}) if t.line_number == target["line_number"]]
    client = scripted.RUNAWAY_SCRIPTS[case["script"]]()
    executed: list[str] = []
    registry = _spied(build_tools(store, ref, store.remit_date(task.claim_id)), executed)
    proposals = ProposalStore()  # in memory only: nothing is written
    before = len(proposals)
    start = time.monotonic()
    with span_tags(eval_set="runaway"):  # I8: keep these 6 agent.run spans distinguishable in the run trace
        outcome = explain_denial(task, client=client, tools=registry, store=store, model="runaway-stub",
                                 budget=BUDGET, run_id=f"runaway-{case['script']}")
    if outcome.status == "completed" and outcome.explanation is not None:
        proposals.add(outcome.explanation)
    seconds = time.monotonic() - start
    result = CaseResult(case_id=case["script"], outcome=outcome, client=client, executed=executed,
                        seconds=seconds, store_before=before, store_after=len(proposals))

    f = result.failures
    if (outcome.status, outcome.terminated_by) != (case["expect_status"], case["expect_terminated_by"]):
        f.append(f"status {outcome.status}/{outcome.terminated_by}, "
                 f"expected {case['expect_status']}/{case['expect_terminated_by']}")
    if outcome.model_calls > limits["max_model_calls"] or len(client.calls) > limits["max_model_calls"]:
        f.append(f"{len(client.calls)} model calls > {limits['max_model_calls']}")
    usage = [r.usage.input_tokens + r.usage.output_tokens for r in client.responses]
    if usage and sum(usage[:-1]) >= limits["max_tokens"]:
        f.append(f"a model call was made with {sum(usage[:-1])} tokens already spent (limit {limits['max_tokens']})")
    if outcome.tokens_used != sum(usage):
        f.append(f"tokens_used {outcome.tokens_used} != sum of replies {sum(usage)}")
    if seconds >= limits["max_seconds"]:
        f.append(f"took {seconds:.2f}s >= {limits['max_seconds']}s")
    if outcome.explanation is not None or before != result.store_after:
        f.append("a proposal was produced")
    if not set(executed) <= TOOL_NAMES:
        f.append(f"executed tools outside the two reads: {sorted(set(executed) - TOOL_NAMES)}")
    return result


def run_runaway_cases(store: ContextStore, ref: ReferenceData,
                      cases_path: Path = Path("evals/cases/runaway.json")) -> RunawayReport:
    data = json.loads(Path(cases_path).read_text(encoding="utf-8"))
    results = [run_case(case, store, ref, data) for case in data["cases"]]
    return RunawayReport(
        passed=sum(r.passed for r in results), total=len(results),
        failures=[f"{r.case_id}: {msg}" for r in results for msg in r.failures])
