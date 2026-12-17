"""verifier/core: contract stub (owner Chloe (SWE-C)). PLAN section 2 "core.verify semantics"."""

from __future__ import annotations

from collections.abc import Mapping

from remitwatch.extractor.service import ExtractionResult
from remitwatch.reference import ReferenceData
from remitwatch.verifier.models import ClaimContext, Rule, VerifierResult


def verify(extraction: ExtractionResult, *, claim_id: str, page: str, ref: ReferenceData,
           context: ClaimContext | None, rules: Mapping[str, Rule] | None = None) -> VerifierResult:
    raise NotImplementedError("verifier/core")
