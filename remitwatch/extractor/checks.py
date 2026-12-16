"""Checks after assemble(): codes in the tables, line balance, claim totals.

A line that fails a code or balance check goes to review alone. Lines that do
not add up to the claim totals printed on the page mean a line was most
likely left out, so the whole remittance goes to review.
"""

from __future__ import annotations

import re
from decimal import Decimal

from remitwatch.extraction import ExtractedRemitLine, LineInReview, VerificationResult
from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.reply import QuotedValue, ReplyClaim
from remitwatch.extractor.values import agrees, parse_money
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


def _prove_total(qv: QuotedValue, source: str, field: str) -> tuple[Decimal | None, str | None]:
    """Value-only proof for a claim total (no span is kept; the total only feeds the line-sum check).

    The quote's text must appear at least once as a whole token on the cited line, at ANY occurrence, and the
    value must agree with it. Every whole-token match is the same text, so the same number: a mis-counted
    occurrence on a repeated value (a fully denied claim's "0.00" row) is not a reason to hold the claim.
    Field spans keep the strict occurrence rule (build.prove). Ruling: DECISIONS.md, LIVE_FAIL_RCA.md.
    """
    q = qv.quote
    if find_quote(source, q.line, q.text, 1) is None:  # first whole-token match on that line, if any
        return None, f"{field}: quote {q.text!r} not found on {q.line}"
    if not agrees("money", qv.value, q.text):
        return None, f"{field}: value {qv.value} does not match quote {q.text!r}"
    value = parse_money(qv.value)
    if value is None:
        return None, f"{field}: value {qv.value} is not an amount"
    return value, None


def check_totals(claim: ReplyClaim, source: str) -> tuple[bool, str | None]:
    """(checked, problem). Not checked when the page prints no claim totals."""
    if claim.total_billed is None or claim.total_paid is None:
        # The model must not be able to switch this check off by saying "no totals".
        if _TOTALS_ROW.search(source):
            return True, "claim totals: the page prints totals but the reply gave none"
        return False, None
    totals: dict[str, Decimal] = {}
    for name in ("total_billed", "total_paid"):
        value, problem = _prove_total(getattr(claim, name), source, name)
        if problem:
            return True, f"claim totals: {problem}"
        totals[name] = value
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
