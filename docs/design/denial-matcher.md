# Denial Matcher

| | |
|---|---|
| Author | Devansh |
| Status | Draft |
| Last updated | 2026-12-15 |
| Related | [Problem statement](../problem-and-solutions.md), [Remittance schema](remittance-schema.md), [Extraction service](extraction-service.md) |

## Objective

Build the matcher that reads a plain remittance and says what the payer decided. For every line it says whether the line was denied, why, what the remark codes add and what the patient owes. For the claim it gives a status and the date by which a denial can be appealed. It uses fixed rules and the lookup tables, with no LLM in the loop.

The matcher is RemitWatch's own reading of the remittance, and the trust layer uses it as the referee. When an AI denial tool says "this was a prior auth denial and I filed an appeal", RemitWatch checks that against the matcher's answer. So the matcher has to be right every time, and the same input has to give the same answer on every run.

It sits right after extraction. The extraction service turns a remittance's text into a checked remittance with a span on every value. The matcher reads only its plain form and the lookup tables. It never sees the page, the spans or the claim the provider sent.

The objective of this doc covers the following points.

- The matcher gives the answer in the golden answer key for all 50 claims, which is 41 paid, 1 partially paid and 8 denied, with 9 denied lines.
- Every trap and near miss in the golden set stays paid.
- Every answer records the version of each lookup table it used, so a past answer can be rerun and explained.

## Goals and non-goals

### Goals

What the matcher must do.

- **Find every denial the payer gave.** A denial is an adjustment with group CO, OA or PI and any reason code except 45. CO-45 is the contract discount, the gap between the billed and the allowed amount, and nobody owes it ([A1](#a1-what-the-group-codes-and-co-45-mean)). A line with two denials reports both.
- **Explain each denial with what the payer said.** The reason code, its category from the reason code table, and the supplemental remark codes on the same line. Alert remark codes are kept as notices and never explain a denial, because X12 defines them as unrelated to any adjustment ([A2](#a2-why-alert-remarks-never-explain-a-denial)).
- **Never guess.** A code the tables do not know, or a line extraction held back, gets no answer. It is listed with the reason, and the claim waits on review. The other lines still get their full answer.
- **Give the appeal deadline.** The remittance date plus the payer's appeal window. For CLM-0003 that is 2025-03-03 plus Northwind's 180 days, so 2025-08-30.
- **Give the same answer every time.** No LLM, no clock and nothing kept between runs. The same remittance and the same table versions always give the same answer.

### Non-goals

Things a reader might expect from the matcher that we are not doing now.

- **Deciding what to do about a denial.** The matcher says a line was denied for missing information. Whether to appeal, resubmit or write it off is the trust layer's call. CO-16, for example, is resubmitted rather than appealed, even though the matcher still gives an appeal deadline for it.
- **Reading the claim.** Every answer in the golden set comes from the remittance alone. Checks that need the claim, such as comparing procedure codes line by line, come later.
- **Counting days left to appeal.** That depends on today's date, so the same remittance would give a different answer tomorrow. The matcher gives the date, and whatever shows it works out the days.
- **Grading AI denial tools.** The matcher is the referee. Grading the tools against it belongs to the trust layer.
- **A dashboard.** Grading produces a report a dashboard could show later. Building the screen is separate.

## Design overview

The matcher takes one plain remittance and the lookup tables, and returns one answer for that claim. It reads nothing else and keeps nothing between runs.

```mermaid
flowchart LR
  EX["Extraction service<br/>or 835 adapter"] --> PL["Plain remittance<br/>ready lines plus<br/>line numbers in review"]
  PL --> P{"Payer in<br/>the payer table?"}
  REF[("Lookup tables<br/>reason codes, remark codes, payers<br/>each with a version")] --> P
  P -- "no" --> NONE["No line matched<br/>claim waits on review"]
  P -- "yes" --> L["Each ready line<br/>look up codes, find denials,<br/>sort remarks, add up PR"]
  REF --> L
  L -- "unknown code" --> NM["Line not matched<br/>with the reason"]
  L -- "all codes known" --> ML["Matched line"]
  ML --> C["Claim status<br/>and appeal deadline"]
  NM --> C
  NONE --> ANS
  C --> ANS["Answer<br/>with table versions"]
  ANS --> TL["Trust layer<br/>next phase"]
  ANS --> GR["Grading against<br/>the answer key"]
```

### The rules, in order

1. **Look up the payer.** The payer gives the appeal window. If the payer table does not know it, no line is matched. Every ready line is listed with the reason `unknown payer PAYER-ZENITH`, and a line extraction held back keeps its own reason. The answer still records the table versions.
2. **Look up every code on each ready line.** Every reason code and remark code is looked up in the tables for the remittance date. That includes codes that are never denials, like PR-2 or CO-45, so a stale table shows up on any line and not only on denied ones. A line with an unknown code is not matched, with the reason, for example `unknown remark code N999`.
3. **Find the denials.** An adjustment with group CO, OA or PI and a reason code other than 45 is a denial. Its category comes from the reason code table. If the table gives that code no category, as with CO-3, the category is left blank rather than guessed. PR and CR adjustments are never denials.
4. **Sort the remark codes.** Supplemental remarks explain the line's denials as a set. The remittance never says which adjustment a remark belongs to, so the matcher does not pair a remark with one denial when a line has two. Alert remarks go in their own list.
5. **Add up what the patient owes.** The sum of the line's PR adjustments, or 0.00 when there are none.
6. **Set the claim status.** If any line is in review or not matched, the claim **waits on review**. Otherwise it is **denied** when every line has a denial, **partially paid** when some do, and **paid** when none do.
7. **Set the appeal deadline.** When at least one matched line is denied, the deadline is the remittance date plus the payer's appeal window. Otherwise there is none. A claim that waits on review still gets the deadline if a matched line is denied, because the clock on that denial is already running.

### What the answer holds

| Part | What it holds | CLM-0019 |
|---|---|---|
| Claim ID | The claim the answer is for. | CLM-0019 |
| Status | Paid, partially paid, denied or waiting on review. | Denied |
| Appeal deadline | Remittance date plus the payer's window, only when a matched line is denied. | 2025-10-14 |
| Table versions | The version of each lookup table used. | 2026-12-14 for all three |
| Matched lines | For each line, its denials (group, reason code, amount, category), its supplemental remarks, its alerts and what the patient owes. | Line 1, CO-97 for 150.00, bundling, with M80. Patient owes 0.00. |
| Lines not matched | Each line with no answer, and why. | None |

Lines, denials, remarks and alerts keep the order the remittance gives them, so the same remittance always gives an answer in the same order.

The answer has its own shape rather than the answer key's. The key allows one denial per line and has no deadline, alerts, table versions or unmatched lines. Grading turns an answer into the key's shape before comparing.

### What sends a line to review

| Problem | What waits on review |
|---|---|
| Extraction held the line back | That line, with the reason `held for review by extraction` |
| A reason code or remark code is not in the tables on the remittance date | That line |
| The payer is not in the payer table | Every line |

Extraction already sends a line with an unknown code to review, and a remittance with an unknown payer never leaves it. So on the remittance text path, the matcher's own checks should never fire. They are there for the 835 adapter, which has no extraction step, and for a table that changes between extraction and matching.

### One remittance, end to end

Take CLM-0019, an office visit with Acme Health Plan that was bundled into a joint injection paid on another claim. The plain remittance the matcher reads looks like this.

```
claim CLM-0019   payer PAYER-ACME   remit date 2025-06-16   lines in review none
line 1   99213   billed 150.00   allowed blank   paid 0.00
         adjustments CO-97 150.00
         remarks M80
```

1. `PAYER-ACME` is in the payer table, with an appeal window of 120 days.
2. Reason code 97 and remark M80 are both in the tables on 2025-06-16.
3. CO-97 is group CO with a reason code other than 45, so it is a denial. The table gives 97 the category bundling.
4. M80 is supplemental, so it explains the line's denial. There are no alerts.
5. There are no PR adjustments, so the patient owes 0.00.
6. The only line is denied, so the claim is denied.
7. 2025-06-16 plus 120 days gives an appeal deadline of 2025-10-14.

A trap goes through the same steps and comes out paid. CLM-0011 has CO-45 for 58.00, PR-2 for 18.40 and the remark MA18. CO-45 and PR are never denials. MA18 is an alert (the claim was forwarded to the supplemental insurer), so it goes in the alerts list. The patient owes 18.40, the claim is paid and it has no deadline.

### How it is built

The matcher is one function that takes the remittance and the tables and walks the steps above in order. Each step is a small helper with its own tests. The tables are passed in, never read from a shared place, so a test can hand it any table version. With seven fixed rules, reading the function top to bottom is the best way to check it. Once the rules grow, for example when the trust layer needs to know which rule produced each part of an answer, the matcher should move to a list of named rules run by a small engine. Alternatives considered covers that choice.

## Alternatives considered

Each decision below lists the options we weighed with their pros and cons, followed by why we chose one over the others. How the answer is stored and which language the matcher is written in are stack choices and belong in the low-level design.

### What the matcher reads

| Option | Pros | Cons |
|---|---|---|
| **The remittance and the lookup tables only (chosen)** | The smallest input that answers every golden case. An answer cannot depend on claim data that is missing or wrong. | A later check that needs the claim, like comparing procedure codes line by line, adds an input. |
| The remittance, the claim and the tables | Ready for that check today. | The claim is passed in and never read, which suggests it matters when it does not. |
| The claim is optional | Flexible. | Two paths through the matcher, and an answer does not show which one ran. |

Status, denials, remarks, what the patient owes and the deadline all come from the remittance. An input that is never read misleads whoever reads the code, and adding one later is a small change.

### A line with more than one denial

| Option | Pros | Cons |
|---|---|---|
| **Every line has a list of denials, usually one (chosen)** | Nothing the payer said is dropped. A biller sees every reason to fix, such as CO-97 and CO-16 on one line. | Grading has to turn a list of one into the answer key's single denial. |
| One denial per line, picked by a fixed rule such as the largest amount | Matches the answer key's shape. | Hides a real reason, and the rule is ours, not the payer's. |
| One denial per line, and a line with two goes to review | Never hides anything. | Sends lines to a person that the matcher could have answered. |

Hiding a reason the payer gave is the kind of silent error RemitWatch exists to prevent. Turning a list of one into the key's shape is a small step in grading.

### Pairing remark codes with denials

| Option | Pros | Cons |
|---|---|---|
| **Supplemental remarks explain the line's denials as a set (chosen)** | States only what the remittance says. Nothing is invented. | When a line has two denials, the biller works out which remark goes with which. |
| Copy every supplemental remark onto every denial on the line | Each denial reads on its own. | Says M80 explains CO-16, which the payer never said. |
| A new table of which remarks go with which reason codes | The most precise pairing. | A change to the shared reference tables, and one more table to keep right. |

The remittance lists remarks beside the adjustments and never says which one a remark belongs to. The schema already refused to store that link because no span can prove it, and the matcher follows the same rule. With one denial on a line, which is every case in the golden set, the set is the pairing.

### Claim status while lines wait on review

| Option | Pros | Cons |
|---|---|---|
| **Any line in review or not matched means the claim waits on review, and the matched lines still get full answers (chosen)** | One plain rule, as the schema doc promised. Nobody treats a claim as settled while a line is unchecked. | When line 1 is paid and line 2 denied, the claim is partially paid whatever line 3 turns out to be, but it still says waiting. |
| Status from the matched lines only, plus a flag for lines in review | The status is always paid, partially paid or denied. | A denied claim can quietly become partially paid later, and anyone reading only the status misses the flag. |
| Waits on review only when the line in review could still change the status | The most precise status. | A harder rule to explain, and the line in review may hold a denial nobody has seen, with its own deadline. |

The status answers "is this claim settled?", and it is not while a line is unchecked. The matched lines get their answers anyway, so waiting holds nothing up.

### A denial whose reason code has no category

| Option | Pros | Cons |
|---|---|---|
| **Report the denial with a blank category (chosen)** | The denial is never lost. Follows the schema's rule that a blank stays blank. | Anything that groups denials by category needs a bucket for no category. |
| Treat it like an unknown code and send the line to review | A person looks at anything odd. | Holds a line whose code the matcher understands. |
| Add an "other" category | No blanks. | Changes the category list in the shared schema. |

Codes like 1, 2, 3 and 45 have no category because they are not denials on their own, but a payer could still send one under CO. The denial and its amount are certain and only the bucket is missing, so saying so openly beats inventing one.

### Where the appeal deadline goes

| Option | Pros | Cons |
|---|---|---|
| **One deadline per claim, only when a matched line is denied (chosen)** | Every line on a remittance shares its date and payer, so one value says it all. A paid claim has nothing to appeal. | If payers set different windows per denial type, the deadline moves to the line. |
| A deadline on every denied line | Each denial reads on its own. | Repeats the same date on every line. |
| A deadline on every claim | Never blank. | Suggests a paid claim has something to appeal. |

The payer table has one window per payer, so one deadline per claim is all the data supports. Moving it to the line later is a small change.

### Codes the tables do not know

| Option | Pros | Cons |
|---|---|---|
| **The line is not matched, with the reason, and the claim waits on review. An unknown payer holds every line (chosen)** | Never guesses. Uses the review path the schema already has. The answer still records the table versions. | Waiting on review now has two causes, a value extraction could not prove and a code our tables do not know. The reason says which. |
| Stop and give no answer for the remittance | Simplest, and impossible to miss. | One unknown remark blocks every line, and with no answer there is no record of which table versions failed. |
| Match the line anyway and list the unknown code as a warning | Nothing is held up. | Partly a guess. An unknown remark could be the supplemental one that explains a denial. |

The tables list only the codes we have seen, so unknown codes will appear in real use. Holding one line and naming the code keeps the other lines moving and tells the reviewer exactly which table to fix.

### The shape of the answer

| Option | Pros | Cons |
|---|---|---|
| **The matcher has its own answer shape, and grading turns it into the answer key's shape (chosen)** | The shared schema stays as it is. The answer carries everything above, from several denials per line to the table versions. | Two similar shapes, with a small conversion step in grading. |
| Use the answer key's shape as the answer | One shape, and grading compares directly. | No room for several denials, the deadline, alerts, table versions or lines not matched. |
| Grow the answer key's shape to hold everything | One richer shape. | Changes the shared schema and the golden files, which the extraction service also builds against. |

The answer key says what a correct answer must contain. The answer is what the matcher tells people. They serve different readers, so each gets its own shape.

### How grading works

| Option | Pros | Cons |
|---|---|---|
| **Every claim must match exactly, with named tests for each trap, a check on the totals, and a report with accuracy, totals and every difference (chosen)** | The rules are fixed, so anything short of exact is a bug. A failing trap test names the rule that broke. The report can feed a dashboard later. | Strict. One cent off fails the run, which is what we want. |
| An accuracy score that must pass a threshold such as 98% | A number to track over time. | For fixed rules, 98% is a known bug we agreed to live with. |
| Check only the totals | Quick to write. | Two wrong answers can cancel out. Calling a near miss denied and a real denial paid keeps the totals right. |

The accuracy score is still in the report, as the top line. It just does not decide whether the test passes. The same report will grade AI denial tools in the trust layer, where less than 100% is normal and is the number people watch.

### How the rules are organised

| Option | Pros | Cons |
|---|---|---|
| **One function that walks each line through the rules in order (chosen for now)** | About a page you can read top to bottom, with the order of the rules in plain sight. | Adding many rules means editing that function. |
| A list of named rules run by a small engine | New rules plug in without touching the others. Each part of an answer can say which rule produced it. | An engine for seven rules, with the order hidden inside it, which is where bugs hide. |

Seven fixed rules are easiest to check by reading them. We switch to named rules when the rule count grows or when the trust layer needs to know which rule produced each part of an answer, whichever comes first. This is listed under future work.

## Cross-cutting concerns

### Privacy

The matcher sees no patient data beyond what the schema already keeps. A remittance holds a claim ID, codes, dates and amounts, with no name and no patient ID. The answer holds the same kind of values. So the matcher adds nothing to protect beyond the remittances themselves.

### Auditability

Every answer should answer "why does it say that?" For that, each answer carries the following.

- The version of each lookup table it used, so the same answer can be rerun after the tables change.
- For every denial, the group code, reason code and amount exactly as the remittance gave them, next to the category the table gave.
- For every line not matched, the reason in plain words, such as `unknown remark code N999`.

Together with the extraction audit record, which ties each value to the characters it was read from, a biller can follow a denial from the answer back to the page.

### Repeatable results

The matcher uses no LLM, no clock and nothing kept between runs, and the tables are passed in rather than read from a shared place. So the same remittance and the same table versions always give the same answer. That is what lets the golden set test it exactly, and what makes it fit to be the referee for AI tools whose own answers can change between runs.

### Codes that change over time

Each code is looked up on the remittance date, not on today's date. A code retired last year still has its meaning on a remittance from two years ago, and a code added next year is unknown on a remittance from today. Rerunning an old remittance with newer tables can therefore give a different answer, which is why every answer records its table versions.

## Testing

There are two layers. Rule tests use small remittances built by hand to test each rule on its own, including cases the golden set does not have. The golden run grades the matcher on all 50 golden claims. Both run on every change, are fast, and give the same result every time.

### Rule tests

| What we test | How | Why it matters |
|---|---|---|
| The denial rule | CO-197, OA-18 and a PI adjustment are each a denial. CO-45, PR-1, PR-2, PR-3 and a CR adjustment are not. | This one rule decides paid or denied, and the golden set has no PI or CR case. |
| Two denials on one line | A line with CO-97 and CO-16 reports both, each with its own category. | The golden set never has two. |
| A denial with no category | CO-3 is reported as a denial with a blank category. | The blank must never be filled in. |
| Remark codes | M80 lands in the line's remarks and MA18 in its alerts. A supplemental remark on a paid line stays on the line. | Alerts never explain a denial. |
| What the patient owes | PR-1 plus PR-2 on one line adds up, as on CLM-0009. A line with no PR owes 0.00. | It is scored on every line of the answer key. |
| Claim status | Paid, partially paid and denied from matched lines. Waiting on review when one line is in review, when every line is in review, and when a line has an unknown code. | Waiting on review must win over every other status. |
| Appeal deadline | Each payer's window is added to the remittance date. A paid claim has none. A claim waiting on review with a denied matched line still has one. | A wrong deadline can cost the provider the appeal. |
| Unknown codes | An unknown reason code or remark code leaves its line not matched, with the reason. A code outside its valid dates is treated the same. An unknown payer leaves every line not matched. | Never guess. |
| Table versions | A test passes its own small tables with their own versions, and the answer reports exactly those versions. | Proves the matcher uses the tables it is given and nothing else. |
| Same answer every time | The same remittance run twice gives equal answers. | The matcher is the referee. |

### Golden run

The golden run matches all 50 golden remittances, turns each answer into the answer key's shape, and compares it with the key. It produces a report at three levels.

| Level | What it shows |
|---|---|
| Accuracy | How many claims match the key exactly, for example 50 of 50. |
| Totals | Paid, partially paid, denied and denied lines, as the key expects and as the matcher found. |
| Differences | Every claim and line that differs, and how, for example `CLM-0032 line 1, expected no denial, got CO-197`. |

The test passes only when the differences list is empty. On top of that, named tests cover each trap so a failure says which rule broke.

- CO-45 on every paid line is never a denial.
- PR-1, PR-2 and PR-3 are never denials, including PR-1 and PR-2 stacked on CLM-0009.
- The alerts MA01 (CLM-0005, CLM-0030, CLM-0039, CLM-0050) and MA18 (CLM-0011, CLM-0042) explain nothing and the claims stay paid.
- CLM-0008 is partially paid, not denied.
- The seven near misses (CLM-0032, 0033, 0034, 0035, 0037, 0038, 0044) stay paid.
- The 8 planted denials each have the right group, reason code, category and remarks, with M80 on CLM-0019 and N290 on CLM-0022.

## Risks and future work

### Risks

| Risk | What could go wrong | How we reduce it |
|---|---|---|
| **The denial rule is too broad** | Some CO and OA codes reduce a payment without denying anything. CO-253, a sequestration cut, is on nearly every Medicare remittance, and OA-23 marks what another payer already paid. Our rule would call both denials. | Neither appears in the golden set or the tables, so today they come out as unknown codes and wait on review rather than being called denials. A table flag for codes that are never denials is future work, and must land before those codes are added to the tables. |
| **A line with a small denial is a denied line** | A line paid 80.00 with a CO-97 cut of 20.00 counts as denied, and so does its claim's status. | The answer gives the amount of every denial, so whatever shows it can tell a small cut from a full denial. Whether status should weigh amounts is a question for the trust layer. |
| **The deadline counts from the printed date** | Some payers count the appeal window from the date the notice was received, and some set different windows by plan or by denial type. | Counting from the printed date gives the earlier date, so the deadline errs on the safe side. Windows per plan or per denial type are future work. |
| **Lines matched by position** | The matcher passes on the remittance's line numbers. If a payer split or dropped a line, line 2 on the remittance is not line 2 on the claim, and a denial gets pinned on the wrong service. | Same as in the schema doc. Matching lines properly is future work, and the matcher does not read the claim until then. |
| **The golden set is simpler than real remittances** | Every denied line has one denial, every claim has one remittance, and the tables hold only the codes the golden set uses. Real data will bring many unknown codes and blank categories at first. | Rule tests cover the cases the golden set lacks. The share of lines not matched because of unknown codes is worth watching once real data arrives, since a jump means the tables are behind. |
| **A wrong matcher grades every tool wrong** | The trust layer grades AI tools against the matcher, so a bug in the matcher shows up as a mistake by every tool. | Exact grading on the golden set, named trap tests, and table versions on every answer so any disputed answer can be rerun. |

### Future work

In rough order of value.

1. **Codes that are never denials,** such as CO-253 and OA-23, marked in the reason code table so the rule leaves them out.
2. **Named rules run by a small engine,** once the rules grow or the trust layer needs to know which rule produced each part of an answer.
3. **Line matching against the claim,** by a line ID or by procedure, date and amount, which is when the matcher starts reading the claim.
4. **A claim's full remittance history,** so a reversal and a corrected payment after a resubmission change the answer over time.
5. **Appeal windows by plan or by denial type,** which moves the deadline from the claim to each denial.
6. **A dashboard** on top of the grading report, starting with accuracy and drilling down to totals and each difference.
7. **The low-level design,** which picks the stack and covers how the answer is stored and how the tests run on every change.

## Appendix

### A1. What the group codes and CO-45 mean

X12 defines four group codes in use today. CO is a contractual obligation, OA an other adjustment, PI a payer initiated reduction and PR the patient's responsibility ([X12 group codes](https://x12.org/codes/claim-adjustment-group-codes)). A fifth, CR for corrections and reversals, is marked as not to be used from version 005010 of the 835 ([X12 reason codes](https://x12.org/codes/claim-adjustment-reason-codes)). CARC 45 means the charge exceeds the fee schedule or the contracted fee, and X12 notes it is used with CO or PR depending on who is liable. Under CO it is the contract discount, which the provider writes off.

### A2. Why alert remarks never explain a denial

X12's remark code list says alert remarks are all prefaced with "Alert:", carry information about how the remittance was processed, and are never related to a specific adjustment or reason code ([X12 remark codes](https://x12.org/codes/remittance-advice-remark-codes)). MA01, for example, begins "Alert: If you do not agree with what we approved". Supplemental remarks such as M80 ("Not covered when performed during the same session/date as a previously processed service") explain an adjustment. Which remark is which comes from the remark code table, never from the matcher.
