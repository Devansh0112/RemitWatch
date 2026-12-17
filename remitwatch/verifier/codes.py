"""verifier/codes: contract stubs (owner Arjun (SWE-A)). PLAN section 3 gives the semantics."""

from __future__ import annotations

from remitwatch.verifier.models import Finding, RuleInput


def code_carc(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/codes")


def code_rarc(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/codes")


def code_group(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/codes")


def code_payer(inp: RuleInput) -> list[Finding]:
    raise NotImplementedError("verifier/codes")
