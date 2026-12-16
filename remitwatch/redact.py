"""PHI redaction (PLAN section 3.2; owner SWE-A).

One pure, deterministic redactor for every outbound path: traces, logs, prompts sent to a model, saved
outputs. Pure regex, no data files, no network.

Invariants (tested): newline count unchanged (redaction works line by line), idempotent (placeholders are
never re-matched), D11 ALLOWLIST substrings and business identifiers (`CLM-n`, `PCNn`, `PT-n`) are never
replaced, fail-closed (any internal error raises RedactionError; callers drop the record or refuse to send).
Not PHI here: claim id, patient_ref, ICN, NPI, CPT, CARC/RARC, money, dates of service, provider names.
"""

from __future__ import annotations

import re
from typing import TypeVar

from pydantic import BaseModel

from remitwatch.llm.types import LLMRequest, TextBlock, ToolResultBlock, ToolUseBlock

T = TypeVar("T")

PLACEHOLDERS = {"name": "[NAME]", "dob": "[DOB]", "member_id": "[MEMBER_ID]", "address": "[ADDRESS]",
                "phone": "[PHONE]"}
ALLOWLIST: frozenset[str] = frozenset(
    {"120 MAIN ST", "PO BOX 4400", "2200 Harbor Way", "1-800-555-0140", "1-800-555-0190"}  # D11
)
PHI_KEYS: frozenset[str] = frozenset(
    {"name", "patient_name", "dob", "date_of_birth", "member_id", "address", "phone"}
)

_KEY_CLASS = {"name": "name", "patient_name": "name", "dob": "dob", "date_of_birth": "dob",
              "member_id": "member_id", "address": "address", "phone": "phone"}


class RedactionError(Exception):
    """Redaction failed; callers drop the record (tracing) or refuse to send (guard)."""


# A label's value runs to the first run of 2+ spaces, a double quote, or the end of the line.
_VALUE = r"(?P<v>[^\s\"](?:[^\n\"]*?[^\s\"])?)(?=[ \t]{2,}|\"|[ \t]*\r?$)"

# (class, pattern). Patterns with a `v` group replace only that group.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Quoted "key": "value" / 'key': 'value' for PHI keys, optionally patient_-prefixed (JSON tool results,
    # logged dicts and their Python reprs).
    *[(cls, re.compile(rf"([\"'])(?:patient_)?{key}\1\s*:\s*([\"'])(?P<v>(?:(?!\2).)+)\2", re.I))
      for key, cls in _KEY_CLASS.items()],
    # Label-anchored values.
    ("name", re.compile(r"\bNAME[ \t]+" + _VALUE)),
    ("name", re.compile(r"(?i:\bPatient(?: Name)?:)[ \t]*" + _VALUE)),
    ("member_id", re.compile(r"\bMID[ \t]+" + _VALUE)),
    ("member_id", re.compile(r"(?i:\bMember(?: ID)?:)[ \t]*" + _VALUE)),
    ("dob", re.compile(r"(?i:\b(?:DOB|Date of Birth|Birth Date)\b)[ \t]*:?[ \t]*" + _VALUE)),
    # Free-standing patterns.
    ("name", re.compile(r"\bSYN-[A-Za-z'-]+(?:, ?[A-Za-z'-]+| [A-Za-z'-]+)?")),
    ("member_id", re.compile(r"\bM\d{6}\b")),
    ("phone", re.compile(r"(?<![\w-])\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?![\w-])")),
    ("phone", re.compile(r"\b1-\d{3}-\d{3}-\d{4}\b")),
    ("address", re.compile(
        r"\b\d{1,5}\s+[A-Z][A-Za-z ]+\s(?i:ST|AVE|RD|BLVD|DR|LN|WAY|TERRACE|TER)\b")),
]

# Never replaced: D11 business addresses/phones, business identifiers, and placeholders (idempotency).
_PROTECTED = re.compile(
    "|".join(
        [re.escape(a) for a in sorted(ALLOWLIST, key=len, reverse=True)]
        + [r"\bCLM-\d+", r"\bPCN\d+", r"\bPT-\d+"]
        + [re.escape(p) for p in PLACEHOLDERS.values()]
    ),
    re.I,
)


def _redact_line(line: str) -> str:
    protected = [m.span() for m in _PROTECTED.finditer(line)]
    candidates: list[tuple[int, int, str]] = []
    for cls, pattern in _PATTERNS:
        for m in pattern.finditer(line):
            start, end = m.span("v") if "v" in pattern.groupindex else m.span()
            for p_start, p_end in protected:
                if p_start <= start < p_end:  # starts inside a protected token: not PHI
                    start = end = -1
                    break
                if start < p_start < end:  # runs into a protected token: stop before it
                    end = p_start
            if start < 0:
                continue
            while end > start and line[end - 1] in " \t,;'":  # a closing quote is not part of a name
                end -= 1
            if end > start:
                candidates.append((start, end, cls))
    candidates.sort(key=lambda c: (c[0], -(c[1] - c[0])))
    chosen: list[tuple[int, int, str]] = []
    for c in candidates:
        if not chosen or c[0] >= chosen[-1][1]:
            chosen.append(c)
    for start, end, cls in reversed(chosen):
        line = line[:start] + PLACEHOLDERS[cls] + line[end:]
    return line


def redact_text(text: str) -> str:
    """Replace every PHI value in `text` with its placeholder. Raises RedactionError on any failure."""
    try:
        if not isinstance(text, str):
            raise TypeError(f"redact_text needs str, got {type(text).__name__}")
        return "\n".join(_redact_line(line) for line in text.split("\n"))
    except RedactionError:
        raise
    except Exception as exc:
        raise RedactionError(f"redaction failed: {type(exc).__name__}") from exc


def is_phi_key(key: str) -> bool:
    """True for a PHI_KEYS key (any case), optionally prefixed with `patient_` (e.g. patient_dob)."""
    return _key_class(key) is not None


def _key_class(key: str) -> str | None:
    k = key.lower()
    if k not in PHI_KEYS:
        k = k.removeprefix("patient_")
    return _KEY_CLASS.get(k) if k in PHI_KEYS else None


def placeholder_for_key(key: str) -> str:
    """The placeholder that replaces any value stored under PHI key `key`."""
    cls = _key_class(key)
    if cls is None:
        raise KeyError(key)
    return PLACEHOLDERS[cls]


def _obj(obj, key: str | None):
    if key is not None and obj is not None and is_phi_key(key):
        return placeholder_for_key(key)
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        return {(redact_text(k) if isinstance(k, str) else k): _obj(v, k if isinstance(k, str) else None)
                for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set, frozenset)):
        return type(obj)(_obj(v, None) for v in obj)
    if isinstance(obj, BaseModel):
        # model_copy does not re-validate, so a placeholder in a typed field cannot raise here.
        return obj.model_copy(update={f: _obj(getattr(obj, f), f) for f in type(obj).model_fields})
    return obj


def redact_obj(obj: T) -> T:
    """dict/list/tuple/set/str/BaseModel; values under PHI_KEYS (any case) -> placeholder; other str ->
    redact_text. Returns a new object; the input is not mutated. Raises RedactionError on any failure."""
    try:
        return _obj(obj, None)
    except RedactionError:
        raise
    except Exception as exc:
        raise RedactionError(f"redaction failed: {type(exc).__name__}") from exc


def _block(block):
    if isinstance(block, TextBlock):
        return block.model_copy(update={"text": redact_text(block.text)})
    if isinstance(block, ToolResultBlock):
        return block.model_copy(update={"content": redact_text(block.content)})
    if isinstance(block, ToolUseBlock):
        return block.model_copy(update={"input": redact_obj(block.input)})
    raise TypeError(f"unknown block type {type(block).__name__}")


def redact_request(req: LLMRequest) -> LLMRequest:
    """system + every TextBlock.text + ToolResultBlock.content + ToolUseBlock.input. Returns a new request."""
    try:
        messages = [m.model_copy(update={"content": [_block(b) for b in m.content]}) for m in req.messages]
        return req.model_copy(update={"system": redact_text(req.system), "messages": messages})
    except RedactionError:
        raise
    except Exception as exc:
        raise RedactionError(f"redaction failed: {type(exc).__name__}") from exc
