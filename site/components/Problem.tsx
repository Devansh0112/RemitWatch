import { CountUp } from "@/components/CountUp";
import { DenialRateChart } from "@/components/DenialRateChart";
import { ExtLink, ProblemButton } from "@/components/Links";
import { Reveal } from "@/components/Reveal";
import { Section } from "@/components/Section";
import { LINKS } from "@/lib/links";

const HFMA = "https://www.hfma.org/revenue-cycle/denials-management/navigating-the-rising-tide-of-denials/";
const EXPERIAN_AI =
  "https://www.experian.com/blogs/healthcare/new-survey-shows-providers-are-confident-but-cautious-about-ai-adoption-in-healthcare/";
const EXPERIAN_CLAIMS = "https://www.experian.com/blogs/healthcare/state-of-claims-2026/";

function Cite({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <ExtLink href={href} className="font-mono text-xs text-faint underline decoration-white/15 underline-offset-4 hover:text-accent">
      {children}
    </ExtLink>
  );
}

const gaps = [
  "No one independently checks whether automated actions are correct.",
  "Decisions are hard to trace back to a rule and to the remittance line that triggered them.",
  "Each tool works inside one vendor's system, so there is no single view.",
];

export function Problem() {
  return (
    <Section
      id="problem"
      eyebrow="01 / The problem"
      title="Denials pile up. AI agents promise to work them. Providers don't trust the results."
      intro={
        <p>
          A payer can refuse to pay all or part of a claim. That is a denial, and it always comes with a reason code, a
          short standard code that says why. A billing specialist then works each denial by hand. Denials arrive faster
          than teams can clear them, so some sit until the filing deadline passes and the money is lost.
        </p>
      }
      source={[{ href: LINKS.problem, label: "docs/problem-and-solutions.md" }]}
    >
      <div className="grid gap-5 lg:grid-cols-5">
        <div className="grid gap-5 sm:grid-cols-2 lg:col-span-3">
          <Reveal className="card p-6">
            <p className="text-[15px] text-muted">Average cost to rework one denial</p>
            <p className="mt-3 text-4xl font-semibold tracking-tight text-fg sm:text-5xl">
              <CountUp value={47.77} decimals={2} prefix="$" />
            </p>
            <p className="mt-2 text-[15px] text-muted">for Medicare Advantage, and $63.76 for commercial plans</p>
            <div className="mt-4">
              <Cite href={HFMA}>HFMA 2024</Cite>
            </div>
          </Reveal>
          <Reveal className="card p-6" delay={0.08}>
            <p className="text-[15px] text-muted">Spent reworking denials in the US</p>
            <p className="mt-3 text-4xl font-semibold tracking-tight text-fg sm:text-5xl">
              <CountUp value={20} prefix="$" suffix="B" />
            </p>
            <p className="mt-2 text-[15px] text-muted">nearly this much every year</p>
            <div className="mt-4">
              <Cite href={HFMA}>HFMA 2024</Cite>
            </div>
          </Reveal>
          <Reveal className="card relative overflow-hidden p-6" delay={0.12}>
            <div className="absolute -right-10 -top-10 h-32 w-32 rounded-full bg-accent/15 blur-3xl" aria-hidden="true" />
            <p className="text-[15px] text-muted">Would trust AI to make critical decisions on its own</p>
            <p className="mt-3 text-4xl font-semibold tracking-tight text-accent sm:text-5xl">
              <CountUp value={5} suffix="%" />
            </p>
            <p className="mt-2 text-[15px] text-muted">of 200 healthcare decision makers surveyed</p>
            <div className="mt-4">
              <Cite href={EXPERIAN_AI}>Experian Health 2025</Cite>
            </div>
          </Reveal>
          <Reveal className="card p-6" delay={0.16}>
            <p className="text-[15px] text-muted">Find it hard to trust AI&apos;s results</p>
            <p className="mt-3 text-4xl font-semibold tracking-tight text-fg sm:text-5xl">
              <CountUp value={41} suffix="%" />
            </p>
            <p className="mt-2 text-[15px] text-muted">of 200 healthcare decision makers surveyed</p>
            <div className="mt-4">
              <Cite href={EXPERIAN_AI}>Experian Health 2025</Cite>
            </div>
          </Reveal>
        </div>
        <Reveal className="lg:col-span-2" delay={0.1}>
          <DenialRateChart />
          <div className="mt-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <span className="text-[13px] text-faint">Survey of 204 healthcare staff</span>
            <Cite href={EXPERIAN_CLAIMS}>Experian Health, State of Claims 2026</Cite>
          </div>
        </Reveal>
      </div>

      <Reveal className="mt-16 grid gap-10 lg:grid-cols-2" delay={0.05}>
        <div>
          <h3 className="text-2xl font-semibold tracking-tight text-fg">Why the trust gap exists</h3>
          <p className="mt-4 leading-7 text-muted">
            AI agents now read the payer&apos;s response, pick a fix and resubmit the claim on their own. They return
            clean, confident output. But nothing shows where a value came from, and independent proof of accuracy is
            still limited.
          </p>
        </div>
        <ul className="space-y-3">
          {gaps.map((g) => (
            <li key={g} className="card flex gap-3 p-4 text-[15px] leading-7 text-muted">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true" />
              <span>{g}</span>
            </li>
          ))}
        </ul>
      </Reveal>

      <Reveal className="mt-14 flex flex-col items-start gap-4 sm:flex-row sm:items-center" delay={0.05}>
        <ProblemButton size="lg" label="Read the full problem statement" />
        <span className="text-[15px] text-faint">Market, existing tools, sources and the long term vision.</span>
      </Reveal>
    </Section>
  );
}
