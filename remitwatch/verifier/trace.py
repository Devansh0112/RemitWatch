"""verifier/trace: the "verify_checks" span (owner Arjun (SWE-A)); stage="verify". OBS story, PLAN section 2.

Attributes are exactly SPAN_ATTRS: ids, versions, status and counts. Never a finding's field, found, expected or
span text: those can hold page text (a payer name, a quoted value) and belong only in the redacted review queue.
tracing.SpanHandle.set and the JSONL exporter still redact every string twice; this allowlist is the first line.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from remitwatch import tracing
from remitwatch.reference import ReferenceData
from remitwatch.verifier import core
from remitwatch.verifier.models import ClaimContext, VerifierResult
from remitwatch.verifier.registry import REGISTRY

if TYPE_CHECKING:  # annotation only: BACKLOG V1-2 AC3 (C->A review #7)
    from remitwatch.extractor.service import ExtractionResult

SPAN_ATTRS = frozenset({"claim_id", "stage", "status", "source_sha256", "instructions_version", "verifier_version",
                        "findings_count", "rule_ids", "rules_run"})
SPAN_NAME = "verify_checks"
STAGE = "verify"
_ROUTING_ONLY = frozenset({"EXTRACT-FAILED", "DUP-CLAIM"})  # core.verify decides these before running any rule


def span_attributes(result: VerifierResult, *, rules_run: int, instructions_version: str) -> dict[str, str | int]:
    attrs: dict[str, str | int] = {
        "claim_id": result.claim_id,
        "stage": STAGE,
        "status": result.status,
        "source_sha256": result.source_sha256,
        "instructions_version": instructions_version,
        "verifier_version": result.verifier_version,
        "findings_count": len(result.findings),
        "rule_ids": ",".join(sorted({f.rule_id for f in result.findings})),
        "rules_run": int(rules_run),
    }
    if set(attrs) != SPAN_ATTRS:  # fail closed if the two ever drift apart
        raise ValueError("verify_checks attributes differ from SPAN_ATTRS")
    return attrs


def _rules_run(result: VerifierResult) -> int:
    return 0 if any(f.rule_id in _ROUTING_ONLY for f in result.findings) else len(REGISTRY)


def traced_verify(extraction: ExtractionResult, *, claim_id: str, page: str, ref: ReferenceData,
                  context: ClaimContext | None) -> VerifierResult:
    """core.verify inside a "verify_checks" span (a child of the current span, e.g. pipeline.case).

    An exception escaping core.verify is recorded on the span (redacted type and message) and re-raised.
    """
    with tracing.span(SPAN_NAME, claim_id=claim_id, stage=STAGE) as handle:
        result = core.verify(extraction, claim_id=claim_id, page=page, ref=ref, context=context, rules=None)  # REGISTRY
        handle.set(**span_attributes(result, rules_run=_rules_run(result),
                                     instructions_version=extraction.audit.instructions_version))
    return result
