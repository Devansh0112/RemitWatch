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

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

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

    def verify(self, source: str) -> list[str]:
        """Dotted paths of every Span proof that fails against source."""
        failed = _failing_spans(self, source, "")
        if source_hash(source) != self.source_sha256:
            failed.append("source_sha256")
        return failed

    def reviewer_entry_count(self) -> int:
        return _count_reviewer_entries(self)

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


def _failing_spans(node: object, source: str, path: str) -> list[str]:
    """Walk a model tree; return dotted paths of Span proofs that fail."""
    failed: list[str] = []
    if isinstance(node, Extracted):
        if isinstance(node.proof, Span) and not node.proof.verify(source):
            failed.append(path)
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            failed += _failing_spans(getattr(node, name), source, f"{path}.{name}" if path else name)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            failed += _failing_spans(item, source, f"{path}.{i}" if path else str(i))
    return failed


def _count_reviewer_entries(node: object) -> int:
    if isinstance(node, Extracted):
        return 1 if isinstance(node.proof, ReviewerEntry) else 0
    if isinstance(node, BaseModel):
        return sum(_count_reviewer_entries(getattr(node, n)) for n in type(node).model_fields)
    if isinstance(node, list):
        return sum(_count_reviewer_entries(i) for i in node)
    return 0


def _problems(exc: ValidationError) -> list[str]:
    return [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]


def line_or_review(data: dict) -> ExtractedRemitLine | LineInReview:
    try:
        return ExtractedRemitLine.model_validate(data)
    except ValidationError as exc:
        return LineInReview(line_number=data["line_number"], problems=_problems(exc))


class VerificationResult(_Strict):
    remittance: ExtractedRemittance | None
    header_problems: list[str] = Field(default_factory=list)


def apply_verification(extracted: ExtractedRemittance, source: str) -> VerificationResult:
    if source_hash(source) != extracted.source_sha256:
        return VerificationResult(
            remittance=None, header_problems=["source_sha256: does not match source"]
        )
    header_problems = [
        f"{path}: span does not match source"
        for path in _failing_spans(extracted, source, "")
        if path.split(".")[0] != "lines"
    ]
    if header_problems:
        return VerificationResult(remittance=None, header_problems=header_problems)
    ready: list[ExtractedRemitLine] = []
    in_review = list(extracted.lines_in_review)
    for line in extracted.lines:
        failed = _failing_spans(line, source, "")
        if failed:
            in_review.append(
                LineInReview(
                    line_number=line.line_number,
                    problems=[f"{p}: span does not match source" for p in failed],
                )
            )
        else:
            ready.append(line)
    in_review.sort(key=lambda r: r.line_number)
    return VerificationResult(
        remittance=extracted.model_copy(update={"lines": ready, "lines_in_review": in_review})
    )


def assemble(header: dict, lines: list[dict], source: str) -> VerificationResult:
    ready: list[ExtractedRemitLine] = []
    in_review: list[LineInReview] = []
    unidentified: list[str] = []
    for i, data in enumerate(lines):
        try:
            item = line_or_review(data)
        except KeyError:
            unidentified.append(f"lines.{i}.line_number: Field required")
            continue
        except ValidationError as exc:
            unidentified.append(f"lines.{i}.line_number: {exc.errors()[0]['msg']}")
            continue
        (in_review if isinstance(item, LineInReview) else ready).append(item)
    if unidentified:
        return VerificationResult(remittance=None, header_problems=unidentified)
    try:
        extracted = ExtractedRemittance.model_validate(
            {
                **header,
                "lines": ready,
                "lines_in_review": in_review,
                "source_sha256": source_hash(source),
            }
        )
    except ValidationError as exc:
        return VerificationResult(remittance=None, header_problems=_problems(exc))
    return apply_verification(extracted, source)


def resolve_review(extracted: ExtractedRemittance, line: ExtractedRemitLine) -> ExtractedRemittance:
    remaining = [r for r in extracted.lines_in_review if r.line_number != line.line_number]
    if len(remaining) == len(extracted.lines_in_review):
        raise ValueError(f"line {line.line_number} is not in review")
    lines = sorted([*extracted.lines, line], key=lambda l: l.line_number)
    return ExtractedRemittance.model_validate(
        {
            **{n: getattr(extracted, n) for n in ExtractedRemittance.model_fields},
            "lines": lines,
            "lines_in_review": remaining,
        }
    )
