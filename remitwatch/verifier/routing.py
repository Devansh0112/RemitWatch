"""verifier/routing: contract stub (owner Chloe (SWE-C)). Called once from evalrun/pipeline.py.

Returns the remittance only when the verdict is "pass"; a review verdict goes to the ReviewQueue.
"""

from __future__ import annotations

from remitwatch.extraction import ExtractedRemittance
from remitwatch.extractor.service import ExtractionResult
from remitwatch.reference import ReferenceData
from remitwatch.verifier.models import ClaimContext, VerifierResult
from remitwatch.verifier.review_queue import ReviewQueue


def route_case(claim_id: str, extraction: ExtractionResult, page: str, ref: ReferenceData,
               context: ClaimContext | None, queue: ReviewQueue) -> tuple[VerifierResult, ExtractedRemittance | None]:
    raise NotImplementedError("verifier/routing")
