"""Grade matcher results against the golden answer key.

One comparison, three levels: accuracy (claims that match exactly), totals
(as the key counts them) and every difference. The matcher's test passes only
when there are no differences.
"""
from __future__ import annotations

from remitwatch.matcher import MatchedLine, MatchResult
from remitwatch.models import AnswerKey, AnswerKeySummary, ExpectedClaim, ExpectedDenial, _Strict


class GradeReport(_Strict):
    claims: int
    claims_matching: int
    expected_totals: AnswerKeySummary
    actual_totals: AnswerKeySummary
    differences: list[str]

    @property
    def accuracy(self) -> float:
        return self.claims_matching / self.claims if self.claims else 0.0


# A denial as the key sees it: (group, reason code, supplemental remarks, category).
# Plain values, not the key's model, because the key's model has no room for a
# blank category and a blank must show up as a difference, not a crash.
_KeyDenial = tuple[str, str, tuple[str, ...], str | None]


def _from_key(d: ExpectedDenial | None) -> _KeyDenial | None:
    return None if d is None else (d.group_code, d.carc, tuple(d.rarcs), d.category)


def _from_line(line: MatchedLine) -> _KeyDenial | None:
    """One denial per line, with the line's supplemental remarks."""
    if not line.denials:
        return None
    d = line.denials[0]
    return (d.group_code, d.carc, tuple(line.remarks), d.category)


def _describe(d: _KeyDenial | None, with_category: bool = False) -> str:
    if d is None:
        return "none"
    group, carc, rarcs, category = d
    text = f"{group}-{carc}"
    if rarcs:
        text += f" with {', '.join(rarcs)}"
    if with_category:
        text += f" (category {category or 'blank'})"
    return text


def _compare(claim_id: str, result: MatchResult, expected: ExpectedClaim) -> list[str]:
    diffs: list[str] = []
    if result.status != expected.status:
        diffs.append(f"{claim_id} status: expected {expected.status}, got {result.status}")

    matched = {l.line_number: l for l in result.lines}
    unmatched = {u.line_number: u for u in result.lines_not_matched}
    expected_lines = {l.line_number: l for l in expected.lines}

    for n, exp in sorted(expected_lines.items()):
        where = f"{claim_id} line {n}"
        if n in unmatched:
            diffs.append(f"{where} not matched: {unmatched[n].reason}")
            continue
        if n not in matched:
            diffs.append(f"{where} missing from results")
            continue
        got = matched[n]
        if len(got.denials) > 1:
            diffs.append(f"{where}: {len(got.denials)} denials, the key allows one")
        else:
            want, have = _from_key(exp.denial), _from_line(got)
            if want != have:
                # Show categories only when the codes and remarks alone read the same.
                cat = _describe(want) == _describe(have)
                diffs.append(f"{where} denial: expected {_describe(want, cat)}, got {_describe(have, cat)}")
        if got.patient_responsibility != exp.patient_responsibility:
            diffs.append(f"{where} patient responsibility: expected {exp.patient_responsibility}, "
                         f"got {got.patient_responsibility}")

    for n in sorted((matched.keys() | unmatched.keys()) - expected_lines.keys()):
        diffs.append(f"{claim_id} line {n} not in the answer key")
    return diffs


def _totals(results: dict[str, MatchResult]) -> AnswerKeySummary:
    statuses = [r.status for r in results.values()]
    return AnswerKeySummary(
        claims=len(results),
        paid=statuses.count("paid"),
        partially_paid=statuses.count("partially_paid"),
        denied=statuses.count("denied"),
        denied_lines=sum(1 for r in results.values() for l in r.lines if l.denials),
    )


def grade(results: dict[str, MatchResult], key: AnswerKey) -> GradeReport:
    differences: list[str] = []
    matching = 0
    for claim_id in sorted(key.claims.keys() | results.keys()):
        if claim_id not in results:
            differences.append(f"{claim_id} missing from results")
        elif claim_id not in key.claims:
            differences.append(f"{claim_id} not in the answer key")
        else:
            diffs = _compare(claim_id, results[claim_id], key.claims[claim_id])
            differences += diffs
            matching += not diffs
    return GradeReport(
        claims=len(key.claims),
        claims_matching=matching,
        expected_totals=key.summary,
        actual_totals=_totals(results),
        differences=differences,
    )
