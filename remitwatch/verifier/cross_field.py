"""verifier/cross_field: contract stubs (owner Chloe (SWE-C)). PLAN section 3 gives the semantics."""

from __future__ import annotations

from remitwatch.verifier.models import Finding, RuleInput


def r_order(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/cross_field")


def r_swap(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/cross_field")


def r_contractual(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/cross_field")


def r_balance(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/cross_field")


def r_coverage(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/cross_field")


def r_denied_carc(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/cross_field")
