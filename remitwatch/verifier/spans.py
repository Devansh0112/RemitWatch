"""verifier/spans: SPAN-* rules (owner Arjun (SWE-A)). PLAN section 3; design note docs/design/verifier-grounding.md.

Every rule reads the model's reply claim (values and quotes, before anything was dropped), except SPAN-OFFSET,
which checks the assembled remittance's stored Span proofs against the page. The helpers (find_quote, agrees,
parse_money, parse_date, and Span.verify via ExtractedRemittance.verify) are imported, never copied.

Covered values: claim_id, payer (field "payer_id"), remit_date, PCN (if present); per line cpt, billed, allowed
(if present), paid, each adjustment's group code / CARC / amount, each RARC. Claim totals are not here: they get
the value-only proof in R-TOTALS (CLM-0027 ruling).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

from pydantic import BaseModel

from remitwatch.extraction import Extracted, ExtractedRemittance, Span
from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.reply import QuotedValue, ReplyClaim
from remitwatch.extractor.values import Kind, agrees, parse_date, parse_money
from remitwatch.verifier.models import Finding, RuleInput

_LABEL = re.compile(r"L\d+")


def _fields(reply: ReplyClaim) -> Iterator[tuple[str, QuotedValue, Kind]]:
    """(dotted field, quoted value, kind) for every value a SPAN-* rule covers, in reply order.

    lines.N is the 1-based line number in reply order (the same number extraction gives the line);
    adjustments.i and rarcs.i are 0-based.
    """
    yield "claim_id", reply.claim_id, "text"
    yield "payer_id", reply.payer_name, "text"
    yield "remit_date", reply.remit_date, "date"
    if reply.payer_claim_control_number is not None:
        yield "payer_claim_control_number", reply.payer_claim_control_number, "text"
    for n, line in enumerate(reply.lines, start=1):
        p = f"lines.{n}"
        yield f"{p}.cpt", line.cpt, "text"
        yield f"{p}.billed_amount", line.billed_amount, "money"
        if line.allowed_amount is not None:
            yield f"{p}.allowed_amount", line.allowed_amount, "money"
        yield f"{p}.paid_amount", line.paid_amount, "money"
        for i, adj in enumerate(line.adjustments):
            yield f"{p}.adjustments.{i}.group_code", adj.group_code, "text"
            yield f"{p}.adjustments.{i}.carc", adj.carc, "text"
            yield f"{p}.adjustments.{i}.amount", adj.amount, "money"
        for i, rarc in enumerate(line.rarcs):
            yield f"{p}.rarcs.{i}", rarc, "text"


def _missing(qv: QuotedValue) -> bool:
    q = qv.quote
    return not q.text.strip() or _LABEL.fullmatch(q.line) is None


def _span_of(page: str, qv: QuotedValue) -> Span | None:
    """The value's span on the page under the strict occurrence rule, or None."""
    if _missing(qv):
        return None
    q = qv.quote
    return find_quote(page, q.line, q.text, q.occurrence)


def _expected(kind: Kind, quote: str) -> str:
    """What the quote says, in the value's own format (money 2-dp, date ISO); the raw quote if unreadable."""
    if kind == "money":
        amount = parse_money(quote)
        return quote if amount is None else f"{amount:.2f}"
    if kind == "date":
        day = parse_date(quote)
        return quote if day is None else day.isoformat()
    return quote


def _finding(field: str, rule_id: str, *, found: str | None, expected: str | None = None,
             span: Span | None = None) -> Finding:
    return Finding(field=field, rule_id=rule_id, expected=expected, found=found, source_span=span)


def span_missing(inp: RuleInput) -> list[Finding]:
    """A value whose quote text is blank, or whose line label is not L<digits>."""
    if inp.reply is None:
        return []
    return [_finding(f, "SPAN-MISSING", found=qv.value) for f, qv, _ in _fields(inp.reply) if _missing(qv)]


def span_not_found(inp: RuleInput) -> list[Finding]:
    """Has a citation, but find_quote (strict occurrence, whole token) does not find it on that line."""
    if inp.reply is None:
        return []
    return [_finding(f, "SPAN-NOT-FOUND", found=qv.value)
            for f, qv, _ in _fields(inp.reply)
            if not _missing(qv) and _span_of(inp.page, qv) is None]


def _is_id(field: str) -> bool:
    return field in ("claim_id", "payer_claim_control_number") or field.endswith(".cpt")


def _hyphen_suffixed(page: str, span: Span | None) -> str | None:
    """The whole printed ID if the span is followed by "-<alnum>" (CLM-0001-B, 99213-25), else None.

    find_quote's whole-token check does not glue a "-", so "CLM-0001" is found inside "CLM-0001-B". The shared
    _joins stays as it is (CO-45 must split); IDs get this stricter check here only (C->A review #2).
    """
    if span is None or page[span.end:span.end + 1] != "-" or not page[span.end + 1:span.end + 2].isalnum():
        return None
    end = span.end
    while end < len(page) and (page[end].isalnum() or page[end] == "-"):
        end += 1
    return page[span.start:end]


def span_mismatch(inp: RuleInput) -> list[Finding]:
    """The value does not say what its quote says (agrees: money, date with no MMDDYY, exact text).

    This is also the finding for an unreadable value, which every other rule skips. A blank quote is
    SPAN-MISSING only. A money value that agrees with its quote is still a mismatch when the page prints the
    quote in a signed context (Span.signed_in): the span holds "25.00" but the page says "-25.00". Likewise an
    ID (claim_id, PCN, cpt) whose span is followed by "-<alnum>" on the page: the page prints a longer ID.
    """
    if inp.reply is None:
        return []
    out: list[Finding] = []
    for f, qv, kind in _fields(inp.reply):
        if not qv.quote.text.strip():
            continue
        if not agrees(kind, qv.value, qv.quote.text):
            out.append(_finding(f, "SPAN-MISMATCH", found=qv.value, expected=_expected(kind, qv.quote.text),
                                span=_span_of(inp.page, qv)))
            continue
        if kind == "money":
            span = _span_of(inp.page, qv)
            if span is not None and span.signed_in(inp.page):
                out.append(_finding(f, "SPAN-MISMATCH", found=qv.value,
                                    expected=f"{-abs(parse_money(qv.quote.text)):.2f}", span=span))
        elif _is_id(f):
            glued = _hyphen_suffixed(inp.page, _span_of(inp.page, qv))
            if glued is not None:
                out.append(_finding(f, "SPAN-MISMATCH", found=qv.value, expected=glued, span=_span_of(inp.page, qv)))
    return out


def _node(root: BaseModel, path: str) -> object:
    node: object = root
    for part in path.split("."):
        node = node[int(part)] if isinstance(node, list) else getattr(node, part)
    return node


def _line_numbered(remittance: ExtractedRemittance, path: str) -> str:
    """verify() paths index remittance.lines; findings use the line number (lines.0.x -> lines.<n>.x)."""
    parts = path.split(".")
    if parts[0] == "lines" and len(parts) > 1:
        parts[1] = str(remittance.lines[int(parts[1])].line_number)
    return ".".join(parts)


def _span_proofs(node: object, path: str) -> Iterator[tuple[str, Extracted]]:
    """(dotted path, Extracted) for every value whose proof is a Span, in model order (verify()'s path scheme)."""
    if isinstance(node, Extracted):
        if isinstance(node.proof, Span):
            yield path, node
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            yield from _span_proofs(getattr(node, name), f"{path}.{name}" if path else name)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            yield from _span_proofs(item, f"{path}.{i}" if path else str(i))


def _says(value: object, text: str) -> tuple[bool, str]:
    """(does value say what the span text says, the text in the value's own format)."""
    if isinstance(value, Decimal):
        amount = parse_money(text)
        return amount is not None and amount == value, text if amount is None else f"{amount:.2f}"
    if isinstance(value, date):
        day = parse_date(text)
        return day is not None and day == value, text if day is None else day.isoformat()
    return value == text, text


def _value_findings(inp: RuleInput, remittance: ExtractedRemittance, skip: set[str]) -> list[Finding]:
    """A stored value that does not say what its own (page-true) span says: the object the matcher reads.

    payer_id is skipped (its proof is the payer NAME; CODE-PAYER checks the lookup). A field whose reply value
    already disagrees with its quote is skipped too: SPAN-MISMATCH reports that one (C->A review #3).
    """
    reply_disagrees = set() if inp.reply is None else {
        f for f, qv, kind in _fields(inp.reply) if qv.quote.text.strip() and not agrees(kind, qv.value, qv.quote.text)}
    out: list[Finding] = []
    for path, node in _span_proofs(remittance, ""):
        field = _line_numbered(remittance, path)
        if path in skip or field == "payer_id" or field in reply_disagrees:
            continue
        ok, expected = _says(node.value, node.proof.text)
        if not ok:
            found = f"{node.value:.2f}" if isinstance(node.value, Decimal) else str(node.value)
            out.append(_finding(field, "SPAN-OFFSET", found=found, expected=expected, span=node.proof))
    return out


def span_offset(inp: RuleInput) -> list[Finding]:
    """A stored Span proof that does not match page[start:end], a page hash that differs (source_sha256), or a
    stored value that does not say what its page-true span says (value-to-span, on the object the matcher reads).
    """
    remittance = inp.remittance
    if remittance is None:
        return []
    out: list[Finding] = []
    failing = remittance.verify(inp.page)
    for path in failing:
        if path == "source_sha256":
            out.append(_finding("source_sha256", "SPAN-OFFSET", found=remittance.source_sha256))
            continue
        node = _node(remittance, path)
        proof = node.proof if isinstance(node, Extracted) and isinstance(node.proof, Span) else None
        out.append(_finding(_line_numbered(remittance, path), "SPAN-OFFSET",
                            found=None if proof is None else proof.text, span=proof))
    return out + _value_findings(inp, remittance, set(failing))


def span_adj_line(inp: RuleInput) -> list[Finding]:
    """An adjustment is one printed unit: its group code, CARC and amount quotes must cite one line."""
    if inp.reply is None:
        return []
    out: list[Finding] = []
    for n, line in enumerate(inp.reply.lines, start=1):
        for i, adj in enumerate(line.adjustments):
            labels = {adj.group_code.quote.line, adj.carc.quote.line, adj.amount.quote.line}
            if len(labels) > 1:
                out.append(_finding(f"lines.{n}.adjustments.{i}", "SPAN-ADJ-LINE",
                                    found=",".join(sorted(labels))))
    return out
