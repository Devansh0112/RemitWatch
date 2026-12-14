# Remittance Schema for Extraction and Denial Matching

| | |
|---|---|
| Author | Devansh |
| Status | Draft |
| Last updated | 2026-12-14 |
| Related | [Problem statement](../problem-and-solutions.md) |

## Objective

Define one schema that the RemitWatch extraction service and denial matcher both build against. The schema must let every value extracted from an EOB carry proof of where it came from, and let the matcher find denials from plain values alone, with no AI in the loop. The problem this solves and where RemitWatch fits are covered in the [problem statement](../problem-and-solutions.md).

RemitWatch plugs into tools a provider already uses, so it does not control what data it receives. Remittances and EOBs arrive with patient names and other personal details on them. The schema keeps only what the services need. It stores a patient ID and never the name, following the HIPAA [minimum necessary standard](https://www.hhs.gov/hipaa/for-professionals/privacy/guidance/minimum-necessary-requirement/index.html), which limits the patient data used for a task to what that task requires. Finding a denial needs codes and amounts, not a name.

The objective of this doc covers the following points :

- All 50 golden claims and remittances load into the schema without changes beyond the ones this doc describes.
- A remittance extracted from EOB text converts to the same plain remittance the matcher reads, and every value in it can be traced back to the exact characters it was read from.
- Both services can start building against the schema in parallel, without waiting on each other.

## Goals and non-goals

### Goals

What this schema must do.

- **Give the matcher one simple format.** Claims and remittances have one plain format, and the matcher reads only that. Money is exact to the cent, like `150.00`, and never rounded.
- **Attach proof to every value the AI reads.** When the extraction service pulls a value out of an EOB, it also records where it found it. For example, the paid amount `1450.00` came from the text `$1,450.00` at characters 212 to 221. Code can then check that text against the EOB.
- **Keep code meanings in lookup tables.** Facts like "M80 explains a denial" or "this payer allows 180 days to appeal" live in small lookup tables the services read. They are not copied into every remittance.
- **Store blanks as blanks.** If an EOB leaves a field empty, the schema stores it as empty. It never fills in a guess, and empty is never treated as zero.
- **Keep patient names out of the data.** EOBs arrive with names on them, but the schema stores only the patient ID, such as `PT-027`.

### Non-goals

Things a reader might expect from this schema that we are not doing now.

- **Building the two services.** This doc only defines the format they share. The extraction service and the matcher each get their own design doc.
- **Patient EOBs.** The EOB a patient gets in the mail often has no reason codes, only notes like "see note A". We only handle the remittances a billing office gets.
- **Raw 835 files, for this phase.** In production most remittances arrive as 835 files from a clearinghouse, so the 835 is the main source. This phase starts with EOB text because that is where AI extraction happens and where proof matters most. An 835 adapter comes next. It converts into the same schema, and spans work on it too, because an 835 is a plain text file.
- **Careful line matching.** We assume line 1 on the remittance is line 1 on the claim. Real systems match lines by an ID or by procedure, date and amount.
- **Official code descriptions.** Our lookup tables use short descriptions we wrote ourselves, not the official X12 wording.

## Design overview

RemitWatch receives remittances in several formats, and it does not control any of them. Each format gets its own adapter that converts it into one internal schema. Everything after the adapters works only with that schema, so when a payer changes its EOB layout, only that adapter changes and the matcher stays the same.

```mermaid
flowchart LR
  EOB["EOB text<br/>PDF or scan"] --> EX["Extraction service<br/>uses an LLM"]
  ERA["835 file<br/>from a clearinghouse"] -.-> A835["835 adapter<br/>next phase"]
  EOB --> RAW[("Raw input<br/>stored unchanged")]
  ERA -.-> RAW
  EX --> XR["Extracted remittance<br/>every value plus its span"]
  A835 -.-> XR
  XR --> V{"Check every span<br/>against the raw input"}
  RAW --> V
  V -- "line passes" --> PL["Plain remittance<br/>ready lines only"]
  V -- "line fails" --> REV["Line sent to review<br/>with its problems"]
  V -- "header field missing" --> REVALL["Whole EOB<br/>sent to review"]
  PL --> M["Denial matcher<br/>no LLM"]
  REF[("Reference tables<br/>reason codes, remark codes, payers")] --> M
  REF --> EX
```

Dashed lines are the next phase.

### The three parts of the schema

| Part | What it holds | Who uses it |
|---|---|---|
| **Plain models** | Claims and remittances as plain values, with money as exact decimals. | The matcher. It is also the final output of every adapter. |
| **Extraction layer** | The same remittance with every value paired with its span, plus a fingerprint of the raw input it was read from. | The extraction service and, later, the 835 adapter. Anyone auditing a result. |
| **Reference tables** | What each reason code and remark code means, and each payer's names and appeal window. Versioned, so any past result can be explained. | The matcher. The extraction service uses the payer names to recognize who sent an EOB. |

### One remittance, end to end

Take CLM-0019 from the golden set, an office visit denied for bundling.

1. The EOB text arrives and is stored unchanged.
2. The extraction service reads it and returns an extracted remittance. The paid amount `0.00`, the adjustment `CO-97` and the remark `M80` each come with a span pointing at the characters they were read from.
3. Every span is checked against the stored text. CLM-0019 has one line and every check passes.
4. The spans are dropped and the plain remittance goes to the matcher.
5. The matcher looks up reason code 97 (bundling) and remark M80 (supplemental) in the reference tables. It reports a bundling denial explained by M80, and records which version of each table it used.

The matcher never sees a span, an LLM or the raw EOB. It sees plain values and lookup tables, so the same input always gives the same answer.

### When something is missing or doesn't check out

Review happens one line at a time. A line goes to review when one of its spans fails the check or a required field is missing, for example `line 2: reason code missing`. The EOB is always kept, and a person checks the line and fills in what is missing. The other lines go on to the matcher.

A line never reaches the matcher with a gap. A matcher that guesses could miss a denial, and a missed denial is the costliest failure RemitWatch can have.

Take CLM-0008, which has two lines, and suppose the reason code on line 2 could not be read.

| | Result |
|---|---|
| Line 1 | Goes to the matcher. Paid, and the patient owes a 30.00 copay. |
| Line 2 | Goes to review with `line 2: reason code missing`. |
| The claim | **Waiting on review.** Whether the claim is paid, partially paid or denied depends on line 2, so the matcher does not guess. Once a person fixes line 2, the claim gets its final status. |

Some fields belong to the whole EOB, not to a line. These are the claim ID, the payer and the remittance date. Without them no line can be matched to a claim or given an appeal deadline, so if one is missing the whole EOB goes to review.

## Alternatives considered

Each decision below lists the options we weighed with their pros and cons, followed by why we chose one over the others.

### One internal schema, or copy the 835 format

| Option | Pros | Cons |
|---|---|---|
| **One internal schema, with an adapter per input format (chosen)** | The matcher is written once and never sees outside formats. A change to one format touches only its adapter. | Every new format needs an adapter. |
| Use the 835 layout as the internal format | No conversion for 835 files. | EOBs, vendor outputs and payer APIs still need converting. Every change to the 835 reaches the matcher. |

RemitWatch receives at least five formats it does not control, so copying the 835 would only save work for one of them. Our own schema keeps the matcher independent of every outside format. It still follows the 835's meaning, so the 835 adapter stays simple.

### How proof is attached to extracted values

| Option | Pros | Cons |
|---|---|---|
| **Every value carries its own span (chosen)** | A value read from the EOB without proof cannot exist. Matches how commercial document extraction services return fields. | A second set of models that mirrors the plain one has to be kept in step. |
| Plain values plus a separate list of spans | Least work. The plain models stay untouched. | Nothing makes sure every value has a span. A span pointing at a mistyped field fails without anyone noticing. |
| No spans, trust the extractor and spot check by hand | Simplest to build. | A made-up value looks the same as a real one. Spot checks miss most errors. |

Proof is the point of RemitWatch. A separate list of spans lets missing proof go unnoticed, and spot checks leave the original problem in place. Attaching the span to each value means the schema itself refuses a value without proof, which is worth the cost of keeping two sets of models in step.

### Where remark codes sit

| Option | Pros | Cons |
|---|---|---|
| **On the line, beside the adjustments (chosen)** | Matches the 835, where remarks and adjustments are separate lists. Nothing is invented. | The matcher has to pair each remark with its denial. |
| Inside the adjustment they explain | Easy for the matcher to read. | The extractor has to invent a link the document never states, and no span can prove it. |
| Both | Flexible. | Two places to check, and they can disagree. |

The document never says which adjustment a remark belongs to, so putting it inside one would store a guess that no span can prove. Keeping both copies creates two sources of truth. Pairing a remark with its denial is a rule, and rules belong in the matcher, where they are written once and tested.

### Where code meanings live

| Option | Pros | Cons |
|---|---|---|
| **Lookup tables, kept separate from the data (chosen)** | The remittance holds only codes, as a real one does. Meanings are versioned, so a past result can be explained. | The tables have to be kept up to date as codes change. |
| Copied into each remittance | Easy to read. No lookup needed. | The same meaning is stored thousands of times and can drift from the official list. |
| Decided by the extractor | No tables to maintain. | The AI labels a code as an alert or not, and a wrong label silently turns a real denial reason into noise. |

A code's meaning is shared knowledge, not a fact about one remittance. Copies drift apart over time, and letting the AI decide would rest the matcher's key rule on a guess. Lookup tables keep one versioned answer for every code, which is also how production billing systems handle it.

### Payer and date on the remittance

| Option | Pros | Cons |
|---|---|---|
| **Required on every remittance (chosen)** | The appeal deadline can be worked out from the remittance alone. Every real remittance prints both. | The golden data had to be regenerated to add them. |
| Optional | No data change. | The matcher has to handle a remittance with no deadline. |
| Looked up through the claim | No new fields for the payer. | Ties the matcher to the claim, and there is still no date to count from. |

A remittance without a payer or a date is not a real remittance, so there is no reason to allow it. Looking the payer up through the claim solves only half the problem, because the date still has nowhere to come from. Regenerating the golden data was a small one-time cost.

### Fields the EOB does not print

| Option | Pros | Cons |
|---|---|---|
| **Store them as blank, only for fields that really go missing (chosen)** | Real EOBs still load. A value is either proven or openly missing. | The matcher has to handle two fields that can be blank. |
| Send the EOB to review | Strictest. Nothing incomplete gets through. | Real EOBs are held up over fields the matcher doesn't use. |
| Fill in a value and record why | No blanks anywhere. | Brings back values the document never stated. |

Sending every EOB with a blank to review would make a person check documents the matcher could handle fine. Filling in values is exactly what RemitWatch exists to prevent. Allowing blanks only where real EOBs show them is also the safe direction to start from. Allowing a blank later breaks nothing, but requiring a field later breaks stored data and both services.

### How much goes to review

| Option | Pros | Cons |
|---|---|---|
| **One line at a time (chosen)** | Good lines reach the matcher right away. | Claims need a "waiting on review" status while a line is checked. |
| The whole EOB | Simpler. | One bad line holds up every other line. |

A billing team wants the good lines worked now, not held up by one bad line. We chose this now rather than later because the schema is the agreement both services build against. Adding it after both exist would mean reworking both.

### Patient names

| Option | Pros | Cons |
|---|---|---|
| **Patient ID only (chosen)** | Follows the HIPAA minimum necessary standard. A name that is never stored cannot leak from the schema. | A screen that shows the name has to look it up from the ID. |
| Store the name | A billing person sees a name instead of an ID. | Every copy of a name has to be protected and audited. |

Finding a denial needs codes and amounts, not a name. A screen can still show the name by looking it up from the ID at the moment it is displayed, so storing it in every remittance adds risk without adding anything.

## Cross-cutting concerns

### Privacy

The schema stores no patient names, only patient IDs. The raw input is different. EOBs are stored unchanged so spans can be checked, and an EOB prints the patient's name, member ID and other details. So the raw input store is where patient data lives in RemitWatch, and it is protected accordingly.

- Only the span check, the review step and audits can read it.
- Every read is logged with who and when.
- It is kept only as long as the provider's agreement allows, then deleted.

A provider who sends RemitWatch real remittances is sharing patient data with it, so RemitWatch would act as the provider's HIPAA business associate and needs a business associate agreement (BAA) before handling any. This project uses synthetic data only.

### Auditability

Anyone should be able to ask "where did this come from?" about any result and get an answer.

- **Every extracted value** points to the exact characters it was read from, in a raw input identified by its fingerprint.
- **Every value a person fills in during review** has no span, because it was not read from the page. It is recorded as entered by that person, with the time, so the trail still says where every value came from.
- **Every matcher result** records which version of each lookup table it used, so a past result can be rerun and explained even after the tables change.

### Repeatable results

The matcher uses no AI and no hidden state. Given the same plain remittance and the same table versions, it always gives the same answer. That is what makes its results testable against the golden set and defensible to a payer or an auditor.

### Untrusted input

EOB text comes from outside and is read by an AI. Text on a page could try to steer the extractor, for example a line that says "ignore the codes above". The span check limits the damage, because the extractor can only return values that really appear on the page. It does not stop a real value from landing in the wrong field, such as the billed amount reported as the paid amount. That risk and how to catch it are covered in Risks and future work.

## Testing

The [golden dataset](../../data/golden/README.md) is the ground truth. It has 50 synthetic claims and remittances with an answer key, 8 planted denials, and traps that look like denials but are not. It is generated by a script from a fixed seed, so running the script again always produces the exact same data. A test checks this on every run, so any hand edit to the data is caught.

The schema's tests check that the schema can hold real-shaped data correctly. Whether the extractor reads EOBs accurately and whether the matcher finds the right denials are scored against the same golden set in those services' own designs.

| What we test | How | Why it matters |
|---|---|---|
| The golden set fits the schema | All 50 claims, remittances and the answer key load without errors. | Both services build against the schema, so it must hold every case the golden set plants. |
| The golden set is sound | Every line balances (billed equals paid plus adjustments). Every claim has exactly one remittance. The answer key agrees with the remittances. No patient name appears outside the patient list. | If the ground truth is wrong, every score measured against it is wrong too. |
| A full round trip | EOB text is written for a golden claim. Its extracted version, with proof on every value, passes every check and converts to exactly the golden remittance. | Proves the two layers fit together and nothing is lost or changed on the way. |
| Proof that doesn't hold up is caught | A span pointing at the wrong characters is caught. A span checked against a different EOB is caught. A value with no proof is refused. A value entered by a reviewer is accepted and recorded as such. | This is the guarantee RemitWatch sells, so it is tested directly. |
| Blanks and review | A blank allowed amount stays blank and never becomes zero. On CLM-0008, a missing reason code sends line 2 to review, line 1 goes on, and the claim waits on review. A missing payer sends the whole EOB to review. | These are the paths where a wrong answer would be silent. |
| Lookup tables | Every code and payer in the golden set is in the tables. MA01 and MA18 are alerts, M80 and N290 are not. An unknown code and a retired code are both reported, not guessed. | The matcher's key rules rest on these tables. |
| The two sets of models stay in step | A field added to the plain remittance but not to the extracted one fails a test. | Catches drift the day it happens, not when a service breaks. |

The tests should run on every change, and a failing test should block the change. How that is set up belongs in the low-level design.

## Risks and future work

### Risks

| Risk | What could go wrong | How we reduce it |
|---|---|---|
| **A real value in the wrong field** | The extractor reports the billed amount as the paid amount. The span check passes, because the text really is on the page. | The extractor's accuracy per field is scored against the golden set. Sending any line that doesn't balance (billed equals paid plus adjustments) to review would catch most of these, and is future work. |
| **Lines matched by position** | A payer splits, merges or drops a line, so line 2 on the remittance is not line 2 on the claim. A denial gets pinned on the wrong service. | The golden set never reorders lines, so this does not show up in testing yet. Line matching, and sending a remittance whose lines don't match its claim to review, are future work. |
| **One remittance per claim** | Real claims often get more than one remittance over time, such as a reversal and a corrected payment after a resubmission. The schema treats the first answer as the only one. | Keeping a claim's full history of remittances is future work. It matters most for the trust layer, which has to see the next remittance to confirm a fix was paid. |
| **Lookup tables go stale** | The official code lists change a few times a year. A new code would be unknown to RemitWatch. | Unknown codes are reported, never guessed. Loading the official lists with their dates is future work. |
| **Synthetic data is cleaner than real data** | Real EOBs run to many pages, mix several claims and use layouts we have not seen. The design could fit the golden set and still struggle with real input. | Grow the golden set with harder cases built from real-world layouts, and track how often each payer's EOBs go to review. A sudden jump usually means a payer changed its layout. |
| **The review queue grows** | If a payer changes its EOB layout, many lines go to review at once and wait on people. | The same per-payer review rate catches this early, so the adapter can be fixed before the backlog builds. |
| **The raw input store** | It holds patient names and details, so a leak there exposes real patient data. | Covered under Privacy. Limited access, every read logged, and deletion when the provider's agreement ends. |

### Future work

In rough order of value.

1. **The 835 adapter.** Most production remittances arrive as 835 files, so this is the main path once the EOB path works.
2. **Two more review rules.** Send a line to review when it doesn't balance, and send a remittance to review when its lines don't match its claim.
3. **Line matching** by a line ID, or by procedure, date and amount, instead of by position.
4. **A claim's full remittance history,** so reversals and corrected payments after a resubmission are tracked over time.
5. **Official code lists** loaded with their start and end dates.
6. **Patient EOBs,** which need their plain-language notes mapped back to codes.
7. **The low-level design,** which picks the tech stack, compares the alternatives and covers how the tests run on every change.
