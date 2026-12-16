"""Score helpers for the eval run. Reuses eval/score.py and grading.py; edits neither."""

from __future__ import annotations

from dataclasses import dataclass

from remitwatch.eval.score import FieldOutcome, summarize
from remitwatch.matcher import MatchResult
from remitwatch.models import AnswerKey


@dataclass(frozen=True)
class FieldScores:
    right: int
    total: int
    accuracy: float
    wrong_passed: int
    wrong_blank: int
    held_share: float
    wrong_values: list[FieldOutcome]


def field_scores(outcomes: list[FieldOutcome]) -> FieldScores:
    report = summarize(outcomes)
    right = sum(1 for o in outcomes if o.outcome == "right")
    total = len(outcomes)
    return FieldScores(right=right, total=total, accuracy=right / total if total else 0.0,
                       wrong_passed=report.wrong_passed, wrong_blank=report.wrong_blank,
                       held_share=report.held_share, wrong_values=report.wrong_values)


def _denial(group, carc, rarcs, category):
    return (group, carc, tuple(rarcs), category)


def line_matches(matches: dict[str, MatchResult], key: AnswerKey) -> tuple[int, int]:
    """(lines identical to the key, lines in the key). A line is identical when it was matched, has at most
    one denial, and its denial (group, CARC, remarks, category) and patient responsibility equal the key's.
    Lines of claims with no MatchResult count as not identical."""
    good = total = 0
    for cid, expected in key.claims.items():
        result = matches.get(cid)
        got = {l.line_number: l for l in result.lines} if result else {}
        for exp in expected.lines:
            total += 1
            line = got.get(exp.line_number)
            if line is None or len(line.denials) > 1:
                continue
            want = None if exp.denial is None else _denial(exp.denial.group_code, exp.denial.carc,
                                                            exp.denial.rarcs, exp.denial.category)
            have = None if not line.denials else _denial(line.denials[0].group_code, line.denials[0].carc,
                                                          line.remarks, line.denials[0].category)
            good += want == have and line.patient_responsibility == exp.patient_responsibility
    return good, total
