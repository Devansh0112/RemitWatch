"""verifier/spans: contract stubs (owner Arjun (SWE-A)). PLAN section 3 gives the semantics."""

from __future__ import annotations

from remitwatch.verifier.models import Finding, RuleInput


def span_missing(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/spans")


def span_not_found(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/spans")


def span_mismatch(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/spans")


def span_offset(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/spans")


def span_adj_line(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/spans")
