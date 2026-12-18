"""verifier/totals: R-TOTALS, the claim totals check (owner Chloe (SWE-C)).

Moved from extractor/checks.py check_totals (E12) with its semantics: exact (0.01 fails), and a total is proven
by VALUE only. Its quote text must appear as a whole token on the cited line at any occurrence
(`find_quote(page, line, text, 1)`), the value must agree with it, and no span is kept (CLM-0027 ruling,
DECISIONS.md). A quote the page prints signed (-x, x-, (x)) does not prove it (Span.signed_in, C->A review #1).
Field spans keep the strict occurrence rule (SPAN-NOT-FOUND).

Fires when: the page prints a totals row but the reply gave a null total (`claim.totals`); a total fails its
value-only proof (`claim.total_<x>`, expected None); the line amounts do not add up to a proven total (expected =
the line sum, found = the total), or a line amount cannot be read (expected None; fail closed, as before).
"""

from __future__ import annotations

import re
from decimal import Decimal

from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.reply import QuotedValue
from remitwatch.extractor.values import agrees, parse_money
from remitwatch.verifier.models import Finding, RuleInput

_TOTALS_ROW = re.compile(r"\btotals?\b", re.IGNORECASE)


def _proven(qv: QuotedValue, page: str) -> Decimal | None:
    q = qv.quote
    if (span := find_quote(page, q.line, q.text, 1)) is None or span.signed_in(page):
        return None
    if not agrees("money", qv.value, q.text):
        return None
    return parse_money(qv.value)


def _finding(field: str, expected: str | None, found: str | None) -> Finding:
    return Finding(field=field, rule_id="R-TOTALS", expected=expected, found=found, source_span=None)


def r_totals(inp: RuleInput) -> list[Finding]:
    claim = inp.reply
    if claim is None:
        return []
    if claim.total_billed is None or claim.total_paid is None:
        # The model must not be able to switch this check off by saying "no totals".
        return [_finding("claim.totals", None, None)] if _TOTALS_ROW.search(inp.page) else []
    out: list[Finding] = []
    for name, line_field in (("total_billed", "billed_amount"), ("total_paid", "paid_amount")):
        qv: QuotedValue = getattr(claim, name)
        field = f"claim.{name}"
        total = _proven(qv, inp.page)
        if total is None:
            out.append(_finding(field, None, qv.value))
            continue
        values = [parse_money(getattr(line, line_field).value) for line in claim.lines]
        if any(v is None for v in values):
            out.append(_finding(field, None, qv.value))
            continue
        lines_sum = sum(values, Decimal("0.00"))
        if lines_sum != total:
            out.append(_finding(field, f"{lines_sum:.2f}", qv.value))
    return out
