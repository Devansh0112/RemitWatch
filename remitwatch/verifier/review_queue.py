"""verifier/review_queue: contract stub (owner Chloe (SWE-C)).

idempotency_key = sha256(claim_id|source_sha256|verifier_version|",".join(sorted(rule_ids)));
found/expected/span text go through redact.redact_text before they are stored.
"""

from __future__ import annotations

from pathlib import Path

from remitwatch.verifier.models import VerifierResult


class ReviewQueue:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def add(self, result: VerifierResult) -> bool:
        raise NotImplementedError("verifier/review_queue")


def idempotency_key(result: VerifierResult) -> str:
    raise NotImplementedError("verifier/review_queue")
