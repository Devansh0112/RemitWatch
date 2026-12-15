"""Checks after assemble(): codes in the tables, line balance, claim totals.

A line that fails a code or balance check goes to review alone. Lines that do
not add up to the claim totals printed on the page mean a line was most
likely left out, so the whole remittance goes to review.
"""

from __future__ import annotations

import re
from decimal import Decimal

from remitwatch.extraction import ExtractedRemitLine, LineInReview, VerificationResult
from remitwatch.extractor.build import prove
from remitwatch.extractor.reply import ReplyClaim
from remitwatch.extractor.values import parse_money
from remitwatch.reference import ReferenceData, UnknownCode


def _line_problems(line: ExtractedRemitLine, ref: ReferenceData, on) -> list[str]:
    n = line.line_number
    problems: list[str] = []
    for adj in line.adjustments:
        try:
            ref.carc(adj.carc.value, on=on)
        except UnknownCode:
            problems.append(f"line {n}: unknown reason code {adj.carc.value}")
    for rarc in line.rarcs:
        try:
            ref.rarc(rarc.value, on=on)
        except UnknownCode:
            problems.append(f"line {n}: unknown remark code {rarc.value}")
    billed, paid = line.billed_amount.value, line.paid_amount.value
    adjusted = sum((a.amount.value for a in line.adjustments), Decimal("0.00"))
    if billed != paid + adjusted:
        problems.append(
            f"line {n}: does not balance, billed {billed:.2f}, "
            f"paid {paid:.2f} plus adjustments {adjusted:.2f}"
        )
    return problems


def check_lines(result: VerificationResult, ref: ReferenceData) -> VerificationResult:
    remit = result.remittance
    if remit is None:
        return result
    on = remit.remit_date.value
    ready: list[ExtractedRemitLine] = []
    in_review = list(remit.lines_in_review)
    for line in remit.lines:
        problems = _line_problems(line, ref, on)
        if problems:
            in_review.append(LineInReview(line_number=line.line_number, problems=problems))
        else:
            ready.append(line)
    if len(ready) == len(remit.lines):
        return result
    in_review.sort(key=lambda r: r.line_number)
    return result.model_copy(
        update={"remittance": remit.model_copy(update={"lines": ready, "lines_in_review": in_review})}
    )


_TOTALS_ROW = re.compile(r"\btotals?\b", re.IGNORECASE)


def check_totals(claim: ReplyClaim, source: str) -> tuple[bool, str | None]:
    """(checked, problem). Not checked when the page prints no claim totals."""
    if claim.total_billed is None or claim.total_paid is None:
        # The model must not be able to switch this check off by saying "no totals".
        if _TOTALS_ROW.search(source):
            return True, "claim totals: the page prints totals but the reply gave none"
        return False, None
    totals: dict[str, Decimal] = {}
    for name in ("total_billed", "total_paid"):
        data, problem = prove(getattr(claim, name), "money", source, name)
        if problem:
            return True, f"claim totals: {problem}"
        totals[name] = data["value"]
    for label, field, total in (
        ("billed", "billed_amount", totals["total_billed"]),
        ("paid", "paid_amount", totals["total_paid"]),
    ):
        values = [parse_money(getattr(l, field).value) for l in claim.lines]
        if any(v is None for v in values):
            return True, f"claim totals: a line's {label} amount could not be read"
        lines_sum = sum(values, Decimal("0.00"))
        if lines_sum != total:
            return True, f"claim totals: lines add up to {label} {lines_sum:.2f}, page shows {total:.2f}"
    return True, None
