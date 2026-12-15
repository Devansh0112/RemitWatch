"""Deterministic denial matcher.

Reads a plain Remittance and the reference tables, applies the fixed rules in
docs/design/denial-matcher.md, and returns a MatchResult. No LLM, no clock,
no globals: the tables arrive only as the `ref` argument.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from remitwatch.models import (
    Adjustment,
    CarcCode,
    ClaimStatus,
    DenialCategory,
    GroupCode,
    Money,
    RarcCode,
    RemitLine,
    _Strict,
)
from remitwatch.reference import ReferenceData

DENIAL_GROUPS = frozenset({"CO", "OA", "PI"})
CONTRACT_DISCOUNT = "45"


class MatchedDenial(_Strict):
    group_code: GroupCode
    carc: CarcCode
    amount: Money
    category: DenialCategory | None  # blank when the table gives the code no category


class MatchedLine(_Strict):
    line_number: int
    denials: list[MatchedDenial]
    remarks: list[RarcCode]  # supplemental; explain the line's denials as a set
    alerts: list[RarcCode]   # notices; never explain a denial
    patient_responsibility: Money


class UnmatchedLine(_Strict):
    line_number: int
    reason: str


class MatchResult(_Strict):
    claim_id: str
    status: ClaimStatus
    appeal_deadline: date | None
    table_versions: dict[str, str]
    lines: list[MatchedLine]
    lines_not_matched: list[UnmatchedLine]


def is_denial(adj: Adjustment) -> bool:
    """Rule 3: CO, OA or PI with any reason code except 45. PR and CR never."""
    return adj.group_code in DENIAL_GROUPS and adj.carc != CONTRACT_DISCOUNT


def match_line(line: RemitLine, ref: ReferenceData, on: date) -> MatchedLine | UnmatchedLine:
    """Rules 2 to 5 for one ready line."""
    denials = [
        MatchedDenial(
            group_code=a.group_code, carc=a.carc, amount=a.amount,
            category=ref.carc(a.carc, on=on).category,
        )
        for a in line.adjustments
        if is_denial(a)
    ]
    remarks: list[str] = []
    alerts: list[str] = []
    for code in line.rarcs:
        (alerts if ref.rarc(code, on=on).kind == "alert" else remarks).append(code)
    owed = sum((a.amount for a in line.adjustments if a.group_code == "PR"), Decimal("0.00"))
    return MatchedLine(
        line_number=line.line_number, denials=denials, remarks=remarks,
        alerts=alerts, patient_responsibility=owed,
    )
