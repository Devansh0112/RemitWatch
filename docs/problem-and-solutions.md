# Health Insurance Claim Denials: The Problem and Possible Solutions

2026-12-07 · Devansh

> Originally written in Notion. This copy lives in the repo so the problem statement sits next to the code.

## Contents

- [Background](#background)
- [The Problem](#the-problem)
- [What Exists Today](#what-exists-today)
- [Our Solution - RemitWatch](#our-solution---remitwatch)
- [Long-Term Vision](#long-term-vision)
- [Appendix: Glossary](#appendix-glossary)
- [Appendix: Sources](#appendix-sources)

## Background

Providers (hospitals, clinics and doctors' offices) deliver care to patients and then bill the patient's insurer, known as the **payer**, to get paid. After each visit the provider sends this bill as a **claim**. The payer reviews the claim against the patient's plan and its own rules, and can pay it in full, pay only part of it, or deny it. A claim is cut or denied for a specific reason, such as insurance that was not active on the date of care, a missing **prior authorization**, a diagnosis code that does not support the procedure, or a claim filed after the deadline. The payer's decision and its reason codes come back on a **remittance**, often weeks after the issue was encountered.

A billing specialist at the practice, or at a billing company it hires, then works each denial by hand. They read the reason code, pull up the original claim and the patient's chart to find what went wrong, and then fix and resubmit the claim, file an appeal, bill the patient or write the amount off. Most practices do not have enough staff to do this for every denial, so many denials are never worked at all.

The diagram below shows where this happens in the **revenue cycle**. Bold terms are defined in the Glossary at the end.

![Revenue cycle, 12 steps with one resubmit loop](images/revenue-cycle.svg)

## The Problem

To recover payment on a denied claim, the billing team has to work the denial by hand. They read the reason code and find the error. Then they correct it and resubmit the claim, or file an appeal.

This work is slow. Each denial takes staff time, and denials arrive faster than most teams can clear them. So they pile up, and some sit until the filing deadline passes. When that happens, the provider loses the money.

Providers lose money in three ways. First, they lose the revenue on denials that are never recovered. Second, they pay for the staff time spent reworking the denials they do recover. Third, their cash flow slows down, because even a recovered claim is paid weeks or months late.

Working denials is expensive on its own. These are the costs reported by HFMA ([HFMA 2024](https://www.hfma.org/revenue-cycle/denials-management/navigating-the-rising-tide-of-denials/)).

| Cost | Amount |
|---|---|
| Average cost to rework one denial | \$47.77 for Medicare Advantage, \$63.76 for commercial plans |
| Yearly cost of reworking denials across the US | Nearly \$20 billion |
| Healthcare leaders who lose \$500,000 or more a year to denials | 22%, and 1 in 10 lose over \$2 million |

The problem is also not going away. The share of providers with high denial rates rose from 31% in 2022 to 41% in 2025, and it stayed at 40% in 2026. Many providers have upgraded their claims tools in that time, but the rates have not come down. Experian Health's State of Claims 2026 survey of 204 healthcare staff shows this ([Experian 2026](https://www.experian.com/blogs/healthcare/state-of-claims-2026/)).

| Finding | Result |
|---|---|
| Providers with 10% or more of claims denied | 31% in 2022, 38% in 2024, 41% in 2025, 40% in 2026 |
| Providers who upgraded or replaced their claims technology in the past year | 48% |
| Providers who rank reducing denials as a priority | 89% |
| Most cited denial reasons | Services not covered (53%), changing payer policies (31%), coding errors and prior authorization (25% each) |

Nearly half of providers changed their claims technology in the past year, yet denial rates held steady. New tools alone have not solved the problem.

## What Exists Today

Many products and services already target denials. They fall into seven groups, based on where in the process they act.

### Front-end prevention

These tools check patient and insurance data before the claim is created. The goal is to stop denials that start with bad registration data.

**Where it acts**

Steps 1 to 3, during registration, eligibility checks and prior authorization.

**Examples**

[Experian Health Patient Access Curator](https://www.experian.com/lp/healthcare/patient-access-curator) validates demographics, eligibility, insurance discovery, coordination of benefits and the Medicare ID in seconds.

**Gaps**

They cannot help with a denial that has already happened. They also cannot prevent denials caused by the payer, such as services the plan does not cover or a policy that changed. Most are sold to hospitals and health systems.

### Claim scrubbers and clearinghouses

A clearinghouse sits between the provider and the payer. It checks each claim against format and payer rules, then sends it on. It also passes remittances back to the provider.

**Where it acts**

Step 7 (Scrub and submit), just before the claim reaches the payer, and step 9 (Remittance), when the remittance comes back.

**Examples**

[Waystar](https://www.techtarget.com/revcyclemanagement/news/366649778/Waystar-expands-AI-powered-agentic-revenue-cycle-tools) runs a clearinghouse and has added prior authorization and denial prevention tools. [Experian Health ClaimSource](https://www.experian.com/blogs/healthcare/2023/05/4-ways-to-improve-healthcare-claims-processing-in-2023/) manages claims from submission to payment.

**Gaps**

Scrubbers catch missing fields and formatting errors. They cannot catch a payer's judgment call, such as medical necessity or coverage. When a denial comes back, the clearinghouse delivers it but does not resolve it.

### Denial management software

This software collects denials into work queues. It sorts them, assigns them to staff, tracks deadlines and reports on root causes.

**Where it acts**

Step 11 (Work the denials), when the billing team works the denials, and the follow-up after it.

**Examples**

[Experian Health Denials Workflow Manager](https://www.experian.com/blogs/healthcare/2023/06/healthcare-claim-denials-statistics-state-of-claims-report/) flags denied claims that can be resubmitted and tracks root causes. [Innovaccer Flow](https://innovaccer.com/blogs/top-ai-denial-management-software-hospitals-2026) hands denials to prior authorization and coding agents, and targets mid to large hospital systems.

**Gaps**

These tools organize the queue, but staff still investigate and fix each denial by hand. Most are built for large hospital teams and take real setup to connect to a practice's systems.

### Practice management software

Small practices often run scheduling, billing and claims in one system from a single vendor. Many of these systems now include denial features.

**Where it acts**

Mostly steps 5 to 7 (Code the visit, Build the claim, Scrub and submit), flagging claims likely to be denied before they are sent. Some also show denials in a list after the remittance arrives.

**Examples**

[ModMed Denial Assessment](https://www.modmed.com/resources/ai/how-to-reduce-denied-claims-and-rev-up-your-revenue-cycle) checks claims after scrubbing and before submission, and flags the ones likely to be denied. [AdvancedMD](https://www.advancedmd.com/?p=167356) and [Tebra](https://www.tebra.com/theintake/healthcare-reports/getting-paid-automated-denial-management-guide) offer similar billing automation for independent practices.

**Gaps**

The focus is on prevention before submission. Once a denial comes back, working it is still manual. The features only work inside that vendor's system, so a practice gets what its vendor offers and nothing more.

### Appeal automation

A newer group of startups automates the appeal itself. They gather the evidence, write the appeal letter, submit it and track the result.

**Where it acts**

Step 11, for denials that need an appeal.

**Examples**

[Aegis](https://www.ycombinator.com/launches/NZg-aegis-ai-revenue-recovery-engine-for-healthcare-providers) automates appeals end to end, from spotting the denial to submission and tracking. [Cofactor AI](https://hitconsultant.net/?p=84204) replaces the phone calls, emails and manual reviews of the appeal process.

**Gaps**

Many denials do not need an appeal. They need a corrected claim, a bill to the patient or a write-off, and these tools focus on the appeal path. Most of these companies are young, so results at scale are not yet proven.

### Autonomous denial resolution (AI agents)

The newest group uses AI agents to work denials with little or no human input. The agent reads the payer's response, decides the next step, corrects the claim and resubmits it.

**Where it acts**

Step 11 (Work the denials), across corrections, resubmissions and follow-up.

**Examples**

[Waystar](https://www.unite.ai/?p=456987) launched agents in August 2026 that interpret payer responses, apply payer rules and resubmit eligible denied claims on their own. [Commure](https://www.commure.com/blog/fixing-denials-before-they-happen-commures-ai-approach-to-rcm) says its system automates over 80% of denied claim reprocessing. [AKASA](https://akasa.com/?p=1884) resolves eligibility denials by reason code. [Adonis](https://www.pymnts.com/?p=3592755) uses agents that detect issues, suggest actions and move claims to resolution.

**Gaps**

Providers do not yet trust AI to decide on its own. In an Experian Health survey, only 5% would trust AI to make critical decisions independently, and 41% find it hard to trust AI's results ([Experian](https://www.experian.com/blogs/healthcare/new-survey-shows-providers-are-confident-but-cautious-about-ai-adoption-in-healthcare/), [Experian](https://www.experian.com/blogs/healthcare/rcm-and-ai/)). Leaders doubt these tools understand payer-specific rules, and many remember automation that failed to deliver before ([HFMA](https://www.hfma.org/revenue-cycle/denials-management/ai-adoption-in-denials-management-lags-as-other-rcm-uses-expand/), [HealthLeaders](https://www.healthleadersmedia.com/revenue-cycle/ais-trust-gap-slowing-revenue-cycle-transformation)). Half of leaders name data privacy as the biggest barrier. Independent proof of accuracy is still limited. Most of these products are built for large health systems, while independent practices often lack the IT staff and budget to adopt them ([MGMA](https://www.mgma.com/mgma-stat/medical-groups-add-rcm-automation-over-payer-demands)).

### Outsourced billing companies

Many providers hand their billing to an outside company. That company's staff submit the claims, post payments and work the denials for them.

**Where it acts**

Steps 6 to 12 (Build the claim through Bill the patient), done by people instead of the provider's own team.

**Examples**

They range from small local billing firms to large companies. [Ensemble Health Partners](https://www.beckershospitalreview.com/strategy/from-silos-to-systems-how-ensemble-is-creating-a-smarter-revenue-cycle/) runs the revenue cycle for more than 300 facilities and pairs its staff with its own AI agents.

**Gaps**

The provider hands over the work and loses sight of it ([Ensemble](https://www.ensemblehp.com/blog/revenue-cycle-outsourcing-guide/), [XiFin](https://www.xifin.com/resource/blog-post/the-revenue-cycle-question-health-system-leaders-are-actually-trying-to-answer/)). Results come from the vendor's own reports, so there is no independent check, and a health system juggling many vendors has no single view ([Healthfuse](https://healthfuse.com/featured/unlock-hidden-revenue-leakage/), [Ensemble](https://www.ensemblehp.com/blog/revenue-cycle-outsourcing-misconceptions/)). When the provider switches vendors, its history can be hard to take along ([AAFP](https://www.aafp.org/fpm/2012/0100/p14.pdf)).

### What's still missing

Across all seven groups, the same gaps keep showing up.

- No one independently checks whether automated actions are correct.
- Automation handles the simple claims, and the hard ones still land in a manual queue.
- Analytics answer the questions people think to ask, but rarely warn them first when a payer changes its behavior.
- Each tool works inside one vendor's system, so organizations that use several vendors have no single view.
- Decisions are hard to trace back to a clear rule and to the line in the remittance that triggered them.

## Our Solution - RemitWatch

Tools for working denials already exist, but providers cannot clearly see what those tools do or how well they work, and that lack of visibility holds back their adoption. RemitWatch brings that visibility. It is a trust layer across the AI denial tools providers already use. It evaluates every result those tools produce, explains it with proof, and shows how accurate each tool is.

It does not replace clearinghouses or AI agents. It sits between them and the billing team, so each tool becomes easier to trust and the provider always knows what was done on its behalf.

![End state, RemitWatch between existing tools and the billing team](images/remitwatch-trust-layer.svg)

**Evaluates every AI result.** For every corrected claim, rebill or appeal an AI tool produces, RemitWatch checks the action against the denial on the ERA (its group code, CARC and RARC) and the payer's billing rules. It then watches the next remittance to confirm whether the claim was actually paid.

**Explains each result with proof.** Every result links back to the payer rule that applies and the exact line on the 835 or the 837 claim. A biller or revenue cycle manager can see in seconds why the tool acted, instead of reworking the denial from scratch.

**Measures accuracy openly.** RemitWatch tracks how often each tool gets it right and its overturn rate, broken out by payer and denial category, and shows how its work affects clean claim rate and days in A/R. The provider sees these numbers directly, not only through the vendor's own reports.

**One view across vendors.** Health systems and billing companies that use several clearinghouses, denial tools or outsourced vendors see every AI result and its outcome in one place, side by side.

**Explains trend changes.** When denial patterns shift, for example a payer suddenly denying a CPT code it used to pay or tightening its prior authorization rules, RemitWatch flags the spike and helps the team understand what changed and why, before more claims go out the same way.

### Works with every type of tool

RemitWatch reads remittances and claims, which use the same standard format no matter which tool or team acted on a denial. So it works with all seven groups in What Exists Today.

| Existing tool | How RemitWatch works with it |
|---|---|
| Front-end prevention | Tracks registration and eligibility denials over time, such as CARC 27 (coverage terminated), so the provider can see whether its front-end tools actually lowered those denials and raised its clean claim rate. |
| Claim scrubbers and clearinghouses | Its ERAs (835 files) are RemitWatch's main data source. RemitWatch evaluates every corrected claim the clearinghouse resubmits, and confirms on the next remittance whether the payer paid it. |
| Denial management software | Follows each denial from the work queue to its outcome. It shows which denials staff worked, what action they took (rebill, appeal or write-off) and whether the money was recovered, broken out by payer and denial category. |
| Practice management software | Uses its claim data (the 837) to match each claim against its remittance. It checks whether the system's pre-submission edits and denial-risk flags actually prevented denials and improved first-pass yield. |
| Appeal automation | Tracks each appeal from filing to decision. It confirms the appeal went out within the payer's timely filing limit, records whether the denial was overturned, and reports the overturn rate by payer and denial reason. |
| Autonomous denial resolution (AI agents) | Evaluates every correction and resubmission the agent makes. It checks the action against the CARC and RARC on the remittance and the payer's rules, explains the decision with proof, and tracks how often the agent's fixes actually got paid. |
| Outsourced billing companies | Gives the provider an independent view of its vendor's work, instead of relying only on the vendor's own reports. It shows which denials were worked, what was done, how much was recovered, and how the vendor's results affect days in A/R. |

## Long-Term Vision

Over time, RemitWatch becomes one workbench where a billing team can see, compare and audit every denial tool it uses. A team should not have to jump between a clearinghouse portal, a denial queue and a billing company's reports to understand what happened to its money.

The idea is similar to how AI apps let people use many different models from one place. Those apps work because AI models offer open interfaces that any app can call. Most denial tools do not offer that today, so the vision grows in four levels.

| Level | What the billing team can do |
|---|---|
| See everything | View every denial, what each tool or team did about it, and the outcome, in one place |
| Compare tools | See which tool or team resolves each type of denial best, for example (illustrative numbers) one clearinghouse fixing 82% of eligibility denials and a billing company fixing 64% |
| Act from one place | Start an appeal or a resubmission in any connected tool without leaving RemitWatch |
| Test tools before adopting them | Try a new tool on the provider's own past denials, or run it alongside the current tool, and see how often it picks the fix that actually got paid |

The third level can use the Model Context Protocol (MCP), an open standard that lets AI apps call outside tools in a common way. If denial tools expose their actions through it, RemitWatch can work with all of them the same way an AI assistant works with its tools.

Comparing tools by real results is something no single vendor will offer, because no vendor will grade itself against its competitors. That makes a neutral workbench valuable to everyone involved.

**Test tools before adopting them.** Each provider's denial history stays on its own machine or server. When the provider considers a new tool, RemitWatch replays past denials or runs the tool in shadow mode alongside the current one, without sending anything to a payer. It then shows how often the new tool would have chosen the fix that actually got paid. Because patient data never leaves the provider, this also answers the privacy concern that half of healthcare leaders name as their biggest barrier to AI.

---

## Appendix: Glossary

**835** - The standard electronic file a payer sends back with a payment. It is the machine-readable form of a remittance.

**Adjudication** - The payer's review of a claim to decide what to pay.

**Appeal** - A formal request asking the payer to reverse a denial, usually with supporting documents.

**CARC and RARC** - Standard codes on a remittance. The CARC (Claim Adjustment Reason Code) gives the main reason a claim was paid differently than billed, and the RARC (Remittance Advice Remark Code) adds detail. [X12 reason code list](https://x12.org/codes/claim-adjustment-reason-codes)

**Claim** - The bill a provider sends to a patient's insurer to get paid for care. It is sent electronically as an 837 file.

**Clean claim rate** - The share of claims that pass every check and are accepted the first time they are submitted.

**Clearinghouse** - A service that checks claims for errors and passes them between providers and payers.

**Days in A/R** - The average number of days between delivering care and getting paid. A/R stands for accounts receivable, the money still owed to the provider.

**Denial** - A payer's decision not to pay all or part of a claim, always given with a reason code. [X12 reason code list](https://x12.org/codes/claim-adjustment-reason-codes)

**Eligibility** - Whether the patient's insurance is active and covers the service on the date of care.

**EOB (Explanation of Benefits)** - A paper or PDF remittance that staff often read by hand.

**ERA (Electronic Remittance Advice)** - Another name for the 835 file a payer sends with its payment.

**First-pass yield** - The share of claims paid on the first submission, with no rework.

**Medical coding** - Turning a visit into standard codes, with ICD-10 for why the patient came in and CPT or HCPCS for what was done. [CMS code sets fact sheet](https://www.cms.gov/files/document/mln900943-health-care-code-sets.pdf)

**Overturn rate** - The share of appealed denials that the payer reverses and pays.

**Payer** - The organization that pays the claim, usually an insurance company, Medicare or Medicaid.

**Prior authorization** - Approval a provider must get from the payer before giving certain services.

**Provider** - Anyone who delivers care and bills for it, such as a hospital, clinic, doctor or lab.

**Remittance** - The payer's statement of what it paid on each claim and why anything was cut. [CMS remittance advice guide](https://www.cms.gov/Outreach-and-Education/Medicare-Learning-Network-MLN/MLNProducts/Downloads/ICN905367TextOnly.pdf)

**Resubmission** - Sending a corrected claim after fixing what caused the denial.

**Revenue cycle** - The full process from registering a patient to collecting payment for their care.

**Timely filing limit** - The deadline a payer sets for submitting or appealing a claim. If the provider misses it, the payer can refuse to pay.

**Work queue** - The list of denials and other claim problems assigned to billing staff to resolve.

**Write-off** - Removing an unpaid balance from the books when the provider decides it cannot be collected.

## Appendix: Sources

[Experian Health, State of Claims 2026: Why denials remain an uphill climb](https://www.experian.com/blogs/healthcare/state-of-claims-2026/) - Survey of 204 healthcare staff, fielded August 5 to 23, 2026. Published November 6, 2026.

[HFMA, Navigating the rising tide of denials](https://www.hfma.org/revenue-cycle/denials-management/navigating-the-rising-tide-of-denials/) - Published August 7, 2024. Rework costs come from Premier. Loss figures come from Revenue Cycle Intelligence.

[Experian Health, New survey shows providers are confident but cautious about AI adoption](https://www.experian.com/blogs/healthcare/new-survey-shows-providers-are-confident-but-cautious-about-ai-adoption-in-healthcare/) - Survey of 200 healthcare decision makers, October 2025. Published December 3, 2025.

[Ensemble, RCM Outsourcing Guide](https://www.ensemblehp.com/blog/revenue-cycle-outsourcing-guide/) - Quotes Ardent Health's CEO calling the revenue cycle "its own black box" with no executive visibility into denials.

[XiFin, The Revenue Cycle Question Health System Leaders Are Actually Trying to Answer](https://www.xifin.com/resource/blog-post/the-revenue-cycle-question-health-system-leaders-are-actually-trying-to-answer/) - Outsourcing without transparency leaves leaders disconnected from payer trends. XiFin sells an alternative to outsourcing.

[Healthfuse, Unlock Hidden Revenue Leakage](https://healthfuse.com/featured/unlock-hidden-revenue-leakage/) - No single vendor sees the full portfolio, and vendor activity is hard to check against internal records.

[Ensemble, RCM Outsourcing Misconceptions](https://www.ensemblehp.com/blog/revenue-cycle-outsourcing-misconceptions/) - The average health system manages 15 to 30 revenue cycle vendors.

[AAFP, Family Practice Management (2012)](https://www.aafp.org/fpm/2012/0100/p14.pdf) - Advises practices to confirm full access to their data, in a standard format, from their billing company.
