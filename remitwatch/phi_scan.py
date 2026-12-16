"""PHI scanner over run artifacts and outbound prompts (owner SWE-A). WP-0 stub."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path


def scan_run(paths: Sequence[Path], texts: Sequence[str]) -> list:
    """Scan files (trace, run output dir, evals/latest.md) and prompt texts; return one hit per finding.

    Hits never contain the matched value. The harness uses only len(hits). Hit type is A's to define.
    """
    raise NotImplementedError("WP-A")
