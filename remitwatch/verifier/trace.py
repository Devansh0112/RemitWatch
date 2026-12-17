"""verifier/trace: contract stub (owner Arjun (SWE-A)). Span "verify_checks", stage="verify".

Attributes are exactly SPAN_ATTRS: never field, found, expected or span text.
"""

from __future__ import annotations

from remitwatch.extractor.service import ExtractionResult
from remitwatch.reference import ReferenceData
from remitwatch.verifier.models import ClaimContext, VerifierResult

SPAN_ATTRS = frozenset({"claim_id", "stage", "status", "source_sha256", "instructions_version", "verifier_version",
                        "findings_count", "rule_ids", "rules_run"})


def traced_verify(extraction: ExtractionResult, *, claim_id: str, page: str, ref: ReferenceData,
                  context: ClaimContext | None) -> VerifierResult:
    raise NotImplementedError("verifier/trace")


def span_attributes(result: VerifierResult, *, rules_run: int, instructions_version: str) -> dict[str, str | int]:
    raise NotImplementedError("verifier/trace")
