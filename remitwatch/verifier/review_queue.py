"""verifier/review_queue: the biller review queue (owner Chloe (SWE-C)). A file, not a tool (non-negotiable 3).

In memory plus a JSON-lines file at `path`, like the proposal store (D10). Each entry is keyed by
idempotency_key = sha256(claim_id|source_sha256|verifier_version|",".join(sorted(rule_ids))) with the rule ids
unique, so storing the same result twice keeps one entry, also across runs that reuse the file (non-negotiable 4).
field/found/expected/span text go through redact.redact_text before anything is written (non-negotiable 5).
Nothing here approves, resolves or acts on an entry.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from remitwatch import redact
from remitwatch.verifier.models import Finding, VerifierResult


def _rule_ids(result: VerifierResult) -> list[str]:
    return sorted({f.rule_id for f in result.findings})


def idempotency_key(result: VerifierResult) -> str:
    raw = "|".join([result.claim_id, result.source_sha256, result.verifier_version, ",".join(_rule_ids(result))])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _text(value: str | None) -> str | None:
    return None if value is None else redact.redact_text(value)


def _safe(f: Finding) -> dict:
    span = None
    if f.source_span is not None:  # offsets kept, text redacted (so not re-validated as a Span)
        span = {"kind": "span", "start": f.source_span.start, "end": f.source_span.end,
                "text": redact.redact_text(f.source_span.text)}
    return {"field": _text(f.field), "rule_id": f.rule_id, "expected": _text(f.expected), "found": _text(f.found),
            "source_span": span}


class ReviewQueue:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._keys: set[str] = set()
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._keys.add(json.loads(line)["idempotency_key"])

    def add(self, result: VerifierResult) -> bool:
        """False if an entry with this key is already stored. Only review results belong here."""
        if result.status != "review":
            raise ValueError("only a review result goes to biller review")
        key = idempotency_key(result)
        if key in self._keys:
            return False
        entry = {"idempotency_key": key, "claim_id": result.claim_id, "source_sha256": result.source_sha256,
                 "verifier_version": result.verifier_version, "status": result.status,
                 "rule_ids": _rule_ids(result), "findings": [_safe(f) for f in result.findings]}
        line = json.dumps(entry, sort_keys=True)  # built (and redacted) in full before the file is touched
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        self._keys.add(key)
        return True

    def __len__(self) -> int:
        return len(self._keys)
