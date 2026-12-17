"""Rule registry (PLAN section 2, frozen after verifier/contracts): one entry per non-routing rule id.

EXTRACT-FAILED, DUP-CLAIM and SCHEMA are decided in core.verify, so they have no entry here.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from remitwatch.verifier import codes, cross_field, spans, totals
from remitwatch.verifier.models import Rule

REGISTRY: Mapping[str, Rule] = MappingProxyType({
    "SPAN-MISSING": spans.span_missing,
    "SPAN-NOT-FOUND": spans.span_not_found,
    "SPAN-MISMATCH": spans.span_mismatch,
    "SPAN-OFFSET": spans.span_offset,
    "SPAN-ADJ-LINE": spans.span_adj_line,
    "CODE-CARC": codes.code_carc,
    "CODE-RARC": codes.code_rarc,
    "CODE-GROUP": codes.code_group,
    "CODE-PAYER": codes.code_payer,
    "R-ORDER": cross_field.r_order,
    "R-SWAP": cross_field.r_swap,
    "R-CONTRACTUAL": cross_field.r_contractual,
    "R-BALANCE": cross_field.r_balance,
    "R-COVERAGE": cross_field.r_coverage,
    "R-DENIED-CARC": cross_field.r_denied_carc,
    "R-TOTALS": totals.r_totals,
})
