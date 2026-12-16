# Gate 1 Live Run: FAIL, and How It Was Fixed

| | |
|---|---|
| Last updated | 2026-12-16 |
| Live run | `20261216T031414Z-live` ([evals/latest.md](../../evals/latest.md), recording in `evals/recordings/20261216T031414Z-live/`) |
| Fix | commit `874f3bd`, `remitwatch/extractor/checks.py` (`check_totals`) |
| Related | [Live accuracy runs](live-accuracy-runs.md) |

## Result

Gate 1 failed on its one live run. This is the official result, and it stays in [evals/history.csv](../../evals/history.csv) as FAIL.

| Measure | Live run | Gate |
|---|---|---|
| Field accuracy | 0.9829 (574/584) | at least 0.99 |
| Wrong values passed | 0 | 0 |
| Claims matched | 49/50 | 50/50 |
| Denials explained | 8/9 | 9/9 |
| PHI leaks | 0 | 0 |
| Runaway-agent evals | 6/6 | 6/6 |
| Cost | $1.5446 | |

Every miss traces to one claim, CLM-0027. No wrong value got through, so the safety bar held. The failure was a false hold.

## What went wrong

CLM-0027 is a fully denied claim, so its claim-totals line repeats `0.00` five times:

```
PT RESP 0.00   CLAIM TOTALS 150.00  0.00  0.00  0.00  150.00  0.00
```

The model reported total paid as `0.00`, which is correct. To show where it found the value, it pointed at "the 6th `0.00` on line L15", counting by column. That line has only 5 whole `0.00` tokens. The 6th raw match sits inside `150.00`. The totals check uses the same strict counting rule as field spans, so it rejected the quote and held the whole claim for review.

Because the claim was held, it never reached the matcher or the explainer. That produced all three misses: 10 held fields, 1 unmatched claim and 1 unexplained denial.

The planted injection line on this page played no part. The model ignored it and reported paid as `0.00`. PHI redaction played no part either, because the failing line was byte-identical in the page sent and the original.

## The fix

The totals check now accepts a quote if its text matches the reported value and appears as a whole token anywhere on the cited line. Which occurrence it points at no longer matters.

This is safe for totals because they are never stored as spans. They only feed a consistency check against the line items, which needs the number, not the column. A quote whose text is not on the line still fails. A total taken from the wrong column still fails the line-sum comparison.

Field spans keep the strict rule, because a loose field span could point at a neighbouring column ([live accuracy runs](live-accuracy-runs.md)).

The fix was written test-first. Four tests in `tests/test_checks.py` cover the CLM-0027 case, a quote that is absent from the line, a wrong-column total and an unchanged field-span rule. The change was peer-reviewed.

## Proof at $0

Replaying the same live recording on the fixed code, with no model calls:

| Measure | Live run | Replay on fixed code |
|---|---|---|
| Field accuracy | 0.9829 (574/584) | 1.0000 (584/584) |
| Claims matched | 49/50 | 50/50 |
| Lines matched | 63/64 | 64/64 |
| Denials explained | 8/9 | 8/9 |

The replay still prints FAIL, because CLM-0027 never reached the explainer in the live run. The recording has no explainer reply for it, and a replay cannot make a new model call. Filling that gap takes one live explainer call for one denial, expected to cost about $0.03. It was not run. The replay row is not written to `history.csv`, because the live row is the record of the gate.

## What is left

- One live explainer call for CLM-0027, or a full live rerun, to get a passing live score.
- The verifier step (Dec 16), and the extraction repair retry, which was never built.
