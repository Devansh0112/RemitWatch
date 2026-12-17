"""verifier/codes: CODE-* rules (owner Arjun (SWE-A)). PLAN section 3; design note docs/design/verifier-grounding.md.

Codes are read from the reply claim, so an unknown CARC such as "1977" or a group code "XX" is reported here
before the schema would drop it. Lookups are exact (ReferenceData.carc/rarc/group_code/payer_by_name); `found`
is the extracted code byte-for-byte and nothing is ever mapped to a near match. Table windows are inclusive and
use remit_date; CARC/RARC/group codes are skipped when remit_date is None (SPAN-MISMATCH or SCHEMA reports it).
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


def code_carc(inp: RuleInput) -> list[Finding]:
    """CARC not in the table, or outside its valid_from/valid_to window on the remit date."""
    if inp.reply is None or inp.remit_date is None:
        return []
    on = inp.remit_date
    return _check(inp, "CODE-CARC", "carc", inp.ref.versions["carc"], _adjustment_parts(inp, "carc"),
                  lambda code: inp.ref.carc(code, on=on))


def code_rarc(inp: RuleInput) -> list[Finding]:
    """RARC not in the table, or outside its window on the remit date."""
    if inp.reply is None or inp.remit_date is None:
        return []
    on = inp.remit_date
    return _check(inp, "CODE-RARC", "rarc", inp.ref.versions["rarc"], _rarcs(inp),
                  lambda code: inp.ref.rarc(code, on=on))


def code_group(inp: RuleInput) -> list[Finding]:
    """Group code not in refdata/group_codes.json (CO, PR, OA, PI, CR), exact match."""
    if inp.reply is None or inp.remit_date is None:
        return []
    on = inp.remit_date
    return _check(inp, "CODE-GROUP", "group_codes", inp.ref.group_codes_version,
                  _adjustment_parts(inp, "group_code"), lambda code: inp.ref.group_code(code, on=on))


def code_payer(inp: RuleInput) -> list[Finding]:
    """Payer name not in the payer table (whitespace/case folded by payer_by_name, nothing fuzzier)."""
    if inp.reply is None:
        return []
    return _check(inp, "CODE-PAYER", "payers", inp.ref.versions["payers"], iter([("payer_id", inp.reply.payer_name)]),
                  inp.ref.payer_by_name)
