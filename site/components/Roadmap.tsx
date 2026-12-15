import { SourceLink } from "@/components/Links";
import { Reveal } from "@/components/Reveal";
import { Section } from "@/components/Section";
import { LINKS } from "@/lib/links";

const built = [
  {
    date: "Dec 10",
    title: "Golden dataset",
    body: "Seeded synthetic claims, planted denials and traps, with an answer key.",
    href: `${LINKS.log}#2026-12-10-golden-dataset`,
    doc: "LOG.md",
  },
  {
    date: "Dec 13",
    title: "Golden set to 50 claims",
    body: "Near misses added. Payer and remit date on every remittance.",
    href: `${LINKS.log}#2026-12-13-golden-set-to-50-claims`,
    doc: "LOG.md",
  },
  {
    date: "Dec 14",
    title: "Remittance schema",
    body: "Plain models, proof on every value, lookup tables, per line review.",
    href: `${LINKS.log}#2026-12-14-remittance-schema`,
    doc: "LOG.md",
  },
  {
    date: "Dec 15",
    title: "Extraction service",
    body: "Three payer layouts, proof checks, live runs on Opus and Sonnet.",
    href: `${LINKS.log}#2026-12-15-extraction-service`,
    doc: "LOG.md",
  },
  {
    date: "Dec 15",
    title: "Denial matcher",
    body: "Fixed rules, no LLM, graded exactly on all 50 golden claims.",
    href: LINKS.goldenTest,
    doc: "test_golden_matcher.py",
  },
];

const next: { title: string; body: string; href?: string; lead?: boolean }[] = [
  {
    title: "Grade AI denial tools against the matcher",
    body: "The matcher is the referee, so its answer is what each tool is checked against.",
    href: `${LINKS.matcher}#objective`,
    lead: true,
  },
  {
    title: "835 adapter",
    body: "The 835 is the standard electronic remittance file. Most remittances arrive that way, so this is the main path once the EOB path works.",
  },
  { title: "Several claims per remittance", body: "Split long remittances between claims. The totals check then catches a line read under the wrong claim." },
  { title: "Line matching against the claim", body: "By line ID, or by procedure, date and amount, instead of by position." },
  { title: "A claim's full remittance history", body: "Track reversals and corrected payments after a resubmission." },
  { title: "Codes that are never denials", body: "Mark codes like CO-253 and OA-23 in the table so the rule leaves them out." },
  { title: "Layouts from real remittances", body: "Make the score less optimistic. Then PDFs and scans." },
];

const vision = [
  { title: "See everything", body: "Every denial, what each tool did and the outcome, in one place." },
  { title: "Compare tools", body: "See which tool or team resolves each type of denial best." },
  { title: "Act from one place", body: "Start an appeal or a resubmission in any connected tool." },
  { title: "Test before adopting", body: "Replay past denials on a new tool and see how often it picked the fix that got paid." },
];

export function Roadmap() {
  return (
    <Section
      id="roadmap"
      eyebrow="07 / Roadmap"
      title="Built in a week. Long road ahead."
      intro={<p>From the build log and the future work listed at the end of each design doc.</p>}
      source={[
        { href: LINKS.log, label: "LOG.md" },
        { href: `${LINKS.schema}#future-work`, label: "schema future work" },
        { href: `${LINKS.extraction}#future-work`, label: "extraction future work" },
        { href: `${LINKS.matcher}#future-work`, label: "matcher future work" },
        { href: LINKS.problemVision, label: "long term vision" },
      ]}
    >
      <div className="grid gap-10 lg:grid-cols-[1fr_1.4fr]">
        <div>
          <h3 className="font-mono text-[13px] uppercase tracking-[0.1em] text-faint">Built, December 2026</h3>
          <ol className="relative mt-6 space-y-6 border-l border-white/10 pl-6">
            {built.map((b, i) => (
              <Reveal as="li" key={b.title} delay={i * 0.06} className="relative">
                <span
                  aria-hidden="true"
                  className="absolute -left-[29px] top-1.5 h-2.5 w-2.5 rounded-full bg-accent shadow-[0_0_12px_rgb(62_230_193/0.8)]"
                />
                <p className="font-mono text-[13px] text-accent">{b.date}</p>
                <p className="mt-1 font-medium text-fg">{b.title}</p>
                <p className="mt-1 text-[15px] leading-7 text-muted">{b.body}</p>
                <div className="mt-1.5">
                  <SourceLink href={b.href}>{b.doc}</SourceLink>
                </div>
              </Reveal>
            ))}
          </ol>
        </div>
        <div>
          <h3 className="font-mono text-[13px] uppercase tracking-[0.1em] text-faint">Next</h3>
          <ul className="mt-6 grid gap-0 sm:grid-cols-2 sm:gap-4">
            {next.map((n, i) => (
              <Reveal
                as="li"
                key={n.title}
                delay={(i % 2) * 0.06}
                className={
                  n.lead
                    ? "card mb-4 border-accent/30 p-5 sm:col-span-2 sm:mb-0"
                    : "border-t border-white/[0.08] py-4 sm:card sm:border-white/[0.08] sm:p-5"
                }
              >
                {n.lead ? <p className="font-mono text-xs uppercase tracking-[0.1em] text-accent">Next phase</p> : null}
                <p className={`font-medium text-fg ${n.lead ? "mt-2" : ""}`}>{n.title}</p>
                <p className="mt-1.5 text-[15px] leading-7 text-muted">{n.body}</p>
                {n.href ? (
                  <div className="mt-3">
                    <SourceLink href={n.href}>denial-matcher.md</SourceLink>
                  </div>
                ) : null}
              </Reveal>
            ))}
          </ul>
        </div>
      </div>

      <Reveal className="card relative mt-14 overflow-hidden p-6 sm:p-8">
        <div aria-hidden="true" className="absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgb(62_230_193/0.12),transparent_60%)]" />
        <h3 className="relative text-2xl font-semibold tracking-tight text-fg">The long term vision</h3>
        <p className="relative mt-2 max-w-2xl text-[15px] leading-7 text-muted">
          One neutral workbench where a billing team can see, compare and audit every denial tool it uses. No vendor will
          grade itself against its competitors.
        </p>
        <ol className="relative mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {vision.map((v, i) => (
            <li key={v.title} className="rounded-xl border border-white/[0.08] bg-black/20 p-4">
              <p className="font-mono text-[13px] text-accent">Level {i + 1}</p>
              <p className="mt-2 font-medium text-fg">{v.title}</p>
              <p className="mt-1.5 text-[15px] leading-7 text-muted">{v.body}</p>
            </li>
          ))}
        </ol>
        <div className="relative mt-6">
          <SourceLink href={LINKS.problemVision}>problem-and-solutions.md, long term vision</SourceLink>
        </div>
      </Reveal>
    </Section>
  );
}
