"""Synthetic EOB texts and a builder for the extracted CLM-0019 remittance.

Patient names carry a SYN- prefix on purpose: real EOBs print names, the
schema never stores them.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from remitwatch.extraction import (
    Extracted,
    ExtractedAdjustment,
    ExtractedRemitLine,
    ExtractedRemittance,
    source_hash,
)
from remitwatch.reference import load_reference_data

EOB_CLM_0019 = """\
PROVIDER REMITTANCE ADVICE
Payer: Acme Health Plan
Remit date: 06/16/2025
Payer claim control no: PCN0019958466
Claim: CLM-0019
Patient: SYN-Avery Silva

Ln | CPT   | Billed  | Allowed | Paid  | Grp | Reason | Adj amount | Remark
1  | 99213 | $150.00 | $0.00   | $0.00 | CO  | 97     | $150.00    | M80
"""

EOB_CLM_0019_NO_ALLOWED = EOB_CLM_0019.replace("| $0.00   | $0.00 |", "| —       | $0.00 |")

EOB_CLM_0008 = """\
PROVIDER REMITTANCE ADVICE
Payer: BluePeak Insurance
Remit date: 08/14/2025
Payer claim control no: PCN0008159506
Claim: CLM-0008
Patient: SYN-Emerson Larsen

Ln | CPT   | Billed  | Allowed  | Paid     | Grp | Reason | Adj amount | Remark
1  | 99214 | $220.00 | $131.00  | $101.00  | CO  | 45     | $89.00     |
   |       |         |          |          | PR  | 3      | $30.00     |
2  | 82306 | $68.00  | $0.00    | $0.00    | CO  |        | $68.00     |
"""


def span(source: str, needle: str, nth: int = 0) -> dict:
    i = -1
    for _ in range(nth + 1):
        i = source.index(needle, i + 1)
    return {"kind": "span", "start": i, "end": i + len(needle), "text": needle}


def _ex(source: str, value, needle: str, nth: int = 0) -> Extracted:
    return Extracted.model_validate({"value": value, "proof": span(source, needle, nth)})


def _build(source: str, allowed: bool) -> ExtractedRemittance:
    payer_id = load_reference_data().payer_by_name("Acme Health Plan").payer_id
    d = Decimal
    line = ExtractedRemitLine(
        line_number=1,
        cpt=_ex(source, "99213", "99213"),
        billed_amount=_ex(source, d("150.00"), "$150.00", 0),
        allowed_amount=_ex(source, d("0.00"), "$0.00", 0) if allowed else None,
        paid_amount=_ex(source, d("0.00"), "$0.00", 1 if allowed else 0),
        adjustments=[
            ExtractedAdjustment(
                group_code=_ex(source, "CO", "CO"),
                carc=_ex(source, "97", "97"),
                amount=_ex(source, d("150.00"), "$150.00", 1),
            )
        ],
        rarcs=[_ex(source, "M80", "M80")],
    )
    return ExtractedRemittance(
        claim_id=_ex(source, "CLM-0019", "CLM-0019"),
        payer_id=_ex(source, payer_id, "Acme Health Plan"),
        remit_date=_ex(source, date(2025, 6, 16), "06/16/2025"),
        payer_claim_control_number=_ex(source, "PCN0019958466", "PCN0019958466"),
        lines=[line],
        lines_in_review=[],
        source_sha256=source_hash(source),
    )


def extracted_clm_0019(source: str = EOB_CLM_0019) -> ExtractedRemittance:
    return _build(source, allowed=True)


def extracted_clm_0019_no_allowed(source: str = EOB_CLM_0019_NO_ALLOWED) -> ExtractedRemittance:
    return _build(source, allowed=False)
