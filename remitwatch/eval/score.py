"""Score extraction results per field against the page key (oracle replies).

Every expected value lands in one of four outcomes:
- right: passed every check and matches the page;
- held: its line, or the whole page, went to review;
- wrong: passed every check but does not match the page;
- wrong_blank: a printed allowed amount or payer claim number reported blank.

A wrong value that passed every check is the number to keep at zero. Review
is the safe outcome, so it is never counted as wrong.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from remitwatch.extractor.reply import QuotedValue, ReplyClaim, ReplyLine
from remitwatch.extractor.service import ExtractionResult
from remitwatch.models import RemitLine
from remitwatch.reference import ReferenceData

Outcome = Literal["right", "wrong", "wrong_blank", "held"]
OUTCOMES: tuple[Outcome, ...] = ("right", "wrong", "wrong_blank", "held")
BLANKABLE = {"allowed_amount", "payer_claim_control_number"}
HEADER_FIELDS = ("claim_id", "payer_id", "remit_date", "payer_claim_control_number")
LINE_FIELDS = ("cpt", "billed_amount", "allowed_amount", "paid_amount", "adjustments", "rarcs")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldOutcome(_Strict):
    claim_id: str
    field: str
    line_number: int | None
    outcome: Outcome
    expected: str | None
    got: str | None


class Report(_Strict):
    by_field: dict[str, dict[Outcome, int]]
    wrong_passed: int
    wrong_blank: int
    held_share: float
    wrong_values: list[FieldOutcome]


def _money(v: str | Decimal | None) -> str | None:
    return None if v is None else f"{Decimal(v):.2f}"


def _qv(qv: QuotedValue | None) -> str | None:
    return None if qv is None else qv.value


def _expected_line(line: ReplyLine) -> dict[str, str | None]:
    return {
        "cpt": line.cpt.value,
        "billed_amount": _money(line.billed_amount.value),
        "allowed_amount": _money(_qv(line.allowed_amount)),
        "paid_amount": _money(line.paid_amount.value),
        "adjustments": str(sorted(
            (a.group_code.value, a.carc.value, _money(a.amount.value)) for a in line.adjustments
        )),
        "rarcs": str(sorted(r.value for r in line.rarcs)),
    }


def _got_line(line: RemitLine) -> dict[str, str | None]:
    return {
        "cpt": line.cpt,
        "billed_amount": _money(line.billed_amount),
        "allowed_amount": _money(line.allowed_amount),
        "paid_amount": _money(line.paid_amount),
        "adjustments": str(sorted((a.group_code, a.carc, _money(a.amount)) for a in line.adjustments)),
        "rarcs": str(sorted(line.rarcs)),
    }


def _compare(field: str, expected: str | None, got: str | None) -> Outcome:
    if expected == got:
        return "right"
    if got is None and expected is not None and field in BLANKABLE:
        return "wrong_blank"
    return "wrong"


def _split(result: ExtractionResult, claim_id: str):
    """(the claim result scored against the page key, every other claim result)."""
    if not result.claims:
        return None, []
    match = next((c for c in result.claims if c.reported_claim_id == claim_id), result.claims[0])
    return match, [c for c in result.claims if c is not match]


def score_page(expected: ReplyClaim, result: ExtractionResult, ref: ReferenceData, *,
               held: bool = False) -> list[FieldOutcome]:
    """held=True: the verifier sent this remittance to biller review (OD2), so every field is held even when
    an assembled remittance exists."""
    cid = expected.claim_id.value
    want_header = {
        "claim_id": cid,
        "payer_id": ref.payer_by_name(expected.payer_name.value).payer_id,
        "remit_date": expected.remit_date.value,
        "payer_claim_control_number": _qv(expected.payer_claim_control_number),
    }
    want_lines = {n: _expected_line(l) for n, l in enumerate(expected.lines, start=1)}

    def out(field, line, outcome, exp, got=None) -> FieldOutcome:
        return FieldOutcome(claim_id=cid, field=field, line_number=line, outcome=outcome,
                            expected=exp, got=got)

    match, others = _split(result, cid)
    # A claim the page key does not have: wrong if it passed every check, held if it went to review.
    extras = [
        out("extra_claim", None, "held" if c.result.remittance is None else "wrong", None, c.reported_claim_id)
        for c in others
    ]
    extracted = None if match is None else match.result.remittance
    if extracted is None or held:
        return [out(f, None, "held", v) for f, v in want_header.items()] + [
            out(f, n, "held", v) for n, fields in want_lines.items() for f, v in fields.items()
        ] + extras

    plain = extracted.to_plain()
    got_header = {
        "claim_id": plain.claim_id,
        "payer_id": plain.payer_id,
        "remit_date": plain.remit_date.isoformat(),
        "payer_claim_control_number": plain.payer_claim_control_number,
    }
    outcomes = [out(f, None, _compare(f, v, got_header[f]), v, got_header[f]) for f, v in want_header.items()]
    ready = {l.line_number: _got_line(l) for l in plain.lines}
    held = set(plain.lines_in_review)
    for n, fields in want_lines.items():
        for f, v in fields.items():
            if n in ready:
                outcomes.append(out(f, n, _compare(f, v, ready[n][f]), v, ready[n][f]))
            elif n in held:
                outcomes.append(out(f, n, "held", v))
            else:
                outcomes.append(out(f, n, "wrong", v))
    for n in sorted(set(ready) - set(want_lines)):
        outcomes.append(out("extra_line", n, "wrong", None, str(n)))
    return outcomes + extras


def summarize(outcomes: list[FieldOutcome]) -> Report:
    by_field: dict[str, dict[Outcome, int]] = {}
    for o in outcomes:
        by_field.setdefault(o.field, {k: 0 for k in OUTCOMES})[o.outcome] += 1
    counts = Counter(o.outcome for o in outcomes)
    return Report(
        by_field=by_field,
        wrong_passed=counts["wrong"],
        wrong_blank=counts["wrong_blank"],
        held_share=(counts["held"] / len(outcomes)) if outcomes else 0.0,
        wrong_values=[o for o in outcomes if o.outcome in ("wrong", "wrong_blank")],
    )


def format_report(report: Report, model: str, run_date: str) -> str:
    rows = [
        f"# Extraction accuracy, {model}, {run_date}",
        "",
        f"- Wrong values that passed every check: {report.wrong_passed}",
        f"- Wrong blanks: {report.wrong_blank}",
        f"- Held for review: {report.held_share * 100:.1f}%",
        "",
        "## By field",
        "",
        "| Field | Right | Wrong | Wrong blank | Held |",
        "|---|---|---|---|---|",
    ]
    order = [*HEADER_FIELDS, *LINE_FIELDS, "extra_line", "extra_claim"]
    for field in sorted(report.by_field, key=lambda f: order.index(f) if f in order else len(order)):
        c = report.by_field[field]
        rows.append(f"| {field} | {c['right']} | {c['wrong']} | {c['wrong_blank']} | {c['held']} |")
    rows += ["", "## Wrong values", ""]
    if not report.wrong_values:
        rows.append("None.")
    else:
        rows += ["| Claim | Field | Line | Expected | Got |", "|---|---|---|---|---|"]
        for o in report.wrong_values:
            rows.append(f"| {o.claim_id} | {o.field} | {o.line_number or ''} | {o.expected} | {o.got} |")
    return "\n".join(rows) + "\n"
