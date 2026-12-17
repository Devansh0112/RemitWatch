"""verifier/routing: pass goes on to matching; review goes to the biller review queue (owner Chloe (SWE-C)).

Called once from evalrun/pipeline.py. The verdict comes from trace.traced_verify, which opens the "verify_checks"
span. Any finding sends the WHOLE remittance to review (OD1): the remittance is returned only on "pass", so a
review claim never reaches match_remittance or the explainer (the explainer only sees matched claims).
"""

from __future__ import annotations

from remitwatch.extraction import ExtractedRemittance
from remitwatch.extractor.service import ExtractionResult
from remitwatch.reference import ReferenceData
from remitwatch.verifier import trace
from remitwatch.verifier.models import ClaimContext, VerifierResult
from remitwatch.verifier.review_queue import ReviewQueue


def route_case(claim_id: str, extraction: ExtractionResult, page: str, ref: ReferenceData,
               context: ClaimContext | None, queue: ReviewQueue) -> tuple[VerifierResult, ExtractedRemittance | None]:
    verdict = trace.traced_verify(extraction, claim_id=claim_id, page=page, ref=ref, context=context)
    if verdict.status == "review":
        queue.add(verdict)
        return verdict, None
    claim = next(c for c in extraction.claims if c.reported_claim_id == claim_id)  # pass => exactly one claim
    if claim.result.remittance is None:  # core.verify never passes this; fail closed if it ever did
        raise ValueError(f"{claim_id}: pass verdict without a remittance")
    return verdict, claim.result.remittance
