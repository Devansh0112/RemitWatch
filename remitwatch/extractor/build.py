"""Turn one claim from the model's reply into input for assemble().

Extraction BUILDS, the verifier DECIDES (docs/design/verifier-grounding.md). Each value gets a Span when its
quote is found on the named line as a whole token (find_quote, strict occurrence). A value whose quote cannot
be found is passed without a proof, so assemble() reports it as a schema problem; an unknown payer name leaves
payer_id out. Nothing here holds a claim because of a rule: whether the value agrees with its quote, codes,
adjustment lines and payer are decided by the verifier's SPAN-* and CODE-* rules. Only Span proofs are produced.
"""

from __future__ import annotations

from datetime import date

from remitwatch.extraction import AssemblyResult, assemble
from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.reply import QuotedValue, ReplyClaim, ReplyLine
from remitwatch.extractor.values import Kind, parse_money
from remitwatch.reference import ReferenceData


def _value(kind: Kind, value: str):
    """The model's value in its schema type; left as text when unreadable (the schema then reports it)."""
    if kind == "money":
        amount = parse_money(value)
        return value if amount is None else amount
    if kind == "date":
        try:
            return date.fromisoformat(value)
        except ValueError:
            return value
    return value


def prove(qv: QuotedValue, kind: Kind, source: str) -> dict:
    """{"value", "proof"} with the quote's Span, or {"value"} alone when the quote is not on its line."""
    q = qv.quote
    span = find_quote(source, q.line, q.text, q.occurrence)
    data: dict = {"value": _value(kind, qv.value)}
    if span is not None:
        data["proof"] = span.model_dump()
    return data


def _line_input(n: int, line: ReplyLine, source: str) -> dict:
    def adjustment(a) -> dict:
        return {"group_code": prove(a.group_code, "text", source), "carc": prove(a.carc, "text", source),
                "amount": prove(a.amount, "money", source)}

    return {
        "line_number": n,
        "cpt": prove(line.cpt, "text", source),
        "billed_amount": prove(line.billed_amount, "money", source),
        "allowed_amount": None if line.allowed_amount is None else prove(line.allowed_amount, "money", source),
        "paid_amount": prove(line.paid_amount, "money", source),
        "adjustments": [adjustment(a) for a in line.adjustments],
        "rarcs": [prove(r, "text", source) for r in line.rarcs],
    }


def build_and_assemble(claim: ReplyClaim, source: str, ref: ReferenceData) -> AssemblyResult:
    header: dict = {
        "claim_id": prove(claim.claim_id, "text", source),
        "remit_date": prove(claim.remit_date, "date", source),
        "payer_claim_control_number": (
            None if claim.payer_claim_control_number is None
            else prove(claim.payer_claim_control_number, "text", source)
        ),
    }
    try:
        info = ref.payer_by_name(claim.payer_name.value)
    except LookupError:
        pass  # payer_id stays out: assemble reports it missing, CODE-PAYER names the cause
    else:
        header["payer_id"] = {**prove(claim.payer_name, "text", source), "value": info.payer_id}
    lines = [_line_input(n, line, source) for n, line in enumerate(claim.lines, start=1)]
    return assemble(header, lines, source)
