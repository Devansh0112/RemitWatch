"""Shared data contracts for RemitWatch.

Simplified JSON shapes of X12 837 (claim) and 835 (remittance), plus the
synthetic patient registry. Every service imports these so shapes never drift.

Design notes:
- extra="forbid": an unknown field is an error, not silently ignored.
- Money is Decimal with at most 2 decimal places, serialized as a string
  ("120.50") so balancing is exact. Never float.
- Balancing (billed = paid + sum(adjustments)) is NOT enforced here: real
  835s can be malformed and we must be able to load them. It's an integrity
  test on the golden set instead.
- Claims reference patients by patient_ref only (minimum necessary).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
PatientRef = Annotated[str, Field(pattern=r"^PT-\d{3}$")]
CptCode = Annotated[str, Field(pattern=r"^\d{4}[0-9A-Z]$")]
Icd10Code = Annotated[str, Field(pattern=r"^[A-Z]\d[0-9A-Z](\.[0-9A-Z]{1,4})?$")]
CarcCode = Annotated[str, Field(pattern=r"^[A-Z]?\d{1,3}$")]  # e.g. 45, 197, A1
RarcCode = Annotated[str, Field(pattern=r"^(MA|M|N)\d{1,3}$")]  # e.g. N130, M127, MA130
GroupCode = Literal["CO", "PR", "OA", "PI"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- Patients (the only place names live) ----------

class Coverage(_Strict):
    payer_id: str
    member_id: str
    start: date
    end: date | None = None


class Patient(_Strict):
    patient_ref: PatientRef
    name: str = Field(pattern=r"^SYN-")  # synthetic names only
    dob: date
    sex: Literal["F", "M"]
    coverages: list[Coverage] = Field(min_length=1)


# ---------- Claim (837-like) ----------

class ClaimLine(_Strict):
    line_number: int = Field(ge=1)
    cpt: CptCode
    icd10: list[Icd10Code] = Field(min_length=1)
    modifiers: list[str] = Field(default_factory=list)
    units: int = Field(ge=1)
    billed_amount: Money


class Claim(_Strict):
    claim_id: str
    patient_ref: PatientRef
    payer_id: str
    provider_npi: str = Field(pattern=r"^\d{10}$")  # fake NPIs only
    date_of_service: date
    submitted_date: date
    prior_auth_number: str | None = None
    lines: list[ClaimLine] = Field(min_length=1)


# ---------- Remittance (835-like) ----------

class Adjustment(_Strict):
    group_code: GroupCode
    carc: CarcCode
    amount: Money


class Rarc(_Strict):
    code: RarcCode
    kind: Literal["supplemental", "alert"]


class RemitLine(_Strict):
    line_number: int = Field(ge=1)
    cpt: CptCode
    billed_amount: Money
    paid_amount: Money
    allowed_amount: Money
    adjustments: list[Adjustment] = Field(default_factory=list)
    rarcs: list[Rarc] = Field(default_factory=list)


class Remittance(_Strict):
    claim_id: str
    payer_id: str          # who adjudicated; picks the payer's appeal window
    remit_date: date       # date on the 835/EOB; appeal windows count from here
    payer_claim_control_number: str
    lines: list[RemitLine] = Field(min_length=1)


# ---------- Answer key (expected.json) ----------
#
# Status rules:
#   denial adjustment = group CO/OA/PI with CARC != 45 (PR is never a denial)
#   denied         -> every line has a denial adjustment
#   partially_paid -> some lines denied, some not
#   paid           -> no denial adjustments anywhere

DenialCategory = Literal[
    "prior_auth",         # CO-197
    "medical_necessity",  # CO-50
    "timely_filing",      # CO-29
    "eligibility",        # CO-27
    "duplicate",          # OA-18
    "bundling",           # CO-97
    "missing_info",       # CO-16
    "coding_mismatch",    # CO-11
]

CARC_CATEGORY: dict[str, DenialCategory] = {
    "197": "prior_auth",
    "50": "medical_necessity",
    "29": "timely_filing",
    "27": "eligibility",
    "18": "duplicate",
    "97": "bundling",
    "16": "missing_info",
    "11": "coding_mismatch",
}

ClaimStatus = Literal["paid", "partially_paid", "denied"]


class ExpectedDenial(_Strict):
    group_code: GroupCode
    carc: CarcCode
    rarcs: list[RarcCode] = Field(default_factory=list)  # supplemental only
    category: DenialCategory


class ExpectedLine(_Strict):
    line_number: int = Field(ge=1)
    denial: ExpectedDenial | None
    patient_responsibility: Money


class ExpectedClaim(_Strict):
    status: ClaimStatus
    lines: list[ExpectedLine] = Field(min_length=1)


class AnswerKeySummary(_Strict):
    claims: int
    paid: int
    partially_paid: int
    denied: int
    denied_lines: int


class AnswerKey(_Strict):
    version: int
    summary: AnswerKeySummary
    claims: dict[str, ExpectedClaim]
