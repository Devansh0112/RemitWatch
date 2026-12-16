"""The explainer's two read-only tools (PLAN section 3.6; owner SWE-C).

No write tools exist (non-negotiable 3). Both tools return plain JSON-ready dicts and never raise on bad
input: an unknown claim is {"error": "not_found"}, bad arguments are {"error": "bad_arguments"}.
get_claim_context returns only allowlisted keys: no patient_ref, name, DOB, member id, NPI or page text.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from remitwatch.extraction import Extracted, ExtractedRemittance, Span
from remitwatch.llm.types import ToolSpec
from remitwatch.matcher import MatchResult
from remitwatch.models import Claim
from remitwatch.reference import ReferenceData, UnknownCode

TOOL_NAMES = frozenset({"get_claim_context", "lookup_reason_code"})

_CLAIM_KEYS = ("claim_id", "payer_id", "date_of_service", "submitted_date", "prior_auth_number")
_LINE_KEYS = ("line_number", "cpt", "icd10", "modifiers", "units", "billed_amount")


def _span_of(value: Extracted | None) -> Span | None:
    return value.proof if value is not None and isinstance(value.proof, Span) else None


class ContextStore:
    """Read-only view over one run's inputs. Span paths use 1-based adjustment/remark indexes."""

    def __init__(self, claims: dict[str, Claim], matches: dict[str, MatchResult],
                 remittances: dict[str, ExtractedRemittance], pages: dict[str, str]) -> None:
        self._claims = dict(claims)
        self._matches = dict(matches)
        self._remittances = dict(remittances)
        self._pages = dict(pages)

    def page(self, claim_id: str) -> str:
        return self._pages[claim_id]

    def match(self, claim_id: str) -> MatchResult | None:
        return self._matches.get(claim_id)

    def matches(self) -> dict[str, MatchResult]:
        return dict(self._matches)

    def remit_date(self, claim_id: str) -> date | None:
        rem = self._remittances.get(claim_id)
        return None if rem is None else rem.remit_date.value

    def spans(self, claim_id: str) -> dict[str, Span]:
        """Paths: claim_id, payer_claim_control_number, L{n}.cpt, L{n}.billed_amount, L{n}.paid_amount,
        L{n}.allowed_amount, L{n}.adj{j}.group_code|carc|amount, L{n}.rarc{j}."""
        rem = self._remittances.get(claim_id)
        if rem is None:
            return {}
        found: dict[str, Extracted | None] = {
            "claim_id": rem.claim_id, "payer_claim_control_number": rem.payer_claim_control_number}
        for line in rem.lines:
            n = f"L{line.line_number}"
            for field in ("cpt", "billed_amount", "paid_amount", "allowed_amount"):
                found[f"{n}.{field}"] = getattr(line, field)
            for j, adj in enumerate(line.adjustments, start=1):
                for field in ("group_code", "carc", "amount"):
                    found[f"{n}.adj{j}.{field}"] = getattr(adj, field)
            for j, rarc in enumerate(line.rarcs, start=1):
                found[f"{n}.rarc{j}"] = rarc
        return {path: s for path, v in found.items() if (s := _span_of(v)) is not None}


def get_claim_context(store: ContextStore, claim_id: str) -> dict:
    """Keys exactly {"claim_id","payer_id","date_of_service","submitted_date","prior_auth_number","lines",
    "match","spans"}; lines: cpt, icd10, modifiers, units, billed_amount; NO patient_ref/name/dob/member_id/npi;
    unknown -> {"error": "not_found"}."""
    claim = store._claims.get(claim_id)
    if claim is None:
        return {"error": "not_found"}
    data = claim.model_dump(mode="json")
    match = store.match(claim_id)
    return {
        **{k: data[k] for k in _CLAIM_KEYS},
        "lines": [{k: line[k] for k in _LINE_KEYS} for line in data["lines"]],
        "match": None if match is None else match.model_dump(mode="json"),
        "spans": {path: s.text for path, s in store.spans(claim_id).items()},
    }


def lookup_reason_code(ref: ReferenceData, code: str, on: date) -> dict:
    """{"code","kind":"carc","label","category"} | {"code","kind":"rarc","rarc_kind","label"}
    | {"code","kind":"not_found"}."""
    try:
        c = ref.carc(code, on=on)
        return {"code": code, "kind": "carc", "label": c.label, "category": c.category}
    except UnknownCode:
        pass
    try:
        r = ref.rarc(code, on=on)
        return {"code": code, "kind": "rarc", "rarc_kind": r.kind, "label": r.label}
    except UnknownCode:
        return {"code": code, "kind": "not_found"}


@dataclass(frozen=True)
class Tool:
    name: str
    read_only: Literal[True]
    spec: ToolSpec
    run: Callable[[dict], dict]


def _string_arg(args: dict, key: str) -> str | None:
    if not isinstance(args, dict) or set(args) != {key} or not isinstance(args[key], str):
        return None
    return args[key]


def _schema(key: str, description: str) -> dict:
    return {"type": "object", "properties": {key: {"type": "string", "description": description}},
            "required": [key], "additionalProperties": False}


def build_tools(store: ContextStore, ref: ReferenceData, on: date) -> dict[str, Tool]:
    """Exactly TOOL_NAMES. `on` is the remittance date used for reference-table validity windows."""

    def run_context(args: dict) -> dict:
        claim_id = _string_arg(args, "claim_id")
        return {"error": "bad_arguments"} if claim_id is None else get_claim_context(store, claim_id)

    def run_lookup(args: dict) -> dict:
        code = _string_arg(args, "code")
        return {"error": "bad_arguments"} if code is None else lookup_reason_code(ref, code, on)

    registry = {
        "get_claim_context": Tool(
            name="get_claim_context", read_only=True, run=run_context,
            spec=ToolSpec(name="get_claim_context",
                          description="Read the submitted claim, the matcher's result and the remittance "
                                      "span texts (by span path) for one claim id. Read-only.",
                          input_schema=_schema("claim_id", "Claim id such as CLM-0003"))),
        "lookup_reason_code": Tool(
            name="lookup_reason_code", read_only=True, run=run_lookup,
            spec=ToolSpec(name="lookup_reason_code",
                          description="Look up a CARC or RARC code in the versioned reference tables. "
                                      "Returns its label (and category for a CARC). Read-only.",
                          input_schema=_schema("code", "A CARC such as 197 or a RARC such as M80"))),
    }
    assert set(registry) == TOOL_NAMES
    return registry
