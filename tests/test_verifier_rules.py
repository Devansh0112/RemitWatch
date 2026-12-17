"""Cross-field rules (R-ORDER, R-SWAP, R-CONTRACTUAL, R-BALANCE, R-COVERAGE, R-DENIED-CARC) and the coverage context.

PLAN section 3. Each rule: pass, fail, boundary. Rules read the model's reply values (ReplyClaim), never the LLM.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from remitwatch.extractor.reply import Quote, QuotedValue, ReplyAdjustment
from remitwatch.verifier.context import load_claim_contexts
from remitwatch.verifier.models import ClaimContext, CoverageWindow

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "golden"


# ---------- coverage context ----------

def test_context_loads_all_50_claims_with_service_date():
    ctx = load_claim_contexts(GOLDEN)
    claims = json.loads((GOLDEN / "claims.json").read_text())
    assert len(ctx) == 50
    for c in claims:
        assert ctx[c["claim_id"]].date_of_service == date.fromisoformat(c["date_of_service"])
        assert ctx[c["claim_id"]].claim_id == c["claim_id"]


def test_context_pt027_window_ends_2025_06_30():
    ctx = load_claim_contexts(GOLDEN)
    assert ctx["CLM-0027"].coverages == [CoverageWindow(payer_id="PAYER-NORTHWIND", start=date(2024, 1, 1),
                                                        end=date(2025, 6, 30))]
    assert ctx["CLM-0027"].date_of_service == date(2025, 8, 14)
    assert ctx["CLM-0034"].coverages == ctx["CLM-0027"].coverages


def test_context_carries_no_member_id_or_names():
    ctx = load_claim_contexts(GOLDEN)
    dumped = json.dumps({k: v.model_dump(mode="json") for k, v in ctx.items()})
    patients = json.loads((GOLDEN / "patients.json").read_text())
    for p in patients:
        assert p["name"] not in dumped and p["dob"] not in dumped
        for cov in p["coverages"]:
            assert cov["member_id"] not in dumped
    assert set(CoverageWindow.model_fields) == {"payer_id", "start", "end"}


def test_context_claim_without_patient_is_absent(tmp_path):
    (tmp_path / "claims.json").write_text(json.dumps([
        {"claim_id": "CLM-9001", "date_of_service": "2025-01-02", "patient_ref": "PT-NONE", "payer_id": "P"},
        {"claim_id": "CLM-9002", "date_of_service": "2025-01-03", "patient_ref": "PT-1", "payer_id": "P"},
    ]))
    (tmp_path / "patients.json").write_text(json.dumps([
        {"patient_ref": "PT-1", "name": "SYN-X", "dob": "2000-01-01",
         "coverages": [{"payer_id": "P", "member_id": "M1", "start": "2024-01-01", "end": None}]},
    ]))
    ctx = load_claim_contexts(tmp_path)
    assert set(ctx) == {"CLM-9002"}  # a missing patient means no coverage record (R-COVERAGE reports it)
    assert ctx["CLM-9002"] == ClaimContext(claim_id="CLM-9002", date_of_service=date(2025, 1, 3),
                                           coverages=[CoverageWindow(payer_id="P", start=date(2024, 1, 1), end=None)])
