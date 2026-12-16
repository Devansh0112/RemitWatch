"""Proposal store (PLAN section 3.6, D10; owner SWE-C).

In memory plus an optional JSON-lines file. Proposals are inert: every record has status
"pending_approval" and nothing in this run acts on one (non-negotiable 3). The idempotency key is the
identity: adding the same key twice keeps one record (non-negotiable 4). Only redact.redact_obj output is
ever written to disk (non-negotiable 5); the file is opened only at `path`.
"""

from __future__ import annotations

import json
from pathlib import Path

from remitwatch import redact
from remitwatch.agent.models import DenialExplanation


class ProposalStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = None if path is None else Path(path)
        self._items: dict[str, DenialExplanation] = {}
        if self._path is not None and self._path.exists():
            for line in self._path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    e = DenialExplanation.model_validate_json(line)
                    self._items.setdefault(e.idempotency_key, e)

    def add(self, e: DenialExplanation) -> str:
        """Returns the key; the same key twice = one record."""
        key = e.idempotency_key
        if key in self._items:
            return key
        if self._path is not None:
            safe = redact.redact_obj(e.model_dump(mode="json"))
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(safe, sort_keys=True) + "\n")
        self._items[key] = e
        return key

    def all(self) -> list[DenialExplanation]:
        return list(self._items.values())

    def __len__(self) -> int:
        return len(self._items)
