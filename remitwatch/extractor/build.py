"""Turn one claim from the model's reply into input for assemble().

Every value is proven before it is handed on: its quote must be found on the
named line as a whole token, and the value must agree with the quote. A value
that cannot be proven is passed without a proof, so assemble() sends its line
to review. Header problems send the whole remittance to review. Only Span
proofs are ever produced here.
"""

from __future__ import annotations

from remitwatch.extraction import VerificationResult, assemble
from remitwatch.extractor.locate import find_quote
from remitwatch.extractor.reply import QuotedValue, ReplyClaim, ReplyLine
from remitwatch.extractor.values import Kind, agrees, parse_date, parse_money
from remitwatch.reference import ReferenceData, UnknownCode


def _parse(kind: Kind, value: str):
    if kind == "money":
        return parse_money(value)
    if kind == "date":
        return parse_date(value)
    return value


def prove(qv: QuotedValue, kind: Kind, source: str, field: str) -> tuple[dict | None, str | None]:
    q = qv.quote
    span = find_quote(source, q.line, q.text, q.occurrence)
    if span is None:
        return None, f"{field}: quote {q.text!r} not found on {q.line}"
    if not agrees(kind, qv.value, q.text):
        return None, f"{field}: value {qv.value} does not match quote {q.text!r}"
    value = _parse(kind, q.text) if kind == "date" else _parse(kind, qv.value)
    return {"value": value, "proof": span.model_dump()}, None


def _line_input(n: int, line: ReplyLine, source: str) -> tuple[dict, list[str]]:
    notes: list[str] = []

    def take(qv: QuotedValue, kind: Kind, field: str) -> dict:
        data, problem = prove(qv, kind, source, field)
        if problem:
            notes.append(problem)
            return {"value": qv.value}  # no proof: assemble sends the line to review
        return data

    def _adjustment(i: int, a) -> dict:
        data = {
            "group_code": take(a.group_code, "text", f"adjustments.{i}.group_code"),
            "carc": take(a.carc, "text", f"adjustments.{i}.carc"),
            "amount": take(a.amount, "money", f"adjustments.{i}.amount"),
        }
        # An adjustment is one printed unit: its three parts sit on one line.
        if len({a.group_code.quote.line, a.carc.quote.line, a.amount.quote.line}) > 1:
            notes.append(f"adjustments.{i}: group code, reason code and amount are not on one line")
            data["group_code"] = {"value": a.group_code.value}  # no proof: line goes to review
        return data

    data: dict = {
        "line_number": n,
        "cpt": take(line.cpt, "text", "cpt"),
        "billed_amount": take(line.billed_amount, "money", "billed_amount"),
        "allowed_amount": (
            None if line.allowed_amount is None
            else take(line.allowed_amount, "money", "allowed_amount")
        ),
        "paid_amount": take(line.paid_amount, "money", "paid_amount"),
        "adjustments": [_adjustment(i, a) for i, a in enumerate(line.adjustments)],
        "rarcs": [take(r, "text", f"rarcs.{i}") for i, r in enumerate(line.rarcs)],
    }
    return data, notes


def build_and_assemble(claim: ReplyClaim, source: str, ref: ReferenceData) -> VerificationResult:
    header: dict = {}
    header_notes: list[str] = []
    for field, kind in (("claim_id", "text"), ("remit_date", "date")):
        data, problem = prove(getattr(claim, field), kind, source, field)
        if problem:
            header_notes.append(problem)
        else:
            header[field] = data
    if claim.payer_claim_control_number is None:
        header["payer_claim_control_number"] = None
    else:
        data, problem = prove(claim.payer_claim_control_number, "text", source,
                              "payer_claim_control_number")
        if problem:
            header_notes.append(problem)
        else:
            header["payer_claim_control_number"] = data
    data, problem = prove(claim.payer_name, "text", source, "payer_id")
    if problem:
        header_notes.append(problem)
    else:
        try:
            info = ref.payer_by_name(claim.payer_name.value)
            header["payer_id"] = {"value": info.payer_id, "proof": data["proof"]}
        except UnknownCode:
            header_notes.append(f"payer_id: unknown payer name {claim.payer_name.value!r}")

    lines: list[dict] = []
    line_notes: dict[int, list[str]] = {}
    for n, line in enumerate(claim.lines, start=1):
        data, notes = _line_input(n, line, source)
        lines.append(data)
        if notes:
            line_notes[n] = notes

    result = assemble(header, lines, source)
    if header_notes:
        return VerificationResult(remittance=None, header_problems=header_notes + result.header_problems)
    if result.remittance is None:
        return result
    in_review = [
        r.model_copy(update={"problems": line_notes.get(r.line_number, []) + r.problems})
        for r in result.remittance.lines_in_review
    ]
    return result.model_copy(
        update={"remittance": result.remittance.model_copy(update={"lines_in_review": in_review})}
    )
