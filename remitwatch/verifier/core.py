"""verifier/core: one VerifierResult per claim (owner Chloe (SWE-C)). PLAN section 2 "core.verify semantics".

EXTRACT-FAILED when the page failed, no claim reports `claim_id`, or the claim has no reply (found = the failure
category, never raw text).
DUP-CLAIM when more than one claim reports it. Otherwise every rule runs (no early exit), and each assembly problem
becomes a SCHEMA finding unless a SPAN-*/CODE-* finding covers the same field (equal, prefix or extension).
Findings are deduped and sorted before the result is built. Plain code: no clock, env, network or file reads.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from remitwatch.extraction import AssemblyResult
from remitwatch.extractor.reply import ReplyClaim
from remitwatch.extractor.service import ExtractionResult
from remitwatch.reference import ReferenceData
from remitwatch.verifier.models import (
    VERIFIER_VERSION,
    ClaimContext,
    Finding,
    Rule,
    RuleInput,
    VerifierResult,
    finding_key,
)
from remitwatch.verifier.registry import REGISTRY

_STRIP = (".proof", ".value")
_COVERING = ("SPAN-", "CODE-")


def _remit_date(reply: ReplyClaim | None) -> date | None:
    if reply is None:
        return None
    try:
        return date.fromisoformat(reply.remit_date.value)
    except ValueError:
        return None


def _payer_id(reply: ReplyClaim | None, ref: ReferenceData) -> str | None:
    if reply is None:
        return None
    try:
        return ref.payer_by_name(reply.payer_name.value).payer_id
    except LookupError:
        return None


def assembly_problems(result: AssemblyResult) -> tuple[str, ...]:
    """Header problems as they are, then each line-in-review problem as `lines.<line_number>.<problem>`."""
    out = list(result.header_problems)
    if result.remittance is not None:
        for review in result.remittance.lines_in_review:
            out += [f"lines.{review.line_number}.{p}" for p in review.problems]
    return tuple(out)


def _schema(problem: str) -> Finding:
    path, sep, message = problem.partition(": ")
    if not sep:
        path, message = "remittance", problem
    for suffix in _STRIP:
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break
    return Finding(field=path, rule_id="SCHEMA", expected=None, found=message, source_span=None)


def _covers(a: str, b: str) -> bool:
    return a == b or a.startswith(b + ".") or b.startswith(a + ".")


def _result(claim_id: str, sha: str, findings: list[Finding]) -> VerifierResult:
    unique = {f.model_dump_json(): f for f in findings}
    ordered = sorted(unique.values(), key=lambda f: (finding_key(f), f.model_dump_json()))
    return VerifierResult(claim_id=claim_id, source_sha256=sha, verifier_version=VERIFIER_VERSION,
                          status="review" if ordered else "pass", findings=ordered)


def _failed(category: str) -> Finding:
    return Finding(field="*", rule_id="EXTRACT-FAILED", expected=None, found=category, source_span=None)


def verify(extraction: ExtractionResult, *, claim_id: str, page: str, ref: ReferenceData,
           context: ClaimContext | None, rules: Mapping[str, Rule] | None = None) -> VerifierResult:
    rules = REGISTRY if rules is None else rules
    sha = extraction.audit.source_sha256
    if extraction.audit.failure is not None:
        return _result(claim_id, sha, [_failed(extraction.audit.failure.split(":", 1)[0].strip())])
    mine = [c for c in extraction.claims if c.reported_claim_id == claim_id]
    if not mine:
        return _result(claim_id, sha, [_failed("claim not reported")])
    if len(mine) > 1:
        return _result(claim_id, sha, [Finding(field="claim_id", rule_id="DUP-CLAIM", expected=None, found=claim_id,
                                               source_span=None)])
    claim = mine[0]
    if claim.reply is None:  # a legacy saved run: the reply-reading rules would all skip, so fail closed
        return _result(claim_id, sha, [_failed("no reply")])
    problems = assembly_problems(claim.result)
    inp = RuleInput(claim_id=claim_id, page=page, reply=claim.reply, remittance=claim.result.remittance,
                    assembly_problems=problems, remit_date=_remit_date(claim.reply),
                    payer_id=_payer_id(claim.reply, ref), context=context, ref=ref)
    findings: list[Finding] = []
    for rule_id in sorted(rules):
        findings += rules[rule_id](inp)
    covered = [f.field for f in findings if f.rule_id.startswith(_COVERING)]
    findings += [s for s in map(_schema, problems) if not any(_covers(s.field, c) for c in covered)]
    if claim.result.remittance is None and not problems:  # keeps "remittance non-None iff pass" true
        findings.append(Finding(field="remittance", rule_id="SCHEMA", expected=None, found="no remittance assembled",
                                source_span=None))
    return _result(claim_id, sha, findings)
