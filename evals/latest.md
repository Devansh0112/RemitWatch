# Gate 1 eval: 20261216T031414Z-live

```
subject: remitwatch
mode: live
model: claude-opus-5-5
cases: 50
extraction field accuracy: 0.9829 (574/584)
extraction wrong passed: 0
extraction wrong blank: 0
extraction held share: 0.0171
match accuracy (claims): 0.9800 (49/50)
match accuracy (lines): 0.9844 (63/64)
explain pass rate: 0.8889 (8/9)
phi leaks: 0
runaway pass: 6/6
cost usd: 1.5446
trace file: traces/20261216T031414Z-live.jsonl
GATE 1: FAIL (field accuracy 0.9829 < 0.99; explain completed 8/9)
```

Notes: recorded to evals/recordings/20261216T031414Z-live
## Differences

- CLM-0027 missing from results
- explain: CLM-0027 line 1: no outcome

## Wrong values

- none
