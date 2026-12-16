"""PHI redaction (PLAN section 3.2; owner SWE-A).

WP-0 contract body: identity redaction. A replaces the bodies with the regex pattern set; invariants:
newline count unchanged, idempotent, fail-closed (any internal error raises RedactionError).
"""

from __future__ import annotations

from typing import TypeVar

from remitwatch.llm.types import LLMRequest

T = TypeVar("T")

PLACEHOLDERS = {"name": "[NAME]", "dob": "[DOB]", "member_id": "[MEMBER_ID]", "address": "[ADDRESS]",
                "phone": "[PHONE]"}
ALLOWLIST: frozenset[str] = frozenset(
    {"120 MAIN ST", "PO BOX 4400", "2200 Harbor Way", "1-800-555-0140", "1-800-555-0190"}  # D11
)
PHI_KEYS: frozenset[str] = frozenset(
    {"name", "patient_name", "dob", "date_of_birth", "member_id", "address", "phone"}
)


class RedactionError(Exception):
    """Redaction failed; callers drop the record (tracing) or refuse to send (guard)."""


def redact_text(text: str) -> str:
    return text  # contract body (WP-A replaces)


def redact_obj(obj: T) -> T:
    """dict/list/tuple/str/BaseModel; values under PHI_KEYS -> placeholder; other str -> redact_text."""
    return obj  # contract body: identity (WP-A replaces)


def redact_request(req: LLMRequest) -> LLMRequest:
    """system + every TextBlock.text + ToolResultBlock.content + ToolUseBlock.input."""
    return req  # contract body: identity (WP-A replaces)
