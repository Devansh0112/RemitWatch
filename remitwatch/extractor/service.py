"""The extraction service: page text in, checked extracted remittances out.

The model only reads. Code proves every value, calls assemble() with Span
proofs only, then checks codes, line balance and claim totals.
"""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel, ConfigDict, ValidationError

from remitwatch.extraction import AssemblyResult, source_hash
from remitwatch.extractor.build import build_and_assemble
from remitwatch.extractor.checks import check_lines, check_totals
from remitwatch.extractor.locate import label_lines
from remitwatch.extractor.readers import INSTRUCTIONS_VERSION, PageReader, ReaderError
from remitwatch.extractor.reply import ModelReply, ReplyClaim
from remitwatch.reference import ReferenceData


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClaimResult(_Out):
    reported_claim_id: str | None
    result: AssemblyResult
    totals_checked: bool = False  # legacy: saved runs still load (extra="forbid")
    reply: ReplyClaim | None = None  # the model's claim before anything is dropped; the verifier reads it


class AuditRecord(_Out):
    source_sha256: str
    model: str | None
    instructions_version: str
    raw_reply: str | None
    table_versions: dict[str, str]
    failure: str | None


class ExtractionResult(_Out):
    claims: list[ClaimResult]
    audit: AuditRecord


def extract(source: str, reader: PageReader, ref: ReferenceData) -> ExtractionResult:
    audit = {
        "source_sha256": source_hash(source),
        "model": None,
        "instructions_version": INSTRUCTIONS_VERSION,
        "raw_reply": None,
        "table_versions": ref.versions,
        "failure": None,
    }

    def failed(reason: str) -> ExtractionResult:
        return ExtractionResult(claims=[], audit=AuditRecord(**{**audit, "failure": reason}))

    try:
        raw, model = reader.read(label_lines(source))
    except ReaderError as exc:
        return failed(f"reader failed: {exc}")
    except Exception as exc:  # a failed call is a page failure, never an exception
        return failed(f"reader failed: {type(exc).__name__}: {exc}")
    audit.update(model=model, raw_reply=raw)
    try:
        reply = ModelReply.model_validate_json(raw)
    except ValidationError as exc:
        return failed(f"reply has the wrong shape: {exc.error_count()} errors")
    if not reply.claims:
        return failed("reply holds no claims")

    seen = Counter(c.claim_id.value for c in reply.claims)
    claims: list[ClaimResult] = []
    for claim in reply.claims:
        cid = claim.claim_id.value
        if seen[cid] > 1:
            result = AssemblyResult(
                remittance=None,
                header_problems=[f"claim_id: {cid} is reported more than once on this page"],
            )
            claims.append(ClaimResult(reported_claim_id=cid, result=result, totals_checked=False, reply=claim))
            continue
        result = build_and_assemble(claim, source, ref)
        checked, problem = check_totals(claim, source)
        if problem:
            result = AssemblyResult(
                remittance=None, header_problems=[*result.header_problems, problem]
            )
        else:
            result = check_lines(result, ref)
        claims.append(
            ClaimResult(
                reported_claim_id=claim.claim_id.value, result=result, totals_checked=checked, reply=claim
            )
        )
    return ExtractionResult(claims=claims, audit=AuditRecord(**audit))
