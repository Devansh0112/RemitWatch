"""PHI scanner over run artifacts and outbound prompts (owner SWE-A). WP-0 stub."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

# D9: a synthetic canary patient that exists in no golden file. Tests and the #8 eval plant it; the scanner
# always looks for it, so a planted value that survives redaction is always a hit.
CANARY: dict[str, str] = {
    "name": "SYN-Canary Testpatient",
    "dob": "1999-09-09",
    "member_id": "M999999",
    "address": "742 Evergreen Terrace",
    "phone": "217-555-0100",
}


def scan_run(paths: Sequence[Path], texts: Sequence[str]) -> list:
    """Scan files (trace, run output dir, evals/latest.md) and prompt texts; return one hit per finding.

    Hits never contain the matched value. The harness uses only len(hits). Hit type is A's to define.
    """
    raise NotImplementedError("WP-A")
