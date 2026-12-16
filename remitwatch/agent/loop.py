"""Bounded explainer loop (PLAN section 3.6 "Loop rules"; owner SWE-C).

Plain Python, no agent framework. One step = one model call. Budgets are checked BEFORE every call, so a
denial spends at most max_tokens plus one call's reply. The model only writes prose, citations and a fix;
group code, CARC, RARCs and category are copied from the matcher's DenialTask by code (non-negotiable 1).
The loop never raises: every exit is an AgentOutcome. Only `completed` outcomes become proposals, and every
proposal is inert ("pending_approval"). No tool can write anything (non-negotiable 3).
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

from pydantic import ValidationError

from remitwatch import tracing
from remitwatch.agent.models import (
    CATEGORY_TO_FIX,
    EXPLAINER_INSTRUCTIONS_VERSION,
    AgentOutcome,
    Budget,
    Citation,
    DenialExplanation,
    DenialTask,
    ProposedFix,
    Status,
    denial_tasks,
    idempotency_key,
)
from remitwatch.agent.tools import TOOL_NAMES, ContextStore, Tool, build_tools
from remitwatch.extraction import source_hash
from remitwatch.llm.types import (
    LLMClient,
    LLMError,
    LLMRequest,
    LLMResponse,
    Message,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
)
from remitwatch.matcher import MatchResult
from remitwatch.reference import ReferenceData

if TYPE_CHECKING:
    from remitwatch.agent.proposals import ProposalStore

SYSTEM_PROMPT = """\
You explain one insurance claim denial to a medical biller in plain English.
The denial (group code, reason code, remark codes, category) was already decided by deterministic code.
Do not re-decide it and do not change it. Use only the two read-only tools to gather facts:
- get_claim_context(claim_id): the submitted claim, the matcher's result, and remittance span texts by path.
- lookup_reason_code(code): the reference-table label for a CARC or RARC.
You cannot submit, update, appeal or write anything. When you have what you need, reply with ONLY a JSON
object, no other text:
{"explanation": "<plain English; must contain the group-reason code such as CO-197 and every remark code>",
 "citations": [{"source": "remittance_span", "ref": "<span path from get_claim_context, e.g. L1.adj1.carc>",
                "quote": "<the exact span text at that path>"},
               {"source": "reference_table", "ref": "carc:<code> or rarc:<code>",
                "quote": "<words copied from that code's label>"}],
 "fix": {"action": "<the required action given in the task>", "detail": "<one or two sentences for the biller>"}}
Cite at least one remittance span of the denied line. Never include patient names, dates of birth or member ids.
"""


# Extra scalar attributes added to every span the loop opens (e.g. eval_set="runaway"), set via span_tags().
_SPAN_TAGS: ContextVar[dict[str, str]] = ContextVar("remitwatch_agent_span_tags", default={})


@contextmanager
def span_tags(**tags: str) -> Iterator[None]:
    """Tag every agent span opened inside the block, so eval-only runs can be told apart in a trace."""
    token = _SPAN_TAGS.set({**_SPAN_TAGS.get(), **tags})
    try:
        yield
    finally:
        _SPAN_TAGS.reset(token)


def _span(name: str, **attrs):
    return tracing.span(name, **{**_SPAN_TAGS.get(), **attrs})


def _task_tags(task: DenialTask, store: ContextStore) -> dict[str, str]:
    """P1-2 AC2 span-attribute contract for every agent span of one task (stage, claim_id, source_sha256,
    instructions_version). source_sha256 is a hash of the ORIGINAL page (not PHI); omitted if the page is missing."""
    tags = {"stage": "explain", "claim_id": task.claim_id, "instructions_version": EXPLAINER_INSTRUCTIONS_VERSION}
    try:
        tags["source_sha256"] = source_hash(store.page(task.claim_id))
    except Exception:
        pass
    return tags


def case_id(task: DenialTask) -> str:
    return f"{task.claim_id}#L{task.line_number}#{task.group_code}-{task.carc}"


def _task_prompt(task: DenialTask) -> str:
    action = CATEGORY_TO_FIX.get(task.category) if task.category else None
    lines = [
        f"Claim: {task.claim_id}", f"Line: {task.line_number}",
        f"Denial (from the matcher): {task.group_code}-{task.carc}",
        f"Remark codes: {', '.join(task.rarcs) if task.rarcs else 'none'}",
        f"Category: {task.category or 'none'}",
        f"Required fix action: {action or 'none (category unknown)'}",
    ]
    return "\n".join(lines)


class _Run:
    """Mutable counters for one denial."""

    def __init__(self, task: DenialTask) -> None:
        self.task = task
        self.model_calls = 0
        self.tool_calls = 0
        self.tokens = 0

    def outcome(self, status: Status, terminated_by: str,
                explanation: DenialExplanation | None = None) -> AgentOutcome:
        return AgentOutcome(task=self.task, status=status, terminated_by=terminated_by,
                            model_calls=self.model_calls, tool_calls=self.tool_calls, tokens_used=self.tokens,
                            explanation=explanation)


# ---------- final-answer parsing and validation (all plain code) ----------

def _last_text(response: LLMResponse) -> str | None:
    texts = [b.text for b in response.content if isinstance(b, TextBlock)]
    return texts[-1] if texts else None


def _parse_json(text: str) -> object:
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        body = body.rsplit("```", 1)[0]
    return json.loads(body)


def _resolve_citation(raw: object, i: int, task: DenialTask, store: ContextStore, labels: dict[str, str],
                      page: str | None) -> tuple[Citation | None, list[str]]:
    where = f"citations[{i}]"
    try:
        c = Citation.model_validate(raw)
    except ValidationError as exc:
        return None, [f"{where}: {e['msg']}" for e in exc.errors()]
    if c.source == "reference_table":
        if c.span is not None:
            return None, [f"{where}: reference_table citation must not carry a span"]
        if c.ref not in labels:
            return None, [f"{where}: ref {c.ref!r} must be one of {sorted(labels)}"]
        if not c.quote.strip() or c.quote.strip().casefold() not in labels[c.ref].casefold():
            return None, [f"{where}: quote is not part of the table label for {c.ref}"]
        return c, []
    spans = store.spans(task.claim_id)
    if c.ref not in spans:
        return None, [f"{where}: unknown span path {c.ref!r}"]
    if c.ref.startswith("L") and not c.ref.startswith(f"L{task.line_number}."):
        return None, [f"{where}: span path {c.ref!r} is not on line {task.line_number}"]
    span = spans[c.ref]
    if c.span is not None and c.span != span:
        return None, [f"{where}: span does not match the remittance span at {c.ref}"]
    if c.quote != span.text:
        return None, [f"{where}: quote {c.quote!r} is not the text at {c.ref} ({span.text!r})"]
    if page is None or not span.verify(page):
        return None, [f"{where}: span at {c.ref} does not verify against the page"]
    return c.model_copy(update={"span": span}), []


def _reference_labels(task: DenialTask, tools: dict[str, Tool]) -> dict[str, str]:
    """Labels for the codes this denial may cite, read with the same read-only lookup tool."""
    labels: dict[str, str] = {}
    lookup = tools.get("lookup_reason_code")
    for prefix, code in [("carc", task.carc), *(("rarc", r) for r in task.rarcs)]:
        try:
            found = lookup.run({"code": code}) if lookup is not None else {}
        except Exception:
            found = {}
        if found.get("kind") == prefix and isinstance(found.get("label"), str):
            labels[f"{prefix}:{code}"] = found["label"]
    return labels


def validate_final(text: str | None, task: DenialTask, store: ContextStore, tools: dict[str, Tool]
                   ) -> tuple[tuple[str, list[Citation], ProposedFix] | None, list[str]]:
    """Parse and check a final answer. Returns ((explanation, citations, fix), []) or (None, errors)."""
    if text is None:
        return None, ["no text final answer"]
    try:
        data = _parse_json(text)
    except ValueError:
        return None, ["final answer is not valid JSON"]
    if not isinstance(data, dict):
        return None, ["final answer must be a JSON object"]
    errors: list[str] = []
    explanation = data.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        errors.append("explanation must be a non-empty string")
        explanation = ""
    code = f"{task.group_code}-{task.carc}"
    if explanation and code not in explanation:
        errors.append(f"explanation must name the matcher's denial code {code}")
    for r in task.rarcs:
        if explanation and r not in explanation:
            errors.append(f"explanation must name remark code {r}")

    fix = None
    try:
        fix = ProposedFix.model_validate(data.get("fix"))
    except ValidationError:
        errors.append("fix must be {\"action\": <allowed action>, \"detail\": <text>}")
    if fix is not None:
        want = CATEGORY_TO_FIX.get(task.category) if task.category else None
        if want is None:
            errors.append("the matcher gave no category, so no fix action can be checked")
        elif fix.action != want:
            errors.append(f"fix.action must be {want} for category {task.category}")
        if not fix.detail.strip():
            errors.append("fix.detail must not be empty")

    raw_citations = data.get("citations")
    citations: list[Citation] = []
    if not isinstance(raw_citations, list) or not raw_citations:
        errors.append("citations must be a non-empty list")
    else:
        try:
            page = store.page(task.claim_id)
        except KeyError:
            page = None
        labels = _reference_labels(task, tools)
        for i, raw in enumerate(raw_citations):
            c, errs = _resolve_citation(raw, i, task, store, labels, page)
            errors += errs
            if c is not None:
                citations.append(c)
        if not any(c.source == "remittance_span" for c in citations):
            errors.append("at least one remittance_span citation of the denied line is required")
    if errors:
        return None, errors
    return (explanation, citations, fix), []


# ---------- the loop ----------

def _args_key(block: ToolUseBlock) -> tuple[str, str]:
    return block.name, json.dumps(block.input, sort_keys=True, separators=(",", ":"), default=str)


def _assistant_content(response: LLMResponse) -> list:
    return list(response.content) or [TextBlock(text="(empty reply)")]


def _loop(task: DenialTask, run: _Run, client: LLMClient, tools: dict[str, Tool], store: ContextStore,
          model: str, budget: Budget, run_id: str) -> AgentOutcome:
    messages = [Message(role="user", content=[TextBlock(text=_task_prompt(task))])]
    specs = [tools[name].spec for name in sorted(tools) if name in TOOL_NAMES]
    seen: Counter[tuple[str, str]] = Counter()
    consecutive_errors = 0
    repaired = False
    while True:
        if run.model_calls >= budget.max_steps:
            return run.outcome("step_budget_exhausted", "max_steps")
        if run.tokens >= budget.max_tokens:
            return run.outcome("token_budget_exhausted", "max_tokens")
        request = LLMRequest(purpose="explain", case_id=case_id(task), model=model, system=SYSTEM_PROMPT,
                             messages=messages, tools=specs, max_tokens=budget.max_output_per_call,
                             step=run.model_calls)
        with _span("agent.step", step=run.model_calls) as step_span:
            try:
                response = client.complete(request)
            except LLMError:
                run.model_calls += 1
                step_span.set(status="llm_error")
                return run.outcome("model_error", "llm_error")
            except Exception:
                run.model_calls += 1
                step_span.set(status="client_exception")
                return run.outcome("model_error", "client_exception")
            run.model_calls += 1
            run.tokens += response.usage.input_tokens + response.usage.output_tokens
            step_span.set(stop_reason=response.stop_reason, tokens_used=run.tokens)
        if response.stop_reason in ("refusal", "max_tokens"):
            return run.outcome("model_error", response.stop_reason)

        uses = [b for b in response.content if isinstance(b, ToolUseBlock)]
        if uses:
            # Nothing runs if any requested tool is outside the two reads.
            if any(u.name not in TOOL_NAMES or u.name not in tools for u in uses):
                return run.outcome("circuit_open", "tool_not_allowed")
            results: list[ToolResultBlock] = []
            for u in uses:
                key = _args_key(u)
                if seen[key] + 1 >= budget.max_repeat_calls:
                    return run.outcome("circuit_open", "repeat_calls")
                seen[key] += 1
                with _span(f"tool.{u.name}") as tool_span:
                    try:
                        result = tools[u.name].run(dict(u.input))
                    except Exception:
                        result = {"error": "tool_failed"}
                    is_error = not isinstance(result, dict) or "error" in result
                    tool_span.set(status="error" if is_error else "ok")
                run.tool_calls += 1
                consecutive_errors = consecutive_errors + 1 if is_error else 0
                results.append(ToolResultBlock(tool_use_id=u.id, is_error=is_error,
                                               content=json.dumps(result, sort_keys=True, default=str)))
                if consecutive_errors >= budget.max_tool_errors:
                    return run.outcome("circuit_open", "tool_errors")
            messages = [*messages, Message(role="assistant", content=_assistant_content(response)),
                        Message(role="user", content=results)]
            continue

        parsed, errors = validate_final(_last_text(response), task, store, tools)
        if parsed is not None:
            text, citations, fix = parsed
            explanation = DenialExplanation(
                claim_id=task.claim_id, line_number=task.line_number, group_code=task.group_code,
                carc=task.carc, rarcs=list(task.rarcs), category=task.category, explanation=text,
                citations=citations, fix=fix, idempotency_key=idempotency_key(task),
                agent_run_id=f"{run_id}:{case_id(task)}", steps_used=run.model_calls, tokens_used=run.tokens)
            return run.outcome("completed", "final_answer", explanation)
        if repaired:
            return run.outcome("model_error", "invalid_final_answer")
        repaired = True
        feedback = "Your final answer was rejected:\n" + "\n".join(f"- {e}" for e in errors) + (
            "\nReply with only the corrected JSON object.")
        messages = [*messages, Message(role="assistant", content=_assistant_content(response)),
                    Message(role="user", content=[TextBlock(text=feedback)])]


def explain_denial(task: DenialTask, *, client: LLMClient, tools: dict[str, Tool], store: ContextStore,
                   model: str, budget: Budget = Budget(), run_id: str) -> AgentOutcome:
    """Never raises."""
    run = _Run(task)
    with span_tags(**_task_tags(task, store)), \
            _span("agent.run", claim_id=task.claim_id, line_number=task.line_number) as run_span:
        try:
            outcome = _loop(task, run, client, tools, store, model, budget, run_id)
        except Exception:  # defensive: a bug here must not crash the run
            outcome = run.outcome("model_error", "internal_error")
        run_span.set(status=outcome.status, terminated_by=outcome.terminated_by,
                     model_calls=outcome.model_calls, tool_calls=outcome.tool_calls,
                     tokens_used=outcome.tokens_used)
    return outcome


def _skipped(task: DenialTask, terminated_by: str, store: ContextStore) -> AgentOutcome:
    out = _Run(task).outcome("circuit_open", terminated_by)
    with span_tags(**_task_tags(task, store)), \
            _span("agent.run", claim_id=task.claim_id, line_number=task.line_number) as run_span:
        run_span.set(status=out.status, terminated_by=out.terminated_by, model_calls=0, tool_calls=0,
                     tokens_used=0)
    return out


def explain_denials(matches: dict[str, MatchResult], *, client: LLMClient, store: ContextStore,
                    ref: ReferenceData, model: str, proposals: ProposalStore, budget: Budget = Budget(),
                    run_id: str) -> list[AgentOutcome]:
    """One bounded agent run per matcher denial, behind a run-level breaker."""
    outcomes: list[AgentOutcome] = []
    consecutive_failures = 0
    run_tokens = 0
    for task in denial_tasks(matches):
        if consecutive_failures >= budget.run_max_consecutive_failures or run_tokens >= budget.run_max_tokens:
            outcomes.append(_skipped(task, "run_circuit_open", store))
            continue
        on = store.remit_date(task.claim_id)
        if on is None:
            outcome = _Run(task).outcome("model_error", "no_remittance")
        else:
            outcome = explain_denial(task, client=client, tools=build_tools(store, ref, on), store=store,
                                     model=model, budget=budget, run_id=run_id)
        if outcome.status == "completed" and outcome.explanation is not None:
            with span_tags(**_task_tags(task, store)), \
                    _span("proposal.create", claim_id=task.claim_id, line_number=task.line_number) as s:
                s.set(idempotency_key=proposals.add(outcome.explanation))
            consecutive_failures = 0
        else:
            consecutive_failures += 1
        run_tokens += outcome.tokens_used
        outcomes.append(outcome)
    return outcomes
