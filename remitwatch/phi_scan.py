"""PHI scanner over run artifacts and outbound prompts (owner SWE-A; P1-4).

Detection is independent of the redactor: it looks for the actual synthetic identifiers in
data/golden/patients.json (names in patients.json and EOB form, bare first/last tokens, DOB in 5 formats,
member ids) plus the D9 canary and generic name/DOB/member/address/phone patterns. D11 business addresses
and phones (redact.ALLOWLIST) are never hits. A hit names the source, line and PHI class, never the value.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from remitwatch import redact

# D9: a synthetic canary patient that exists in no golden file. Tests and the #8 eval plant it; the scanner
# always looks for it, so a planted value that survives redaction is always a hit.
CANARY: dict[str, str] = {
    "name": "SYN-Canary Testpatient",
    "dob": "1999-09-09",
    "member_id": "M999999",
    "address": "742 Evergreen Terrace",
    "phone": "217-555-0100",
}

PATIENTS_PATH = Path(__file__).resolve().parent.parent / "data" / "golden" / "patients.json"

# Bare name tokens that are also ordinary words would make the scan cry wolf. Reviewed list; currently
# empty because no golden first/last name collides with text the pipeline emits (tested on all 50 redacted
# pages, the extraction system prompt, the reply schema and the recorded replies).
BARE_TOKEN_ALLOWLIST: frozenset[str] = frozenset()

_SELF_TEST = (
    f"Patient: {CANARY['name']}\nDOB: {CANARY['dob']}\nMember ID: {CANARY['member_id']}\n"
    f"Address: {CANARY['address']}\nPhone: {CANARY['phone']}\n"
)


class ScannerBlind(RuntimeError):
    """The scanner's self-test failed: it would miss PHI, so no scan result can be trusted."""


@dataclass(frozen=True, order=True)
class PhiHit:
    """One finding. Never carries the matched value."""

    source: str  # file path, or "text[i]" for the i-th text passed to scan_run
    line: int    # 1-based line in the source (0 = found only after decoding a whole-file JSON document)
    kind: str    # "name" | "dob" | "member_id" | "address" | "phone"

    def __str__(self) -> str:
        return f"{self.source}:{self.line}: {self.kind}"


def _dob_variants(iso: str) -> list[str]:
    d = date.fromisoformat(iso)
    mon = d.strftime("%b")
    return [iso, d.strftime("%m/%d/%Y"), d.strftime("%m/%d/%y"), d.strftime("%Y%m%d"),
            f"{d.month}/{d.day}/{d.year}", f"{mon} {d.day:02d}, {d.year}", f"{mon} {d.day}, {d.year}"]


def _alt(values: Iterable[str]) -> str:
    return "|".join(re.escape(v) for v in sorted(set(values), key=len, reverse=True))


@lru_cache(maxsize=1)
def _patterns() -> tuple[tuple[str, re.Pattern[str]], ...]:
    patients = json.loads(PATIENTS_PATH.read_text(encoding="utf-8"))  # missing file -> raise (fail loud)
    people = [{"name": p["name"], "dob": p["dob"], "member_ids": [c["member_id"] for c in p["coverages"]]}
              for p in patients]
    people.append({"name": CANARY["name"], "dob": CANARY["dob"], "member_ids": [CANARY["member_id"]]})
    names, tokens, dobs, mids = [], set(), [], []
    for p in people:
        first, last = p["name"].removeprefix("SYN-").split(" ", 1)
        names += [p["name"], f"SYN-{last.upper()}, {first.upper()}"]
        tokens |= {first, last}
        dobs += _dob_variants(p["dob"])
        mids += p["member_ids"]
    tokens = {t for t in tokens if t.lower() not in BARE_TOKEN_ALLOWLIST}
    return (
        ("name", re.compile(rf"(?:{_alt(names)})", re.I)),
        ("name", re.compile(rf"\b(?:{_alt(tokens)})\b", re.I)),
        ("name", re.compile(r"\bSYN-[A-Za-z'-]+")),
        ("dob", re.compile(rf"(?<!\d)(?:{_alt(dobs)})(?!\d)", re.I)),
        ("dob", re.compile(r"(?i:\b(?:DOB|Date of Birth|Birth Date)\b)[\"']?\s*[:=]?\s*[\"']?\d")),
        ("member_id", re.compile(rf"\b(?:{_alt(mids)})\b")),
        ("member_id", re.compile(r"\bM\d{6}\b")),
        ("address", re.compile(rf"(?:{_alt([CANARY['address']])})", re.I)),
        ("address", re.compile(  # same address shape as the redactor (house no., 1-4 capitalised words, suffix)
            r"(?<![Ll]ine )(?<!LINE )\b\d{1,5}[ \t]+(?:[A-Z][A-Za-z'.-]*[ \t]+){1,4}"
            r"(?i:ST|AVE|RD|BLVD|DR|LN|WAY|TERRACE|TER)\b")),
        ("phone", re.compile(r"(?<![\w-])\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?![\w-])")),
        ("phone", re.compile(r"\b1-800-555-\d{4}\b")),
    )


SIGNATURE_KEY = "signature"
_BLOB = re.compile(r"[A-Za-z0-9+/=_-]{16,}")  # base64-ish, no spaces


# Opaque provider blobs that are never scanned: (block type, key). Skipped only when the dict's own `type`
# matches AND the value is an opaque blob; never by key name or line prefix alone.
_OPAQUE_FIELDS = {"thinking": SIGNATURE_KEY, "redacted_thinking": "data"}


def _opaque_key(d: dict) -> str | None:
    """The key of d's opaque provider blob (thinking signature / redacted_thinking data), if genuine."""
    key = _OPAQUE_FIELDS.get(d.get("type")) if isinstance(d.get("type"), str) else None
    value = d.get(key) if key else None
    return key if isinstance(value, str) and _BLOB.fullmatch(value) else None


def _thinking_signatures(obj) -> set[str]:
    if isinstance(obj, dict):
        key = _opaque_key(obj)
        found = {obj[key]} if key else set()
        for v in obj.values():
            found |= _thinking_signatures(v)
        return found
    if isinstance(obj, list):
        return set().union(*(_thinking_signatures(v) for v in obj)) if obj else set()
    return set()

_ALLOW = re.compile(_alt(redact.ALLOWLIST), re.I)


def _line_kinds(line: str) -> set[str]:
    allowed = [m.span() for m in _ALLOW.finditer(line)]
    kinds = set()
    for kind, pattern in _patterns():
        if kind in kinds:
            continue
        for m in pattern.finditer(line):
            if not any(a <= m.start() and m.end() <= b for a, b in allowed):
                kinds.add(kind)
                break
    return kinds


def _strings(obj) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            if k == _opaque_key(obj):  # genuine opaque provider blob (thinking signature, redacted_thinking data)
                continue
            if isinstance(v, str):
                yield f"{k}: {v}"  # keep a label that lives in the key (e.g. "DOB": "...")
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _decoded_kinds(text: str) -> set[str] | None:
    """Kinds found in the string leaves of `text` if it is a JSON document (escapes like \\n decoded)."""
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[\"":
        return None
    try:
        obj = json.loads(stripped)
    except ValueError:
        return None
    kinds: set[str] = set()
    for s in _strings(obj):
        for sub in s.splitlines():
            kinds |= _line_kinds(sub)
    return kinds


def _json_doc(text: str):
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        return json.loads(stripped)
    except ValueError:
        return None


def _scan_text(source: str, text: str) -> set[PhiHit]:
    hits: set[PhiHit] = set()
    lines = text.splitlines()
    # Genuine thinking-block signatures in a pretty-printed JSON document, removed by exact value only.
    blobs = _thinking_signatures(_json_doc(text)) if len(lines) > 1 else set()
    for n, line in enumerate(lines, 1):
        decoded = _decoded_kinds(line)
        if decoded is not None:  # a JSON line: its decoded leaves (minus thinking signatures) are the content
            kinds = decoded
        else:
            for blob in blobs:
                line = line.replace(blob, " ")
            kinds = _line_kinds(line)
        hits |= {PhiHit(source, n, k) for k in kinds}
    if len(lines) > 1:  # a pretty-printed JSON document: decode it whole too
        found = {h.kind for h in hits}
        hits |= {PhiHit(source, 0, k) for k in (_decoded_kinds(text) or set()) - found}
    return hits


def self_test() -> list[PhiHit]:
    """Feed the scanner one value per PHI class; it must report exactly the 5 classes (P1-4 AC2)."""
    hits = sorted(_scan_text("self_test", _SELF_TEST))
    if {h.kind for h in hits} != set(redact.PLACEHOLDERS) or len(hits) != 5:
        raise ScannerBlind(f"self-test found {sorted(h.kind for h in hits)}")
    return hits


def _files(paths: Sequence[Path]) -> Iterable[Path]:
    for p in map(Path, paths):
        if p.is_dir():
            yield from sorted(f for f in p.rglob("*") if f.is_file())
        elif p.is_file():
            yield p  # a missing path (e.g. tracing disabled, no latest.md yet) has nothing to leak


def scan_run(paths: Sequence[Path], texts: Sequence[str]) -> list[PhiHit]:
    """Scan files (trace, run output dir, evals/latest.md; directories are walked, missing paths skipped)
    and prompt texts. Returns one PhiHit per (source, line, PHI class), sorted; [] means clean.

    Runs self_test() first and raises ScannerBlind if the scanner would miss a class.
    """
    self_test()
    hits: set[PhiHit] = set()
    for f in _files(paths):
        hits |= _scan_text(str(f), f.read_text(encoding="utf-8", errors="replace"))
    for i, text in enumerate(texts):
        hits |= _scan_text(f"text[{i}]", text)
    return sorted(hits)
