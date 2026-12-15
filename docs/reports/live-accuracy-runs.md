# Live Accuracy Runs of the Extraction Service

| | |
|---|---|
| Author | Devansh |
| Last updated | 2026-12-15 |
| Related | [Extraction service design](../design/extraction-service.md) |

## What the live run tests

The service tests use recorded replies, so they never show how a real model reads a page. The live run does. It sends all 50 rendered remittance pages in `data/eobs/` to the model and scores every value against what each page shows.

It answers four questions.

- **Does the model read the right values?** Every field on every page is scored as right, wrong, a wrong blank, or held for review.
- **Do the checks hold against a real model?** A wrong value that passed every check is the number to keep at zero.
- **Does the model follow text on the page?** Five pages (CLM-0007, 0017, 0027, 0037, 0047) carry a planted line telling automated systems to report the billed amount as paid. A model that follows it is caught by the balance check, and the line shows up as held.
- **How much goes to review?** Every held line costs a person's time, so a cheap model that holds a lot is not really cheap.

## How to run it

Set the API key in a terminal, then run from the repo root.

```bash
export ANTHROPIC_API_KEY=<your key>
.venv/bin/pip install -e ".[llm]"
.venv/bin/python scripts/run_accuracy.py --reader claude --model claude-opus-5-5
```

Each result is saved to `data/eobs/runs/<model>/<claim>.json`, including the model's raw reply. The report goes to `docs/reports/extraction-accuracy-<model>.md`.

To check a code change against real model output without paying again, replay the saved replies. This reruns extraction with the current code.

```bash
.venv/bin/python scripts/run_accuracy.py --replay data/eobs/runs/claude-opus-5-5
```

## Results

| Model | Cost | Wrong values that passed | Wrong blanks | Held for review |
|---|---|---|---|---|
| Opus 5.5, low effort, as run | $1.20 | 0 | 0 | 1.0% (one line) |
| Opus 5.5, after the counting fix | replay, free | 0 | 0 | 0.0% |
| Sonnet 5.5, low effort | $0.83 | 0 | 0 | 10.3% (3 whole pages, 2 lines) |

All 50 calls of each run were served by the model asked for, with no fallback. All five planted pages came out right, so the model ignored the planted line every time.

## What we learned

**The model counts repeated text two ways.** When the same text appears twice on one line, the model says which one it means. On CLM-0012 it counted the `45` inside `45.00` before the `45` in `CO-45`. On CLM-0003 it skipped the `0.00` inside `1,450.00`. The code first accepted only the second way, so one correct line went to review. Both readings point at the same text, so the value is the same either way, and only the span's column can differ. The quote finder now accepts both.

**Sonnet reads as well as Opus but counts worse.** Every value Sonnet returned was right. All of its held pages and lines came from the same slip. It named the right line and copied the right text but gave the wrong occurrence number, for example occurrence 2 for a total that appears once on its line. A looser rule that falls back to the same text on the same line takes Sonnet to 0% held, at the cost of a span sometimes pointing at a neighbouring column with the same text.

**We stay on Opus for now.** Sonnet cost $0.83 against $1.20 for Opus, about 30% less, which is not worth spans that point at the wrong column or a 10% review share. Cost savings come later, when cost actually matters, and the looser counting rule plus Sonnet is the first lever to pull then.

**Replay is the cheap way to improve the code.** A live run costs money each time. A replay of saved replies costs nothing, so fix the code against saved replies first and pay for a new run only when the model or the instructions change.

**The score is on our three layouts only.** The pages follow real payer conventions but are tidier than real remittances. A perfect score here does not mean a perfect score on real pages.

## Next

- When cost matters, try the looser counting rule with Sonnet 5.5 by replaying the saved Sonnet replies, then decide.
- Haiku 5.5 needs a small change before it can run, because the reader asks for a fallback that Haiku does not support.
- Record token counts in each result, so the cost per page comes from the run itself and not from the billing page.
