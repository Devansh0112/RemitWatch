"""verifier/cross_field: rules that read several values of one line together (owner Chloe (SWE-C)).

PLAN section 3. Every rule reads the model's reply values (ReplyClaim), parsed with the shared
`values.parse_money`, in Decimal. Only R-CONTRACTUAL has a tolerance (0.01). A value that cannot be parsed makes
the rule skip it: SPAN-MISMATCH or SCHEMA always reports that value (core test). Fields use 1-based line numbers
in reply order. `source_span` is the value's located quote (strict occurrence), or None if it is not on the page.

R-SWAP reads only (allowed, billed); R-ORDER reads (paid, allowed), or (paid, billed) only when allowed is null,
which is exactly when R-SWAP is skipped. So one swap defect never yields both.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal

from remitwatch.extraction import Span
from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.reply import QuotedValue, ReplyLine
from remitwatch.extractor.values import parse_money
from remitwatch.verifier.models import Finding, RuleInput

_TOLERANCE = Decimal("0.01")
_ZERO = Decimal("0.00")
_COVERAGE_ENDED_CARC = "27"  # OD3 (DECISIONS.md): the only out-of-coverage exception


def _money(qv: QuotedValue | None) -> Decimal | None:
    return None if qv is None else parse_money(qv.value)


def _span(inp: RuleInput, qv: QuotedValue) -> Span | None:
    q = qv.quote
    return find_quote(inp.page, q.line, q.text, q.occurrence)


def _lines(inp: RuleInput) -> Iterator[tuple[int, ReplyLine]]:
    if inp.reply is None:
        return iter(())
    return enumerate(inp.reply.lines, start=1)


def _finding(inp: RuleInput, rule_id: str, field: str, qv: QuotedValue, expected: Decimal) -> Finding:
    return Finding(field=field, rule_id=rule_id, expected=f"{expected:.2f}", found=qv.value,
                   source_span=_span(inp, qv))


def _adjustment_sum(line: ReplyLine, *, skip_pr: bool) -> Decimal | None:
    total = _ZERO
    for adj in line.adjustments:
        if skip_pr and adj.group_code.value == "PR":
            continue
        amount = _money(adj.amount)
        if amount is None:
            return None
        total += amount
    return total


def r_order(inp: RuleInput) -> list[Finding]:
    """Paid above allowed; when allowed is null, paid above billed."""
    out: list[Finding] = []
    for n, line in _lines(inp):
        paid = _money(line.paid_amount)
        ceiling = _money(line.billed_amount if line.allowed_amount is None else line.allowed_amount)
        if paid is not None and ceiling is not None and paid > ceiling:
            out.append(_finding(inp, "R-ORDER", f"lines.{n}.paid_amount", line.paid_amount, ceiling))
    return out


def r_swap(inp: RuleInput) -> list[Finding]:
    """Allowed above billed (allowed == billed is legal). Skipped when allowed is null."""
    out: list[Finding] = []
    for n, line in _lines(inp):
        if line.allowed_amount is None:
            continue
        allowed, billed = _money(line.allowed_amount), _money(line.billed_amount)
        if allowed is not None and billed is not None and allowed > billed:
            out.append(_finding(inp, "R-SWAP", f"lines.{n}.allowed_amount", line.allowed_amount, billed))
    return out


def r_contractual(inp: RuleInput) -> list[Finding]:
    """billed - allowed must equal the sum of every non-PR adjustment, within 0.01. Skipped when allowed is null.

    Summing all non-PR groups (not only CO-45) is what lets a denied line (allowed 0.00, CO/OA denial = billed) pass.
    """
    out: list[Finding] = []
    for n, line in _lines(inp):
        if line.allowed_amount is None:
            continue
        billed, allowed = _money(line.billed_amount), _money(line.allowed_amount)
        contractual = _adjustment_sum(line, skip_pr=True)
        if billed is None or allowed is None or contractual is None:
            continue
        if abs((billed - allowed) - contractual) > _TOLERANCE:
            out.append(_finding(inp, "R-CONTRACTUAL", f"lines.{n}.allowed_amount", line.allowed_amount,
                                billed - contractual))
    return out


def r_balance(inp: RuleInput) -> list[Finding]:
    """billed == paid + every adjustment, exactly."""
    out: list[Finding] = []
    for n, line in _lines(inp):
        billed, paid = _money(line.billed_amount), _money(line.paid_amount)
        adjusted = _adjustment_sum(line, skip_pr=False)
        if billed is None or paid is None or adjusted is None:
            continue
        if billed != paid + adjusted:
            out.append(_finding(inp, "R-BALANCE", f"lines.{n}.paid_amount", line.paid_amount, billed - adjusted))
    return out


def r_denied_carc(inp: RuleInput) -> list[Finding]:
    """A zero-pay line with a billed amount must carry at least one adjustment (a reason)."""
    out: list[Finding] = []
    for n, line in _lines(inp):
        billed, paid = _money(line.billed_amount), _money(line.paid_amount)
        if billed is None or paid is None:
            continue
        if paid == _ZERO and billed > _ZERO and not line.adjustments:
            out.append(Finding(field=f"lines.{n}.adjustments", rule_id="R-DENIED-CARC", expected=">=1 CARC", found="none",
                               source_span=None))
    return out


def r_coverage(inp: RuleInput) -> list[Finding]:
    """The claim record's service date must sit in a coverage window for the remittance payer (OD3).

    Outside every window, a line passes only when it is denied for coverage: paid == 0 and an adjustment with
    CARC "27" (any group code). An unreadable paid amount does not prove the exception, and a reply with no lines
    gets one finding on `lines`: both fail closed. The finding never carries a date. Skipped when the payer is
    unresolved (CODE-PAYER reports it).
    """
    if inp.reply is None or inp.payer_id is None:
        return []
    if inp.context is None:
        found = "no coverage record"
    else:
        dos = inp.context.date_of_service
        covered = any(w.payer_id == inp.payer_id and w.start <= dos and (w.end is None or dos <= w.end)
                      for w in inp.context.coverages)
        if covered:
            return []
        found = "outside coverage window"
    if not inp.reply.lines:  # nothing to excuse: one claim-level finding, never a silent pass
        return [Finding(field="lines", rule_id="R-COVERAGE", expected=None, found=found, source_span=None)]
    out: list[Finding] = []
    for n, line in _lines(inp):
        # the exception must be PROVEN: an unreadable paid amount is not paid 0 (fail closed)
        if (found == "outside coverage window" and _money(line.paid_amount) == _ZERO
                and any(a.carc.value == _COVERAGE_ENDED_CARC for a in line.adjustments)):
            continue
        out.append(Finding(field=f"lines.{n}", rule_id="R-COVERAGE", expected=None, found=found, source_span=None))
    return out
