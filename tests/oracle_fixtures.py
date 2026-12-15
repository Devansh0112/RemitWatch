"""Rendered pages and oracle replies, plus helpers to damage a reply on purpose."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from pydantic import BaseModel

from remitwatch.extraction import Extracted
from remitwatch.extractor.reply import ModelReply, Quote, QuotedValue, ReplyClaim

EOBS = Path(__file__).resolve().parent.parent / "data" / "eobs"


@cache
def _oracle_json() -> dict:
    return json.loads((EOBS / "oracle.json").read_text())


def claim_ids() -> list[str]:
    return sorted(_oracle_json())


def page(cid: str) -> str:
    return (EOBS / f"{cid}.txt").read_text(encoding="utf-8")


def oracle(cid: str) -> ReplyClaim:
    """A fresh copy every call, safe to mutate."""
    return ModelReply.model_validate(_oracle_json()[cid]).claims[0]


def oracle_reply(cid: str) -> ModelReply:
    return ModelReply.model_validate(_oracle_json()[cid])


def quote_on(source: str, line: str, text: str, value: str | None = None, nth: int = 1) -> QuotedValue:
    """A QuotedValue quoting text on the given labelled line (source kept for readability at call sites)."""
    return QuotedValue(value=value if value is not None else text,
                       quote=Quote(text=text, line=line, occurrence=nth))


def proofs(node) -> list:
    """Every proof in an extracted model tree."""
    out = []
    if isinstance(node, Extracted):
        return [node.proof]
    if isinstance(node, BaseModel):
        for name in type(node).model_fields:
            out += proofs(getattr(node, name))
    elif isinstance(node, list):
        for item in node:
            out += proofs(item)
    return out
