"""Shared fixtures for the explainer tests: golden claims, saved Opus extractions, pages, matches.

Everything is read from files in the repo (synthetic data, D9). No LLM, no network.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from remitwatch.agent.tools import ContextStore
from remitwatch.extraction import ExtractedRemittance
from remitwatch.matcher import MatchResult, match_remittance
from remitwatch.models import AnswerKey, Claim
from remitwatch.reference import ReferenceData, load_reference_data

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "golden"
EOBS = ROOT / "data" / "eobs"
RUN_DIR = EOBS / "runs" / "claude-opus-5-5"

DENIED_LINES = [
    ("CLM-0003", 1), ("CLM-0006", 1), ("CLM-0008", 2), ("CLM-0010", 1), ("CLM-0014", 1),
    ("CLM-0019", 1), ("CLM-0022", 1), ("CLM-0025", 1), ("CLM-0027", 1),
]


@lru_cache(maxsize=1)
def ref() -> ReferenceData:
    return load_reference_data()


def claims() -> dict[str, Claim]:
    return {c["claim_id"]: Claim.model_validate(c) for c in json.loads((GOLDEN / "claims.json").read_text())}


def pages() -> dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(EOBS.glob("CLM-*.txt"))}


def remittances() -> dict[str, ExtractedRemittance]:
    out: dict[str, ExtractedRemittance] = {}
    for p in sorted(RUN_DIR.glob("CLM-*.json")):
        data = json.loads(p.read_text())
        for c in data["claims"]:
            r = c["result"]["remittance"]
            if c["reported_claim_id"] == p.stem and r is not None:
                out[p.stem] = ExtractedRemittance.model_validate(r)
    return out


def matches(rems: dict[str, ExtractedRemittance] | None = None) -> dict[str, MatchResult]:
    rems = remittances() if rems is None else rems
    return {cid: match_remittance(r.to_plain(), ref()) for cid, r in rems.items()}


def store() -> ContextStore:
    rems = remittances()
    return ContextStore(claims(), matches(rems), rems, pages())


def answer_key() -> AnswerKey:
    return AnswerKey.model_validate_json((GOLDEN / "expected.json").read_text())


# ---------- scripted-model helpers ----------

from contextlib import contextmanager  # noqa: E402

from remitwatch.agent.scripted import ScriptedClient, reply  # noqa: E402
from remitwatch.llm.types import LLMRequest, TextBlock, ToolUseBlock  # noqa: E402


def sequence_client(*steps) -> ScriptedClient:
    """Each step is a callable (request -> LLMResponse) or a list of blocks; the last one repeats."""

    def respond(request: LLMRequest):
        step = steps[min(len(client.calls) - 1, len(steps) - 1)]
        return step(request) if callable(step) else reply(request, step)

    client = ScriptedClient(respond)
    return client


def tool(name: str, i: int = 0, **args) -> ToolUseBlock:
    return ToolUseBlock(id=f"t{i}", name=name, input=args)


def final(obj) -> list:
    return [TextBlock(text=obj if isinstance(obj, str) else json.dumps(obj))]


class SpanSpy:
    """Stands in for tracing.span (A's exporter is a stub on this branch); records name + attrs."""

    def __init__(self) -> None:
        self.spans: list[tuple[str, dict]] = []

    @contextmanager
    def __call__(self, name: str, **attrs):
        record = dict(attrs)
        self.spans.append((name, record))

        class _Handle:
            def set(self, **more):
                record.update(more)

            def fail(self, exc, status="error"):
                record["status"] = status

        yield _Handle()

    def named(self, name: str) -> list[dict]:
        return [a for n, a in self.spans if n == name]
