"""Explainer data contracts (PLAN section 3.6; owner SWE-C).

Contract body = the types and constants below. The two functions are WP-0 stubs that C implements.
The model never supplies group/carc/category: code copies them from the DenialTask (non-negotiable 1).
"""

from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import Field

from remitwatch.extraction import Span
from remitwatch.matcher import MatchResult
from remitwatch.models import CarcCode, DenialCategory, GroupCode, RarcCode, _Strict

Status = Literal["completed", "step_budget_exhausted", "token_budget_exhausted", "circuit_open", "model_error"]
FixAction = Literal[
    "retro_auth_or_appeal", "correct_dx_resubmit_or_appeal", "appeal_with_filing_proof",
    "no_action_confirm_original", "corrected_claim_modifier_25", "add_provider_id_resubmit",
    "fix_dx_corrected_claim", "reverify_eligibility_rebill",
]
CATEGORY_TO_FIX: dict[DenialCategory, FixAction] = {
    "prior_auth": "retro_auth_or_appeal",
    "medical_necessity": "correct_dx_resubmit_or_appeal",
    "timely_filing": "appeal_with_filing_proof",
    "duplicate": "no_action_confirm_original",
    "bundling": "corrected_claim_modifier_25",
    "missing_info": "add_provider_id_resubmit",
    "coding_mismatch": "fix_dx_corrected_claim",
    "eligibility": "reverify_eligibility_rebill",
}
EXPLAINER_INSTRUCTIONS_VERSION = "2026-12-15.e1"


class DenialTask(_Strict):
    claim_id: str
    line_number: int
    group_code: GroupCode
    carc: CarcCode
    rarcs: list[RarcCode]
    category: DenialCategory | None


class Citation(_Strict):
    source: Literal["remittance_span", "reference_table"]
    ref: str
    quote: str
    span: Span | None = None
    # remittance_span: ref is a span path, span required, span.text == quote, span.verify(page) is True
    # reference_table: ref == f"carc:{task.carc}" or f"rarc:{r}" for r in task.rarcs; span None


class ProposedFix(_Strict):
    action: FixAction
    detail: str


class DenialExplanation(_Strict):
    claim_id: str
    line_number: int
    group_code: GroupCode
    carc: CarcCode
    rarcs: list[RarcCode]
    category: DenialCategory | None
    explanation: str
    citations: list[Citation] = Field(min_length=1)
    fix: ProposedFix
    status: Literal["pending_approval"] = "pending_approval"
    idempotency_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    agent_run_id: str
    steps_used: int
    tokens_used: int


class AgentOutcome(_Strict):
    task: DenialTask
    status: Status
    terminated_by: str
    model_calls: int
    tool_calls: int
    tokens_used: int
    explanation: DenialExplanation | None


class Budget(_Strict, frozen=True):
    max_steps: int = 6
    max_tokens: int = 20_000         # per denial, input + output (Tech Lead ruling I2: thinking counts)
    max_output_per_call: int = 4096
    max_tool_errors: int = 2
    max_repeat_calls: int = 2
    run_max_consecutive_failures: int = 3
    run_max_tokens: int = 180_000    # 9 denials x 20_000


def idempotency_key(task: DenialTask) -> str:
    """sha256(f"{claim_id}|{line_number}|{group_code}|{carc}|{EXPLAINER_INSTRUCTIONS_VERSION}").hexdigest()"""
    raw = f"{task.claim_id}|{task.line_number}|{task.group_code}|{task.carc}|{EXPLAINER_INSTRUCTIONS_VERSION}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def denial_tasks(matches: dict[str, MatchResult]) -> list[DenialTask]:
    """One per MatchedDenial, sorted (claim_id, line_number, index).

    Every field comes from the matcher's result (non-negotiable 1). rarcs = the line's supplemental remarks
    (alerts never explain a denial); category = the table's category for the CARC (may be None).
    """
    keyed = [
        ((claim_id, line.line_number, i), DenialTask(
            claim_id=claim_id, line_number=line.line_number, group_code=d.group_code, carc=d.carc,
            rarcs=list(line.remarks), category=d.category))
        for claim_id, result in matches.items()
        for line in result.lines
        for i, d in enumerate(line.denials)
    ]
    return [task for _, task in sorted(keyed, key=lambda kt: kt[0])]
