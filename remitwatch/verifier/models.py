"""Verifier contract types (PLAN section 2, frozen after verifier/contracts).

Extraction BUILDS, the verifier DECIDES: every rule reads a RuleInput and returns Findings. Plain code only;
no LLM import anywhere in this package (non-negotiable 1).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, model_validator

from remitwatch.extraction import ExtractedRemittance, Span
from remitwatch.extractor.reply import ReplyClaim
from remitwatch.reference import ReferenceData

VERIFIER_VERSION = "2026-12-17.1"

RuleId = Literal[
    "SPAN-MISSING", "SPAN-NOT-FOUND", "SPAN-MISMATCH", "SPAN-OFFSET", "SPAN-ADJ-LINE", "CODE-CARC", "CODE-RARC",
    "CODE-GROUP", "CODE-PAYER", "R-ORDER", "R-SWAP", "R-CONTRACTUAL", "R-BALANCE", "R-TOTALS", "R-COVERAGE",
    "R-DENIED-CARC", "EXTRACT-FAILED", "DUP-CLAIM", "SCHEMA",
]
RULE_IDS: frozenset[str] = frozenset(get_args(RuleId))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Finding(_Strict):
    # dotted: "remit_date", "payer_id", "lines.2.paid_amount", "lines.2.adjustments.0.carc", "claim.total_paid", "*"
    # lines.N = 1-based line number (reply order); adjustments.i / rarcs.i = 0-based index
    field: str
    rule_id: RuleId
    expected: str | None  # money as 2-dp string; CODE-*: "code in <table> version <v> valid on <YYYY-MM-DD>"
    found: str | None  # extracted text byte-for-byte (codes never normalised)
    source_span: Span | None  # extraction.Span when the value was located on the page, else None


def finding_key(f: Finding) -> tuple[str, str, bool, str]:
    """Sort key (field, rule_id, found); None sorts before any string."""
    return (f.field, f.rule_id, f.found is not None, f.found or "")


class VerifierResult(_Strict):
    claim_id: str
    source_sha256: str
    verifier_version: str
    status: Literal["pass", "review"]
    findings: list[Finding]

    @model_validator(mode="after")
    def _invariants(self) -> VerifierResult:
        if (self.status == "pass") != (self.findings == []):
            raise ValueError("status is 'pass' iff findings is empty")
        keys = [finding_key(f) for f in self.findings]
        if keys != sorted(keys):
            raise ValueError("findings must be sorted by (field, rule_id, found)")
        dumps = [f.model_dump_json() for f in self.findings]
        if len(set(dumps)) != len(dumps):
            raise ValueError("findings hold an exact duplicate")
        return self


class CoverageWindow(_Strict):  # no member_id, no names
    payer_id: str
    start: date
    end: date | None


class ClaimContext(_Strict):
    claim_id: str
    date_of_service: date
    coverages: list[CoverageWindow]


@dataclass(frozen=True)
class RuleInput:
    claim_id: str
    page: str
    reply: ReplyClaim | None
    remittance: ExtractedRemittance | None
    assembly_problems: tuple[str, ...]
    remit_date: date | None  # date.fromisoformat(reply.remit_date.value), None if unparseable
    payer_id: str | None
    context: ClaimContext | None
    ref: ReferenceData


Rule = Callable[[RuleInput], list[Finding]]
