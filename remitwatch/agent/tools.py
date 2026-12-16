"""The explainer's two read-only tools (PLAN section 3.6; owner SWE-C). WP-0 stubs.

No write tools exist (non-negotiable 3).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from remitwatch.extraction import ExtractedRemittance, Span
from remitwatch.llm.types import ToolSpec
from remitwatch.matcher import MatchResult
from remitwatch.models import Claim
from remitwatch.reference import ReferenceData

TOOL_NAMES = frozenset({"get_claim_context", "lookup_reason_code"})


class ContextStore:
    def __init__(self, claims: dict[str, Claim], matches: dict[str, MatchResult],
                 remittances: dict[str, ExtractedRemittance], pages: dict[str, str]) -> None:
        raise NotImplementedError("WP-C")

    def page(self, claim_id: str) -> str:
        raise NotImplementedError("WP-C")

    def spans(self, claim_id: str) -> dict[str, Span]:
        """Paths: claim_id, payer_claim_control_number, L{n}.cpt, L{n}.billed_amount, L{n}.paid_amount,
        L{n}.allowed_amount, L{n}.adj{j}.group_code|carc|amount, L{n}.rarc{j}."""
        raise NotImplementedError("WP-C")


def get_claim_context(store: ContextStore, claim_id: str) -> dict:
    """Keys exactly {"claim_id","payer_id","date_of_service","submitted_date","prior_auth_number","lines",
    "match","spans"}; lines: cpt, icd10, modifiers, units, billed_amount; NO patient_ref/name/dob/member_id/npi;
    unknown -> {"error": "not_found"}."""
    raise NotImplementedError("WP-C")


def lookup_reason_code(ref: ReferenceData, code: str, on: date) -> dict:
    """{"code","kind":"carc","label","category"} | {"code","kind":"rarc","rarc_kind","label"}
    | {"code","kind":"not_found"}."""
    raise NotImplementedError("WP-C")


@dataclass(frozen=True)
class Tool:
    name: str
    read_only: Literal[True]
    spec: ToolSpec
    run: Callable[[dict], dict]


def build_tools(store: ContextStore, ref: ReferenceData, on: date) -> dict[str, Tool]:
    """Exactly TOOL_NAMES."""
    raise NotImplementedError("WP-C")
