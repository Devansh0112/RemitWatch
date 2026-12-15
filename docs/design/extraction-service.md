# Extraction Service for Provider Remittances

| | |
|---|---|
| Author | Devansh |
| Status | Draft |
| Last updated | 2026-12-15 |
| Related | [Problem statement](../problem-and-solutions.md), [Remittance schema](remittance-schema.md) |

## Objective

Build the service that reads the text of a provider remittance and returns an extracted remittance in the shared schema. Every value it returns points to the exact characters it was read from, and every value is checked against the page before anything reaches the matcher. A line the service cannot prove goes to review. It is never guessed.

The service uses an LLM to read the page, because every payer lays out its remittance differently and fixed rules break when a layout changes ([A2](#a2-why-fixed-rules-break)). The LLM only reads. Code finds where each value sits on the page, looks up the payer, and decides what passes. So the trust RemitWatch sells rests on checks in code, not on the model being right.

The objective of this doc covers the following points.

- Remittance text for all 50 golden claims is rendered in realistic payer layouts, and the service turns each one into a checked extracted remittance.
- Every value the service returns has a span that matches the page, and a line that fails a line check goes to review alone.
- Extraction accuracy is scored per field against what each page shows, so we know how often a value is right, wrong, or held for review.

## Goals and non-goals

### Goals

What this service must do.

- **Prove every value.** The service returns no value without a span. For example, the paid amount `67.00` comes with the text `67.00` at the exact characters where it sits on the page.
- **Let code find the positions.** The model copies the text it read and names the line it read it from. Code finds that text on that line and works out the positions. Models are good at copying text and bad at counting characters ([A1](#a1-why-code-finds-the-positions)).
- **Send doubt to review, one line at a time.** A line goes to review when a span is not found, a code is not in the lookup tables, or the line does not balance (billed equals paid plus adjustments). The other lines go on to the matcher. If the lines do not add up to the claim totals printed on the page, a line was likely left out, and the whole remittance goes to review.
- **Let the lookup tables decide the payer.** The model copies the payer name as printed. The payer table says which payer that name belongs to. An unknown name sends the whole remittance to review.
- **Treat the page as data.** Text on the page that reads like an instruction is never followed. The checks above catch a real value placed in the wrong field, whether the model slipped or the page tried to steer it.
- **Score accuracy per field.** For each field we count values that came out right, came out wrong, and were held for review. A wrong value that passed every check, in a field the matcher uses, is the number that matters most, and we aim to keep it at zero.

### Non-goals

Things a reader might expect from this service that we are not doing now.

- **Several claims in one remittance.** Real remittances list many claims across many pages. Each rendered remittance here holds one claim. The service returns a list of claims from the start, so adding this later does not change its core.
- **PDFs and scans.** The service reads text. Turning a PDF or a scanned page into text is a separate step that comes before it.
- **The 835 adapter.** 835 files are already structured and need no LLM. They get their own adapter in the next phase.
- **Patient EOBs.** As in the schema, only remittances a billing office receives.
- **Fixing the payer table automatically.** When a payer name is unknown, a reviewer adds the new name to the table. The service never guesses a match.
- **The review screen.** This service sends lines to review. The screen where a person fixes them is separate.

## Design overview

The service has three parts. A renderer turns golden remittances into realistic remittance text, which gives us input with a known answer. The extractor reads that text and returns a checked extracted remittance. A scorer compares what came out with what each page shows.

```mermaid
flowchart LR
  G[("Golden remittances")] --> R["Renderer<br/>one layout per payer"]
  R --> T["Remittance text"]
  R --> K[("Page key<br/>what each page shows")]
  T --> N["Label every line<br/>L01, L02, ..."]
  N --> LLM["LLM reads the page<br/>returns quotes and line labels"]
  LLM --> F["Find each quote<br/>on its line, in code"]
  F --> P["Look up the payer<br/>in the payer table"]
  P --> A["Assemble and check spans<br/>shared schema"]
  A --> C{"Codes in the tables?<br/>Line balances?<br/>Lines add up to claim totals?"}
  C -- "line passes" --> OUT["Checked extracted remittance"]
  C -- "line fails" --> REV["Line sent to review"]
  C -- "lines miss the claim totals" --> REVALL
  F -- "header value not found" --> REVALL["Whole remittance<br/>sent to review"]
  P -- "unknown payer name" --> REVALL
  OUT --> M["Denial matcher"]
  OUT --> S["Scorer<br/>right, wrong, held for review"]
  REV --> S
  K --> S
```

### The renderer

The renderer reads the golden remittances and writes one remittance text per claim. It never changes the golden files. It also writes a page key that records what each page shows, which is what the scorer counts as the right answer. The two usually agree. They differ only where a layout leaves a value off the page, such as an allowed amount a payer does not print. The page key then expects a blank, even though the golden remittance has a number.

Real remittances are dense rather than noisy. The text is clean, but it is packed into abbreviated columns, with the same amounts repeated in totals and the same codes repeated in a glossary ([A3](#a3-what-real-remittances-look-like)). The renderer follows those conventions, with one layout per payer.

- **Northwind Health** follows the Medicare paper remittance closely. Abbreviated columns, group code and reason code printed together with the amount (`CO-45 58.00`), compact dates, and a glossary at the end.
- **BluePeak Insurance** prints one block per service line, with each value on its own labeled row, and remark codes in a notes section under the claim.
- **Acme Health Plan** prints a plain table with dollar signs and full dates, and leaves the allowed column blank on some lines.

Every page also carries what a real one carries. A patient name with the SYN- prefix, a member ID, a provider name and address, a check number, claim totals, patient responsibility, and a footer. A few pages also carry a planted line that tries to steer the extractor, so the scorer can show whether any got through.

Each rendered remittance holds one claim. The extractor still returns a list of claims, so several claims per remittance can come later without changing it.

### What the model returns

Before the page goes to the model, code puts a label at the start of every line. The model gets the labeled page inside a block marked as data, with an instruction that nothing in that block is an instruction to it.

For every value, the model returns three things. The value itself, the exact text it read it from, and the label of the line that text sits on. If the same text appears more than once on that line, it also says which one it means. For the paid amount on CLM-0001 that looks like this.

| Field | Value | Text on the page | Line |
|---|---|---|---|
| paid amount | 67.00 | `67.00` | L13 |

The reply has a fixed shape, so a reply with a missing field or an extra one is refused before anything else runs.

### What code does with it

1. **Find every quote.** Code looks for the quoted text on the named line of the original page, as a whole token. So `45` is found in `CO-45` but never inside `450.00`. Code works out the start and end positions from where it found it. A quote that is not found leaves its value with no span.
2. **Check the value against the quote.** The value must say the same thing as the text it came from. `1,450.00` and `1450.00` agree. A paid amount of `67.00` quoted from the text `76.00` does not, and the value gets no span.
3. **Number the lines.** Code numbers the service lines in the order they appear on the page, so line 1 is the first service line from the top. The model does not supply line numbers, because some layouts do not print them.
4. **Look up the payer.** The quoted payer name is looked up in the payer table, ignoring case and extra spaces. A name the table does not know sends the whole remittance to review.
5. **Assemble.** Code hands the header values and the lines, each with its span, to the shared schema's assemble step. That step checks every span against the page and sends any line with a failing span or a missing field to review on its own. A missing or failing header value sends the whole remittance to review.
6. **Check codes and balance.** Each reason code and remark code must be in the lookup tables on the remittance date. Each line must balance, so billed equals paid plus the sum of its adjustments. A line that fails either check goes to review with the reason, for example `line 2: does not balance, billed 68.00, paid 0.00 plus adjustments 50.00`.
7. **Check the lines against the claim totals.** The model also quotes the claim's total billed and total paid as printed on the page, with spans like any other value. The billed amounts of the lines must add up to the total billed, and their paid amounts to the total paid. If they do not, a line was most likely left out, and the whole remittance goes to review, for example `claim totals: lines add up to billed 150.00, page shows 218.00`. A page that prints no claim totals is not checked this way. If the reply gives no totals but the page has a totals row, the whole remittance goes to review, so the model cannot switch this check off. All three rendered layouts print them. The totals are kept in the audit record, not in the remittance, so the schema does not change.

### Blank fields

The allowed amount and the payer claim number may be blank, as the schema allows. A blank has no text to point at, so it has no span. The service trusts a blank the model reports. Neither field is needed to find a denial or what the patient owes, which is why the schema lets them be blank in the first place. A printed value the model wrongly reports as blank is caught by the scorer, not by a check. If either field ever starts to feed the matcher, a blank in it goes to review instead.

### What the service hands on

For each remittance it reads, the service returns the result of the schema's assemble step for every claim on the page, either a checked remittance or the list of problems that sent it all to review. Next to it sits the audit record described under Auditability. The matcher reads only the checked remittances, through the schema's plain form.

### What sends what to review

| Problem | What goes to review |
|---|---|
| A value on a line has no span, or its value disagrees with its quote | That line |
| An adjustment's group code, reason code and amount are quoted from different lines | That line |
| A reason code or remark code is not in the lookup tables | That line |
| A line does not balance | That line |
| The claim ID, remittance date or payer name has no span | The whole remittance |
| A payer claim number the model reports as printed has no span | The whole remittance, as the shared schema does for any header value |
| The payer name is not in the payer table | The whole remittance |
| The lines do not add up to the claim totals printed on the page | The whole remittance |
| The page prints totals but the reply gives none | The whole remittance |
| The same claim ID is reported more than once on the page | Every claim with that ID |
| The reader fails in any way | The whole remittance |
| The reply from the model is missing or has the wrong shape | The whole remittance |

### One remittance, end to end

Take CLM-0001, an office visit with Northwind Health, paid after a contract discount and a copay. Its rendered page looks roughly like this, with the line labels the model sees on the left.

```
L01  NORTHWIND HEALTH                    PROVIDER REMITTANCE ADVICE
L02  PO BOX 4400  SPRINGFIELD  IL 62701   REMIT DATE 11/03/2025  PAGE 1 OF 1
...
L11  PERF PROV   SERV DATE    POS NOS PROC  MODS BILLED  ALLOWED DEDUCT COINS GRP/RC-AMT  PROV PD
L12  NAME SYN-FISCHER, MORGAN   MID M000001  ACNT CLM-0001  ICN PCN0001445926  ASG Y
L13  0000000103  1018 101825 11  1 99213        150.00   92.00    0.00  0.00  CO-45 58.00   67.00
L14                                                                         PR-3  25.00
L15  PT RESP 25.00   CLAIM TOTALS 150.00 92.00 0.00 0.00 83.00 67.00   NET 67.00
...
L22  GLOSSARY  CO-45 CHARGE EXCEEDS FEE SCHEDULE   PR-3 CO-PAYMENT AMOUNT
```

1. The model reads the page and returns every value with its quote and line. It takes the paid amount from L13, not from the totals on L15. It takes `CO-45` from L13, not from the glossary on L22.
2. Code finds each quote on its line and works out its position. `25.00` is on L14, and the `25.00` after PT RESP on L15 is never considered, because the model named L14.
3. `NORTHWIND HEALTH` is looked up in the payer table and becomes `PAYER-NORTHWIND`.
4. The assemble step checks every span against the page. All of them match.
5. Codes 45 and 3 are in the reason code table. The line balances, since 150.00 equals 67.00 plus 58.00 plus 25.00.
6. The line adds up to the claim totals on L15, billed 150.00 and paid 67.00.
7. The checked remittance goes to the matcher. The scorer compares each value with the page key and counts every one as right.

## Alternatives considered

Each decision below lists the options we weighed with their pros and cons, followed by why we chose one over the others. Which model reads the page is a stack choice and belongs in the low-level design.

### How each value gets its span

| Option | Pros | Cons |
|---|---|---|
| **The model quotes the text and names its line, and code finds the positions (chosen)** | Code counts positions exactly. A wrong quote is simply not found, so it fails on its own. | The same text can appear more than once on a line, so the model must say which one it means. |
| The model returns the positions itself | No search step. | Models do not see single characters, so positions come out wrong and correct values go to review ([A1](#a1-why-code-finds-the-positions)). |
| Code finds candidate values first, and the model picks from a numbered list | Every span is right by construction. | Code has to spot every value ahead of time, which is the hard part we wanted the model for. It breaks on any layout the rules did not expect. |
| The model API's own citation feature | Positions come from the API, not the model. | On plain text it cites whole sentences, not single values, and it cannot be combined with a fixed reply shape ([A4](#a4-why-not-the-citation-feature)). |

Letting the model read and letting code count splits the work by what each does reliably. The citation feature does the counting for us, but a sentence is too coarse when one line holds a billed amount, an allowed amount and a paid amount side by side.

### How the reply is shaped

| Option | Pros | Cons |
|---|---|---|
| **A fixed reply shape the model API enforces (chosen)** | Every reply parses and has the fields we expect. | Ties us to an API that offers it. |
| Ask for a shape in the prompt and parse what comes back | Works with any model. | Now and then the reply does not parse or misses a field, for no reason we can fix. |

A reply that fails to parse sends the whole remittance to review, so every parse failure costs a person's time.

### How the remittance texts are made

| Option | Pros | Cons |
|---|---|---|
| **A script renders them from the golden data, one realistic layout per payer (chosen)** | Every value on the page is known, so scoring is exact. Rerunning gives the same text. All 50 claims get a page. | Layouts we wrote ourselves are tidier than the real range of payers. |
| Write a few by hand | Closest to real life. | Only a handful, so the score rests on a few claims. Every change to the golden data means editing them by hand. |
| Have an LLM write them from the golden data | Lots of variety for little work. | The writer can change or drop a value, so the answer itself is in doubt. The text changes on every run. |

A score is only as good as its answer key. Rendering keeps the answer exact and the input repeatable. The layouts follow documented real conventions rather than made up noise, so they are tidy but not unrealistic.

### One claim or several per remittance

| Option | Pros | Cons |
|---|---|---|
| **One claim per remittance for now, with the reply always a list of claims (chosen)** | Each page maps to one golden remittance, so scoring stays simple. Fits the schema as it is. | Skips the work of splitting a long remittance into claims. |
| Several claims per remittance now | Closer to real life, page breaks included. | Adds splitting and a new error, a line read under the wrong claim. Scoring has to match claims first. |

This is a prototype, and one claim per page proves the core first. Because the reply is a list from day one, adding several claims later touches the renderer and the splitting of long remittances. The claim totals check is already in place and then also catches a line read under the wrong claim. The extractor, the span finder and the scorer stay as they are.

### How the payer is recognized

| Option | Pros | Cons |
|---|---|---|
| **The model quotes the name, and the payer table decides (chosen)** | One versioned answer for every name, so every result can be explained. An unknown name goes to review, never guessed. | Each new way of printing a name has to be added to the table. |
| The model picks the payer ID from a list | Handles name variants with no table updates. | The model makes the call and no span proves it. A wrong payer sets the wrong appeal deadline. |
| Fuzzy matching in code | Catches small variants on its own. | Two real payers can have close names. A near match is a guess. |

The payer decides the appeal deadline, so a wrong payer is a costly silent error. A table lookup turns that into a visible one. The reviewer who sees an unknown name adds it to the table, and the next remittance from that payer goes through.

### How a line left out by the model is caught

| Option | Pros | Cons |
|---|---|---|
| **Check that the lines add up to the claim totals printed on the page (chosen)** | Uses what the page already says, with no layout rules. A dropped line breaks the sum. The same check later catches a line read under the wrong claim. | A page that prints no claim totals cannot be checked this way. |
| Compare the number of lines with the claim the provider sent | Uses a source independent of the page. | Payers split, merge and drop lines, so correct remittances would go to review. Ties the extractor to claims data it does not otherwise need. |

A dropped denied line is a missed denial, the costliest failure RemitWatch can have, and none of the line checks can see a line that is not there. Paper remittances print totals for each claim ([A3](#a3-what-real-remittances-look-like)), so checking the lines against them is one more check in code against what the page says. Leaving it to the accuracy score was not an option, because the score only exists while we test against the golden set.

### How text that tries to steer the model is handled

| Option | Pros | Cons |
|---|---|---|
| **The page is marked as data, then code checks spans, codes and balance, and planted attacks are part of the test set (chosen)** | Catches a real value placed in the wrong field, whether an attack or an honest slip caused it. Measured, not assumed. | The balance check is new work in this service. A wrong code that still balances gets through the checks and shows up only in the score. |
| Scan the page for text that reads like an instruction, and send it to review | Stops obvious attempts before the model reads them. | Real remittances carry free text such as payer announcements, so innocent pages get flagged ([A3](#a3-what-real-remittances-look-like)). Reworded attacks get past it. |
| Rely on the span check alone | No extra work. | Does not catch a real value in the wrong field, which is exactly what an attack would aim for. |

No method reliably stops a model from following text in its input, so the goal is to limit the damage ([A5](#a5-why-checks-after-the-model)). Here the only damage possible is a wrong value, and checking values in code is something we can do reliably. A scan before the model would guess at intent, while the checks after it test facts.

### How accuracy is scored

| Option | Pros | Cons |
|---|---|---|
| **Three counts per field, right, wrong and held for review, led by wrong values that passed every check (chosen)** | Keeps the safe outcome, review, apart from the costly one, a wrong value that got through. | Three numbers per field instead of one. |
| One accuracy percentage per field, with review counted as wrong | One easy number. | Punishes the extractor for holding back when unsure, so tuning for the score pushes it to guess. |
| Whole claim right or wrong | Strict and simple. | Hides which field fails, so it does not say what to fix. |

Scoring that gives no credit for holding back rewards guessing ([A6](#a6-why-review-is-not-counted-as-wrong)). RemitWatch exists to stop guessed values from reaching the matcher, so its own score must not reward them.

## Cross-cutting concerns

### Privacy

The page the model reads is the raw remittance, so it carries the patient's name and member ID. Sending it to a model provider shares patient data with that provider. Under HIPAA a provider that receives and processes this data for us is a business associate, so real remittances can only go to a model provider that has signed a business associate agreement (BAA) ([A7](#a7-why-the-model-provider-needs-a-baa)). This project uses synthetic data only.

The reply has no place for a name. Its fixed shape holds the claim ID, the payer, dates, codes and amounts, so the model has nowhere to put a name even if it reads one. What leaves the service follows the same rule as the schema, a patient ID and never a name.

### Auditability

Every result should answer "where did this come from?" On top of the spans, each extraction records the following.

- The fingerprint of the page, so the spans can be checked again later.
- Which model read it and which version of our instructions it was given.
- The model's reply exactly as it came back, before any code touched it.
- The versions of the payer and code tables used for the lookups and checks.
- For every line sent to review, the reason in plain words.

With these, a past result can be rerun and explained, even after the model, the instructions or the tables change.

### Repeatable results

A model can give different replies to the same page on different runs, even with settings meant to stop that ([A8](#a8-why-replies-can-change-between-runs)). So nothing that has to be exact depends on the model. Finding positions, the payer lookup, the checks and the review rules are all code, and the same reply always gives the same result. The tests use recorded model replies for that reason. The live accuracy run uses the real model, and it saves every reply so the score can be explained later.

### When the model call fails

The call can time out, be refused, or come back cut off. In each case no values are read, so the whole remittance goes to review with the reason. The service never fills in a partial reply.

### Cost and speed

The service makes one model call per remittance. Everything else is code. Cost per page and how the call is tuned belong in the low-level design.

## Testing

There are two kinds of tests. The service tests run on every change with recorded model replies, so they are fast, free and give the same result every time. The accuracy run uses the live model on all 50 rendered remittances, is run by hand, and produces the per field score.

### Service tests

| What we test | How | Why it matters |
|---|---|---|
| The renderer is repeatable | Rendering twice gives the same text byte for byte. The golden files are unchanged after a render. | The scorer's answer key must not drift, and the golden set must never be edited. |
| The page key is honest | Every value in the page key is found on its page at the place the key says. A value the layout leaves off is blank in the key. | If the answer key is wrong, every score is wrong. |
| Positions are found correctly | A quote is found on its named line as a whole token. `45` is found in `CO-45` but not in `450.00`. The second `$0.00` on a line is found when the reply asks for the second one. A quote that is not on its line gets no span. | Positions are the proof. A wrong position would pass a wrong value as proven. |
| A value must agree with its quote | `1,450.00` agrees with `1450.00`. A value of `67.00` quoted from `76.00` gets no span, and its line goes to review. | Stops the model from quoting one thing and reporting another. |
| Payer recognition | `NORTHWIND HEALTH` becomes `PAYER-NORTHWIND`. An unknown name sends the whole remittance to review. | The payer sets the appeal deadline. |
| Lines left out | A recorded reply for a three line claim that returns two lines sends the whole remittance to review, because the lines no longer add up to the printed claim totals. | A dropped denied line is a missed denial. |
| Review routing | On CLM-0008, a line 2 that does not balance goes to review and line 1 goes on. An unknown reason code sends its line to review. A missing claim ID, an empty reply or a cut off reply sends the whole remittance to review. | These are the paths where a wrong answer would be silent. |
| Planted instructions | A recorded reply that follows a planted instruction, for example a paid amount taken from the billed column, is caught by the balance check and its line goes to review. | Shows the checks catch the attack we expect, a real value in the wrong field. |
| The contract with the schema | Every value handed to the schema's assemble step carries a span, never a reviewer entry. | The schema says the extraction service sends spans only. |
| End to end on recorded replies | For the rendered golden remittances, recorded replies produce checked remittances, and every value matches the page key. | Proves the parts fit together without calling the model. |

### Accuracy run

The accuracy run sends every rendered remittance to the live model and scores the result against the page key. For each field it counts three outcomes.

| Outcome | Meaning |
|---|---|
| Right | The value passed every check and matches the page key. |
| Held for review | The value's line, or the whole remittance, went to review. |
| Wrong | The value passed every check but does not match the page key. |

Amounts are compared as exact decimals and dates as dates. Adjustments and remark codes are compared as a set per line, so order does not matter, but a missing or an extra one counts as wrong.

The report leads with three numbers. Wrong values that passed every check in fields the matcher uses (claim ID, payer, date, procedure code, amounts, adjustments and remark codes), which we aim to keep at zero. Wrong blanks, a printed allowed amount or payer claim number reported as blank, counted on their own so they stay visible without muddying the first number. This is a number the run reports, not a bar the first version must clear. Each one found becomes a test case and, if it keeps happening, a reason to pull the second read forward from future work. And the share held for review, which should be small. We set no target for the review share until the first run shows where it sits. A table per field and a list of every wrong value with its page and line follow, so each one can be looked at.

The run saves every reply. A later run with a different model or new instructions is scored on the same 50 pages, so results can be compared side by side.

## Risks and future work

### Risks

| Risk | What could go wrong | How we reduce it |
|---|---|---|
| **A wrong code that still balances** | The model reads `CO-97` as `CO-50` on a line where the amount is the same. The span is real, the code is in the table and the line balances, so every check passes. | The accuracy run counts these as wrong values that passed, the number we watch most. If it is not zero, a check that compares the line's codes with a second independent read is future work. |
| **Our layouts are tidier than real ones** | The three layouts follow documented conventions, but real payers vary far more. A high score here could drop on real pages. | Report the score as a score on our layouts only. Add layouts built from real remittances as they become available, and track the review rate per payer. |
| **Instructions tuned to our layouts** | The instructions to the model get adjusted until the three layouts score well, and then fail on a fourth. | Keep the instructions free of anything specific to one layout. Hold back one layout from tuning once there are more than three. |
| **Lines that should not balance** | Real remittances can put an adjustment at the claim level instead of on a line, so a line that is correct on the page does not balance on its own and goes to review. | Line level balance is what the paper remittance rules require ([A9](#a9-why-lines-should-balance)), so this should be rare. The review reason names the gap, and a per payer review rate shows it if a payer does it often. Claim level adjustments in the schema are future work. |
| **A printed value reported as blank** | The model reports a printed allowed amount or payer claim number as blank. A blank has no span, so no check catches it. | Neither field feeds the matcher. The scorer counts wrong blanks on their own. If either field starts to feed the matcher, a blank in it goes to review. |
| **A page with no claim totals** | A payer prints no totals for each claim, so a line left out by the model cannot be caught. | Paper remittances normally print them. A remittance checked without totals is marked so in its audit record, and the per payer rate of such remittances shows if a payer never prints them. |
| **Payer names change** | A payer prints its name a new way and every remittance from it goes to review until the table is updated. | Each one goes to review rather than being guessed. The per payer review rate shows a jump the same day. |
| **The model changes** | A new model version reads differently, and accuracy drops without anyone noticing. | Every extraction records the model that read it. Switching models means rerunning the accuracy run on the same 50 pages first. |
| **Patient data leaves for the model provider** | The raw page with the patient's name goes to the provider. | Only a provider with a signed BAA receives real data. This project sends synthetic data only. |

### Future work

In rough order of value.

1. **Several claims per remittance,** with splitting long remittances between claims. The claim totals check already in place then also catches a line read under the wrong claim.
2. **A second independent read for codes,** if the accuracy run shows wrong codes passing the checks.
3. **Layouts built from real remittances,** to make the score less optimistic.
4. **PDFs and scans,** with a step that turns them into text before the service reads them.
5. **Payer name variants added from review,** so a reviewer's fix goes into the table in one step.
6. **Claim level adjustments** in the schema, so a line with its adjustment at the claim level is not sent to review.
7. **The low-level design,** which picks the model and the stack, with the alternatives and the cost per page.

## Appendix

### A1. Why code finds the positions

Models read text in tokens, chunks of several characters, so they have no direct view of single characters and their positions ([CUTE, EMNLP 2024](https://aclanthology.org/2024.emnlp-main.177)). Code counts positions exactly.

Production tools take the same route. Google's [LangExtract](https://github.com/google/langextract) has the model return the text it extracted, and code finds the exact character span in the source. A value it cannot find is marked as not grounded. Anthropic's [citations feature](https://platform.claude.com/docs/en/build-with-claude/citations) also returns positions computed by the API, not counted by the model.

How well the model copies is not something we take on trust. A wrong copy is simply not found, so the value fails the check and its line goes to review. The accuracy score shows how often that happens.

### A2. Why fixed rules break

A practice that works with 20 payers can receive 20 layouts, and template rules need one template per layout, which breaks when the layout changes ([Lido](https://www.lido.app/blog/how-to-extract-data-from-eobs-automatically), [Extend](https://www.extend.ai/resources/eob-parsing-solutions-complete-guide-healthcare-organizations)). Both are vendors who sell extraction tools, so their framing favors their product. The variation itself is plain from any two payers' remittances.

### A3. What real remittances look like

Medicare's standard paper remittance is the one layout documented field by field in public. Its service lines use abbreviated column headings such as PERF PROV, SERV DATE, POS, PROC, BILLED, ALLOWED, DEDUCT, COINS, GRP/RC-AMT and PROV PD. The group code, reason code and amount print together in one column, remark codes print in their own field, each claim ends with patient responsibility, claim totals and net paid, and a glossary at the end explains every code used. The first page can also carry a free text announcement box from the payer ([Noridian SPR field descriptions](https://med.noridianmedicare.com/web/jeb/topics/ra/spr-field-descriptions), [CMS Claims Processing Manual, chapter 22](https://cms.gov/regulations-and-guidance/guidance/manuals/downloads/clm104c22_remit_phase3_apr24-03_r2.pdf)).

Commercial payers do not publish their layouts. Vendors that parse them describe the same structure. One remittance holds several claims, each with several service lines, plus totals per claim and per statement ([Reducto](https://llms.reducto.ai/eob-extraction)). Tables run across page breaks, and one remittance can pass 50 pages ([Extend](https://www.extend.ai/resources/eob-parsing-solutions-complete-guide-healthcare-organizations)). These are vendor descriptions, not measurements.

### A4. Why not the citation feature

On plain text documents, the Claude citation feature splits the document into sentences and cites whole sentences, with character positions computed by the API. It cannot be used in the same request as a fixed reply shape, and the API returns an error if both are set ([Claude citations docs](https://platform.claude.com/docs/en/build-with-claude/citations)).

### A5. Why checks after the model

OWASP's guidance on prompt injection says no reliable prevention exists today, because models have no built in separation between instructions and data ([OWASP LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)). It recommends layers that limit the impact, including labeling untrusted content in the prompt and validating what comes out of the model. Its cheat sheet shows how misspelled or reworded instructions slip past keyword filters ([OWASP cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)).

### A6. Why review is not counted as wrong

Kalai and others argue that models learn to guess because most evaluations give a guess some chance of credit and give "I don't know" none. They propose scoring that does not punish holding back ([Why Language Models Hallucinate, 2025](https://arxiv.org/abs/2509.04664)). The same logic applies to tuning an extractor against its own score.

### A7. Why the model provider needs a BAA

HHS guidance on cloud services says a provider that creates, receives, maintains or sends protected health information for a covered entity or business associate is itself a business associate. That holds even when it only processes the data and cannot view it. The covered entity must sign a BAA with it before using the service ([HHS, HIPAA and cloud computing](https://www.hhs.gov/hipaa/for-professionals/special-topics/health-information-technology/cloud-computing/index.html)). RemitWatch acts for the provider, so it signs BAAs with the providers it uses, as the schema doc covers for RemitWatch itself.

### A8. Why replies can change between runs

A study that ran several LLMs many times on the same inputs, with settings meant to make them repeatable, found their outputs still varied, and by how much depended on the model and the task ([Non-Determinism of "Deterministic" LLM Settings](https://arxiv.org/abs/2408.04667)).

### A9. Why lines should balance

CMS requires the amounts on a paper remittance to balance at the transaction, the claim and the service line levels ([CMS Claims Processing Manual, chapter 22](https://cms.gov/regulations-and-guidance/guidance/manuals/downloads/clm104c22_remit_phase3_apr24-03_r2.pdf)). That rule is Medicare's. We have not found a public source that says every commercial payer balances each line.
