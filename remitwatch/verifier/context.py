"""verifier/context: the claim-record facts R-COVERAGE needs (owner Chloe (SWE-C)).

Reads only claims.json (claim_id, date_of_service, patient_ref) and patients.json (coverages). Keeps the
service date and each coverage's payer_id/start/end; never a member_id, name or date of birth. A claim whose
patient is missing gets no context, so R-COVERAGE reports "no coverage record" instead of passing silently.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from remitwatch.verifier.models import ClaimContext, CoverageWindow


def _date(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)


def load_claim_contexts(golden_dir: Path) -> dict[str, ClaimContext]:
    golden_dir = Path(golden_dir)
    claims = json.loads((golden_dir / "claims.json").read_text(encoding="utf-8"))
    patients = json.loads((golden_dir / "patients.json").read_text(encoding="utf-8"))
    windows = {
        p["patient_ref"]: [CoverageWindow(payer_id=c["payer_id"], start=_date(c["start"]), end=_date(c.get("end")))
                           for c in p.get("coverages", [])]
        for p in patients
    }
    out: dict[str, ClaimContext] = {}
    for c in claims:
        if c["patient_ref"] not in windows:
            continue
        out[c["claim_id"]] = ClaimContext(claim_id=c["claim_id"], date_of_service=_date(c["date_of_service"]),
                                          coverages=windows[c["patient_ref"]])
    return out
