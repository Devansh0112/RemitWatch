"""Extraction layer: the 835 models with proof on every value.

Each extracted value carries a Proof: either a Span (exact text in the source
EOB, offsets are Python string indices) or a ReviewerEntry (a human typed it).
Verification against the source text lives elsewhere; here spans are only
checked for internal consistency so a malformed span fails at validation.
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from remitwatch.models import (
    Adjustment,
    CarcCode,
    CptCode,
    GroupCode,
    Money,
    RarcCode,
    RemitLine,
    Remittance,
)

T = TypeVar("T")


def source_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Span(_Strict):
    kind: Literal["span"] = "span"
    start: int = Field(ge=0)
    end: int
    text: str

    @model_validator(mode="after")
    def _consistent(self) -> Span:
        if self.end <= self.start:
            raise ValueError("span end must be after start")
        if len(self.text) != self.end - self.start:
            raise ValueError("span text length must equal end - start")
        return self

    def verify(self, source: str) -> bool:
        return source[self.start:self.end] == self.text


class ReviewerEntry(_Strict):
    kind: Literal["reviewer"] = "reviewer"
    reviewer_id: str
    entered_at: AwareDatetime
    note: str | None = None


Proof = Annotated[Span | ReviewerEntry, Field(discriminator="kind")]


class Extracted(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid")

    value: T
    proof: Proof


class ExtractedAdjustment(_Strict):
    group_code: Extracted[GroupCode]
    carc: Extracted[CarcCode]
    amount: Extracted[Money]

    def to_plain(self) -> Adjustment:
        return Adjustment(
            group_code=self.group_code.value,
            carc=self.carc.value,
            amount=self.amount.value,
        )


class ExtractedRemitLine(_Strict):
    line_number: int = Field(ge=1)
    cpt: Extracted[CptCode]
    billed_amount: Extracted[Money]
    allowed_amount: Extracted[Money] | None  # required key; null = not printed
    paid_amount: Extracted[Money]
    adjustments: list[ExtractedAdjustment] = Field(default_factory=list)
    rarcs: list[Extracted[RarcCode]] = Field(default_factory=list)

    def to_plain(self) -> RemitLine:
        return RemitLine(
            line_number=self.line_number,
            cpt=self.cpt.value,
            billed_amount=self.billed_amount.value,
            allowed_amount=None if self.allowed_amount is None else self.allowed_amount.value,
            paid_amount=self.paid_amount.value,
            adjustments=[a.to_plain() for a in self.adjustments],
            rarcs=[r.value for r in self.rarcs],
        )


class LineInReview(_Strict):
    line_number: int = Field(ge=1)
    problems: list[str] = Field(min_length=1)


class ExtractedRemittance(_Strict):
    claim_id: Extracted[str]
    payer_id: Extracted[str]
    remit_date: Extracted[date]
    payer_claim_control_number: Extracted[str] | None  # required key; null = not printed
    lines: list[ExtractedRemitLine] = Field(default_factory=list)
    lines_in_review: list[LineInReview] = Field(default_factory=list)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _lines_or_review(self) -> ExtractedRemittance:
        if not self.lines and not self.lines_in_review:
            raise ValueError("remittance needs at least one line or one line in review")
        both = {l.line_number for l in self.lines} & {r.line_number for r in self.lines_in_review}
        if both:
            raise ValueError(f"line numbers both ready and in review: {sorted(both)}")
        return self

    def to_plain(self) -> Remittance:
        return Remittance(
            claim_id=self.claim_id.value,
            payer_id=self.payer_id.value,
            remit_date=self.remit_date.value,
            payer_claim_control_number=(
                None if self.payer_claim_control_number is None
                else self.payer_claim_control_number.value
            ),
            lines=[l.to_plain() for l in self.lines],
            lines_in_review=[r.line_number for r in self.lines_in_review],
        )
