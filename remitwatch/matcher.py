"""Deterministic denial matcher.

Reads a plain Remittance and the reference tables, applies the fixed rules in
docs/design/denial-matcher.md, and returns a MatchResult. No LLM, no clock,
no globals: the tables arrive only as the `ref` argument.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from remitwatch.models import (
    Adjustment,
    CarcCode,
    ClaimStatus,
    DenialCategory,
    GroupCode,
    Money,
    RarcCode,
    Remittance,
    RemitLine,
    _Strict,
)
from remitwatch.reference import ReferenceData, UnknownCode

DENIAL_GROUPS = frozenset({"CO", "OA", "PI"})
CONTRACT_DISCOUNT = "45"
HELD_BY_EXTRACTION = "held for review by extraction"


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
    # Rule 2: look up every code first, denial or not, and never guess past an unknown one.
    carcs, rarcs, unknown = [], [], []
    for a in line.adjustments:
        try:
            carcs.append(ref.carc(a.carc, on=on))
        except UnknownCode:
            unknown.append(f"unknown reason code {a.carc}")
    for code in line.rarcs:
        try:
            rarcs.append(ref.rarc(code, on=on))
        except UnknownCode:
            unknown.append(f"unknown remark code {code}")
    if unknown:
        return UnmatchedLine(line_number=line.line_number, reason=", ".join(unknown))

    # Rule 3: denials, with the category the table gives (blank when it gives none).
    denials = [
        MatchedDenial(group_code=a.group_code, carc=a.carc, amount=a.amount, category=info.category)
        for a, info in zip(line.adjustments, carcs)
        if is_denial(a)
    ]
    # Rule 4: supplemental remarks explain the line's denials as a set. Alerts never do.
    remarks = [r.code for r in rarcs if r.kind == "supplemental"]
    alerts = [r.code for r in rarcs if r.kind == "alert"]
    # Rule 5: the patient owes the sum of the PR adjustments.
    owed = sum((a.amount for a in line.adjustments if a.group_code == "PR"), Decimal("0.00"))
    return MatchedLine(
        line_number=line.line_number, denials=denials, remarks=remarks,
        alerts=alerts, patient_responsibility=owed,
    )


def match_remittance(remittance: Remittance, ref: ReferenceData) -> MatchResult:
    """Match one remittance against the tables passed in. Pure: same input, same answer."""
    held = [UnmatchedLine(line_number=n, reason=HELD_BY_EXTRACTION) for n in remittance.lines_in_review]

    # Rule 1: the payer gives the appeal window. Unknown payer holds every ready line.
    try:
        payer = ref.payer(remittance.payer_id)
    except UnknownCode:
        reason = f"unknown payer {remittance.payer_id}"
        unmatched = [UnmatchedLine(line_number=l.line_number, reason=reason) for l in remittance.lines]
        return MatchResult(
            claim_id=remittance.claim_id, status="waiting_on_review", appeal_deadline=None,
            table_versions=ref.versions, lines=[],
            lines_not_matched=sorted(unmatched + held, key=lambda u: u.line_number),
        )

    # Rules 2 to 5, line by line.
    matched: list[MatchedLine] = []
    unmatched = list(held)
    for line in remittance.lines:
        result = match_line(line, ref, remittance.remit_date)
        (matched if isinstance(result, MatchedLine) else unmatched).append(result)

    # Rule 6: status. Any unchecked line means the claim is not settled.
    denied = [m for m in matched if m.denials]
    if unmatched:
        status = "waiting_on_review"
    elif len(denied) == len(matched):
        status = "denied"
    elif denied:
        status = "partially_paid"
    else:
        status = "paid"

    # Rule 7: the clock on a denial already found is running, even while waiting on review.
    deadline = remittance.remit_date + timedelta(days=payer.appeal_window_days) if denied else None

    return MatchResult(
        claim_id=remittance.claim_id, status=status, appeal_deadline=deadline,
        table_versions=ref.versions, lines=matched,
        lines_not_matched=sorted(unmatched, key=lambda u: u.line_number),
    )
