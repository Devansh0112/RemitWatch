"""verifier/codes: CODE-* rules (owner Arjun (SWE-A)). PLAN section 3; design note docs/design/verifier-grounding.md.

Codes are read from the reply claim, so an unknown CARC such as "1977" or a group code "XX" is reported here
before the schema would drop it. Lookups are exact (ReferenceData.carc/rarc/group_code/payer_by_name); `found`
is the extracted code byte-for-byte and nothing is ever mapped to a near match. Table windows are inclusive and
use remit_date. When remit_date is None (SPAN-MISMATCH or SCHEMA reports it), a CARC/RARC/group code is still
reported if it is in no row of its table on any date (ReferenceData.knows); a known code's window is not judged.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date

from remitwatch.extractor.reply import QuotedValue
from remitwatch.reference import UnknownCode
from remitwatch.verifier.models import Finding, RuleInput
from remitwatch.verifier.spans import _span_of


def _expected(table: str, version: str, on: date | None) -> str:
    text = f"code in {table} version {version}"
    return text if on is None else f"{text} valid on {on.isoformat()}"


def _check(inp: RuleInput, rule_id: str, table: str, version: str, values: Iterator[tuple[str, QuotedValue]],
           lookup: Callable[[str], object]) -> list[Finding]:
    out: list[Finding] = []
    for field, qv in values:
        try:
            lookup(qv.value)
        except UnknownCode:
            out.append(Finding(field=field, rule_id=rule_id, expected=_expected(table, version, inp.remit_date),
                               found=qv.value, source_span=_span_of(inp.page, qv)))
    return out


def _adjustment_parts(inp: RuleInput, part: str) -> Iterator[tuple[str, QuotedValue]]:
    for n, line in enumerate(inp.reply.lines, start=1):
        for i, adj in enumerate(line.adjustments):
            yield f"lines.{n}.adjustments.{i}.{part}", getattr(adj, part)


def _rarcs(inp: RuleInput) -> Iterator[tuple[str, QuotedValue]]:
    for n, line in enumerate(inp.reply.lines, start=1):
        for i, rarc in enumerate(line.rarcs):
            yield f"lines.{n}.rarcs.{i}", rarc


def _dated(inp: RuleInput, table: str, lookup: Callable[..., object]) -> Callable[[str], object]:
    """lookup(code, on=remit_date), or, with no readable remit date, the dateless table membership check."""
    on = inp.remit_date
    if on is not None:
        return lambda code: lookup(code, on=on)

    def known(code: str) -> object:
        if not inp.ref.knows(table, code):
            raise UnknownCode(f"{table} {code} is in no row of the table")
        return code
    return known


def code_carc(inp: RuleInput) -> list[Finding]:
    """CARC not in the table, or outside its valid_from/valid_to window on the remit date."""
    if inp.reply is None:
        return []
    return _check(inp, "CODE-CARC", "carc", inp.ref.versions["carc"], _adjustment_parts(inp, "carc"),
                  _dated(inp, "carc", inp.ref.carc))


def code_rarc(inp: RuleInput) -> list[Finding]:
    """RARC not in the table, or outside its window on the remit date."""
    if inp.reply is None:
        return []
    return _check(inp, "CODE-RARC", "rarc", inp.ref.versions["rarc"], _rarcs(inp), _dated(inp, "rarc", inp.ref.rarc))


def code_group(inp: RuleInput) -> list[Finding]:
    """Group code not in refdata/group_codes.json (CO, PR, OA, PI, CR), exact match."""
    if inp.reply is None:
        return []
    return _check(inp, "CODE-GROUP", "group_codes", inp.ref.group_codes_version,
                  _adjustment_parts(inp, "group_code"), _dated(inp, "group_codes", inp.ref.group_code))


def code_payer(inp: RuleInput) -> list[Finding]:
    """Payer name not in the payer table (whitespace/case folded by payer_by_name, nothing fuzzier)."""
    if inp.reply is None:
        return []
    return _check(inp, "CODE-PAYER", "payers", inp.ref.versions["payers"], iter([("payer_id", inp.reply.payer_name)]),
                  inp.ref.payer_by_name)
