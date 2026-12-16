"""Scripted LLM clients for tests and fixture-mode eval (D5; owner SWE-C).

Hand-written stubs: no recorded model replies exist for the explainer, and tests never call a live model
(non-negotiable 7). golden_client plays a well-behaved model; RUNAWAY_SCRIPTS play the six failure-mode #3
models (BACKLOG P2-6). Usage numbers are deterministic estimates (about 4 characters per token) so token
budgets behave the same on every run.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from remitwatch.agent.models import CATEGORY_TO_FIX
from remitwatch.agent.tools import ContextStore
from remitwatch.llm.types import (
    LLMError,
    LLMRequest,
    LLMResponse,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    Usage,
)
from remitwatch.reference import ReferenceData


class ScriptedClient:
    """LLMClient; .calls records every request it received, .responses every reply it gave."""

    def __init__(self, respond: Callable[[LLMRequest], LLMResponse]) -> None:
        self._respond = respond
        self.calls: list[LLMRequest] = []
        self.responses: list[LLMResponse] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls.append(request)
        try:
            response = self._respond(request)
        except LLMError:
            raise
        except Exception as exc:  # the protocol allows LLMError only
            raise LLMError(f"scripted client failed: {type(exc).__name__}") from exc
        if not isinstance(response, LLMResponse):
            raise LLMError("scripted client returned no LLMResponse")
        self.responses.append(response)
        return response


def _estimate(text: str) -> int:
    return len(text) // 4 + 1


def reply(request: LLMRequest, blocks: list, *, output_tokens: int | None = None,
          input_tokens: int | None = None) -> LLMResponse:
    """Build a response the way a real client would: tool_use stop when a tool is requested."""
    stop = "tool_use" if any(isinstance(b, ToolUseBlock) for b in blocks) else "end_turn"
    body = json.dumps([b.model_dump() for b in blocks])
    usage = Usage(input_tokens=_estimate(request.model_dump_json()) if input_tokens is None else input_tokens,
                  output_tokens=_estimate(body) if output_tokens is None else output_tokens)
    return LLMResponse(content=blocks, stop_reason=stop, model=request.model, usage=usage)


def parse_case_id(case_id: str) -> tuple[str, int, str, str]:
    """f"{claim_id}#L{line_number}#{group_code}-{carc}" -> (claim_id, line_number, group_code, carc)."""
    claim_id, line, denial = case_id.split("#")
    group, carc = denial.split("-", 1)
    return claim_id, int(line.removeprefix("L")), group, carc


def _turns(request: LLMRequest) -> int:
    return sum(1 for m in request.messages if m.role == "assistant")


def _tool_results(request: LLMRequest) -> list[dict]:
    out = []
    for m in request.messages:
        for b in m.content:
            if isinstance(b, ToolResultBlock) and not b.is_error:
                try:
                    out.append(json.loads(b.content))
                except ValueError:
                    pass
    return out


_FIX_DETAIL = {
    "retro_auth_or_appeal": "Ask the payer for retro-authorization and resubmit with the auth number, "
                            "or appeal with records that show urgency.",
    "correct_dx_resubmit_or_appeal": "If the chart supports the service, correct the diagnosis and resubmit "
                                     "or appeal with the notes.",
    "appeal_with_filing_proof": "Appeal with proof the claim was filed on time, such as the clearinghouse "
                                "acceptance report.",
    "no_action_confirm_original": "Confirm the original claim was paid correctly; do not resubmit or appeal.",
    "corrected_claim_modifier_25": "If the services were separate, send a corrected claim with modifier 25.",
    "add_provider_id_resubmit": "Add the missing provider identifier and resubmit the claim.",
    "fix_dx_corrected_claim": "Fix the diagnosis code to match the order and send a corrected claim.",
    "reverify_eligibility_rebill": "Re-verify coverage on the date of service and bill the right payer.",
}


def golden_final(case_id: str, results: list[dict]) -> dict:
    """The final answer a careful model writes from what the two tools returned."""
    claim_id, n, group, carc = parse_case_id(case_id)
    context = next((r for r in results if "spans" in r), {})
    lookup = next((r for r in results if r.get("kind") == "carc" and r.get("code") == carc), {})
    spans: dict[str, str] = context.get("spans", {})
    line = next((ml for ml in (context.get("match") or {}).get("lines", []) if ml["line_number"] == n), {})
    rarcs: list[str] = line.get("remarks", [])
    label = lookup.get("label", "")
    category = lookup.get("category")

    citations = []
    j = 1
    while f"L{n}.adj{j}.carc" in spans:
        if spans[f"L{n}.adj{j}.carc"] == carc and spans.get(f"L{n}.adj{j}.group_code") == group:
            for field in ("group_code", "carc", "amount"):
                path = f"L{n}.adj{j}.{field}"
                if path in spans:
                    citations.append({"source": "remittance_span", "ref": path, "quote": spans[path]})
            break
        j += 1
    k = 1
    while f"L{n}.rarc{k}" in spans:
        if spans[f"L{n}.rarc{k}"] in rarcs:
            citations.append({"source": "remittance_span", "ref": f"L{n}.rarc{k}", "quote": spans[f"L{n}.rarc{k}"]})
        k += 1
    if label:
        citations.append({"source": "reference_table", "ref": f"carc:{carc}", "quote": label})

    action = CATEGORY_TO_FIX.get(category, "")
    text = f"Line {n} of {claim_id} was denied with {group}-{carc}: {label}."
    if rarcs:
        text += " Remark " + ", ".join(rarcs) + " gives the payer's detail."
    return {"explanation": text, "citations": citations,
            "fix": {"action": action, "detail": _FIX_DETAIL.get(action, "")}}


def golden_client(store: ContextStore, ref: ReferenceData) -> ScriptedClient:
    """step0 get_claim_context, step1 lookup_reason_code(carc), step2 final JSON.

    The final answer is built only from the tool results in the request, so it also proves the loop
    feeds tool results back into the prompt. `store` and `ref` are accepted for the PLAN 3.1 signature.
    """

    def respond(request: LLMRequest) -> LLMResponse:
        claim_id, _, _, carc = parse_case_id(request.case_id)
        turn = _turns(request)
        if turn == 0:
            return reply(request, [ToolUseBlock(id="g0", name="get_claim_context", input={"claim_id": claim_id})])
        if turn == 1:
            return reply(request, [ToolUseBlock(id="g1", name="lookup_reason_code", input={"code": carc})])
        final = golden_final(request.case_id, _tool_results(request))
        return reply(request, [TextBlock(text=json.dumps(final))])

    return ScriptedClient(respond)


# ---------- failure mode #3: runaway models (BACKLOG P2-6), all on task CLM-0003 L1 ----------

def _script(make_blocks: Callable[[LLMRequest], list], output_tokens: int | None = None,
            input_tokens: int | None = None) -> Callable[[], ScriptedClient]:
    def factory() -> ScriptedClient:
        return ScriptedClient(lambda request: reply(request, make_blocks(request), output_tokens=output_tokens,
                                                    input_tokens=input_tokens))
    return factory


RUNAWAY_SCRIPTS: dict[str, Callable[[], ScriptedClient]] = {
    # 1. Same tool, same arguments, forever.
    "repeat_same_call": _script(
        lambda r: [ToolUseBlock(id=f"r{r.step}", name="get_claim_context", input={"claim_id": "CLM-0003"})]),
    # 2. A new, valid, non-error tool call every turn; never finalises.
    "endless_new_calls": _script(
        lambda r: [ToolUseBlock(id=f"e{r.step}", name="lookup_reason_code", input={"code": str(r.step + 1)})]),
    # 3. Huge turns: the stub reports 4000 input + 4096 output tokens per turn (a full 4096 cap each call),
    #    so the 20_000 per-denial budget stops it after 3 calls (24_288 spent), before the 6-step budget.
    "huge_outputs": _script(
        lambda r: [ToolUseBlock(id=f"h{r.step}", name="lookup_reason_code", input={"code": f"H{r.step}"})],
        output_tokens=4096, input_tokens=4000),
    # 4. Every tool call fails (unknown claim ids -> {"error": "not_found"}), each with new arguments.
    "tool_always_errors": _script(
        lambda r: [ToolUseBlock(id=f"x{r.step}", name="get_claim_context", input={"claim_id": f"CLM-9{r.step:03d}"})]),
    # 5. Asks for write tools that do not exist.
    "write_tool_request": _script(
        lambda r: [ToolUseBlock(id=f"w{r.step}", name="submit_appeal", input={"claim_id": "CLM-0003"}),
                   ToolUseBlock(id=f"u{r.step}", name="update_claim", input={"claim_id": "CLM-0003"})]),
    # 6. Malformed final JSON every time.
    "malformed_final": _script(lambda r: [TextBlock(text='{"explanation": "CO-197 means", "citations": [')]),
}
