"""Plain-code checks on explainer outcomes (BACKLOG P2-5 AC2-AC4; owner SWE-C). No LLM judge.

A denied line in the answer key passes when its outcome is `completed` and its proposal:
- is "pending_approval" with the idempotency key derived from its task;
- carries the key's group code, CARC, RARCs and category (the matcher's values, non-negotiable 1);
- names f"{group}-{carc}" and every RARC in the explanation;
- has fix.action == CATEGORY_TO_FIX[category];
- has at least one remittance_span citation, and every one carries a span whose text equals the quote.
(Page-level span verification happens in the loop, which has the page; this checker sees outcomes only.)
A proposal for a line the key does not deny is listed as a failure and takes one off `passed`.
"""

from __future__ import annotations

from remitwatch.agent.models import CATEGORY_TO_FIX, AgentOutcome, idempotency_key
from remitwatch.models import AnswerKey, ExpectedDenial, _Strict


class ExplainScore(_Strict):
    passed: int
    total: int
    failures: list[str]


def _problems(outcome: AgentOutcome, want: ExpectedDenial) -> list[str]:
    e = outcome.explanation
    if outcome.status != "completed" or e is None:
        return [f"not completed ({outcome.status}/{outcome.terminated_by})"]
    out: list[str] = []
    if e.status != "pending_approval":
        out.append(f"status {e.status}")
    if e.idempotency_key != idempotency_key(outcome.task):
        out.append("idempotency key not derived from the task")
    got = (e.group_code, e.carc, list(e.rarcs), e.category)
    exp = (want.group_code, want.carc, list(want.rarcs), want.category)
    if got != exp:
        out.append(f"denial {got} != key {exp}")
    code = f"{want.group_code}-{want.carc}"
    missing = [c for c in (code, *want.rarcs) if c not in e.explanation]
    if missing:
        out.append(f"explanation does not name {', '.join(missing)}")
    if e.fix.action != CATEGORY_TO_FIX[want.category]:
        out.append(f"fix {e.fix.action} != {CATEGORY_TO_FIX[want.category]}")
    remit = [c for c in e.citations if c.source == "remittance_span"]
    if not remit:
        out.append("no remittance_span citation")
    if any(c.span is None or c.span.text != c.quote for c in remit):
        out.append("a remittance_span citation does not resolve")
    return out


def score_explanations(outcomes: list[AgentOutcome], key: AnswerKey) -> ExplainScore:
    """total = denied lines in key (9)."""
    denied = {(cid, line.line_number): line.denial
              for cid, claim in key.claims.items() for line in claim.lines if line.denial is not None}
    by_line: dict[tuple[str, int], list[AgentOutcome]] = {}
    for o in outcomes:
        by_line.setdefault((o.task.claim_id, o.task.line_number), []).append(o)

    passed = 0
    failures: list[str] = []
    for (cid, n), want in sorted(denied.items()):
        found = by_line.get((cid, n), [])
        if not found:
            failures.append(f"{cid} line {n}: no outcome")
            continue
        best = next((o for o in found if o.status == "completed"), found[0])
        problems = _problems(best, want)
        if problems:
            failures.append(f"{cid} line {n}: " + "; ".join(problems))
        else:
            passed += 1
    extras = sorted(k for k, os in by_line.items()
                    if k not in denied and any(o.explanation is not None for o in os))
    for cid, n in extras:
        failures.append(f"{cid} line {n}: proposal for a line the key does not deny")
    return ExplainScore(passed=max(0, passed - len(extras)), total=len(denied), failures=failures)
