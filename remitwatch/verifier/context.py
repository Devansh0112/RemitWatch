"""verifier/context: contract stub (owner Chloe (SWE-C)). claims.json + patients.json coverages only."""

from __future__ import annotations

from pathlib import Path

from remitwatch.verifier.models import ClaimContext


def load_claim_contexts(golden_dir: Path) -> dict[str, ClaimContext]:
    raise NotImplementedError("verifier/context")
