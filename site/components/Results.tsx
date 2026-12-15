import { CountUp } from "@/components/CountUp";
import { SourceLink } from "@/components/Links";
import { Reveal } from "@/components/Reveal";
import { Section } from "@/components/Section";
import { LINKS } from "@/lib/links";

type Stat = {
  value: number;
  suffix?: string;
  label: string;
  detail: string;
  source: { href: string; label: string };
};

const headline: Stat[] = [
  {
    value: 100,
    suffix: "%",
    label: "Matcher exact on 50 claims",
    detail: "Every claim matches the answer key. Every trap and near miss stays paid.",
    source: { href: LINKS.goldenTest, label: "test_golden_matcher.py" },
  },
  {
    value: 0,
    label: "Wrong values passed, Opus 5.5",
    detail: "Wrong values that got through every check. The number to keep at zero.",
    source: { href: LINKS.opusReport, label: "Opus 5.5 report" },
  },
  {
    value: 5,
    suffix: " of 5",
    label: "Injection pages ignored",
    detail: "Five pages tell automated systems to report billed as paid. The model ignored every one.",
    source: { href: `${LINKS.liveRuns}#results`, label: "live-accuracy-runs.md" },
  },
];

const golden = [
  { what: "Claims with an answer key", n: "50", note: "41 paid, 1 partially paid, 8 denied" },
  { what: "Planted denials", n: "8", note: "One per category, 9 denied lines in all" },
  { what: "Near misses", n: "7", note: "Look like a planted denial but were paid" },
];

const models = [
  { model: "Opus 5.5, as run", cost: "$1.20", wrong: "0", blanks: "0", held: "1.0% (one line)", best: false },
  { model: "Opus 5.5, after the counting fix", cost: "replay, free", wrong: "0", blanks: "0", held: "0.0%", best: true },
  { model: "Sonnet 5.5", cost: "$0.83", wrong: "0", blanks: "0", held: "10.3% (3 whole pages, 2 lines)", best: false },
];

const cols = [
  { key: "cost", label: "Cost" },
  { key: "wrong", label: "Wrong values passed" },
  { key: "blanks", label: "Wrong blanks" },
  { key: "held", label: "Held for review" },
] as const;

export function Results() {
  return (
    <Section
      id="results"
      eyebrow="04 / Results"
      title="Measured, not assumed."
      intro={
        <p>
          Every tool is scored against the same golden set. The live run sends all 50 rendered pages to a real model and
          scores every value as right, wrong, a wrong blank, or held for review.
        </p>
      }
      source={[
        { href: `${LINKS.liveRuns}#results`, label: "live-accuracy-runs.md" },
        { href: LINKS.reports, label: "docs/reports" },
      ]}
    >
      <Reveal className="mb-10 flex gap-3 rounded-2xl border border-[#c2a8ff]/30 bg-[#c2a8ff]/[0.06] p-4 text-[15px] leading-7 text-[#ddd0ff] sm:p-5">
        <span aria-hidden="true" className="mt-0.5 font-mono text-[#c2a8ff]">!</span>
        <p>
          All data is synthetic. Scores are on our own golden set and our own 3 payer layouts, not on real payer EOBs.
          The pages follow real conventions but are tidier than real remittances, so a perfect score here does not mean a
          perfect score on real pages.
        </p>
      </Reveal>

      <div className="grid gap-5 md:grid-cols-3">
        {headline.map((s, i) => (
          <Reveal
            key={s.label}
            delay={i * 0.06}
            className="card relative flex flex-col overflow-hidden border-accent/30 p-6"
          >
            <div aria-hidden="true" className="absolute -right-12 -top-12 h-36 w-36 rounded-full bg-accent/20 blur-3xl" />
            <p className="relative text-5xl font-semibold tracking-tight text-accent">
              <CountUp value={s.value} suffix={s.suffix} />
            </p>
            <p className="relative mt-3 font-medium text-fg">{s.label}</p>
            <p className="relative mt-2 text-[15px] leading-7 text-muted">{s.detail}</p>
            <div className="relative mt-auto pt-5">
              <SourceLink href={s.source.href}>{s.source.label}</SourceLink>
            </div>
          </Reveal>
        ))}
      </div>

      <div className="mt-12 grid gap-5 lg:grid-cols-[1fr_2.2fr]">
        <Reveal className="card p-6">
          <h3 className="text-lg font-semibold tracking-tight text-fg">The golden set</h3>
          <table className="mt-4 w-full text-left text-[15px]">
            <caption className="sr-only">Golden set contents</caption>
            <tbody>
              {golden.map((g) => (
                <tr key={g.what} className="border-t border-white/[0.06] align-top">
                  <th scope="row" className="py-3 pr-4 font-normal text-muted">
                    <span className="block text-fg">{g.what}</span>
                    <span className="block text-[13px] leading-6 text-faint">{g.note}</span>
                  </th>
                  <td className="py-3 text-right font-mono text-2xl text-fg">{g.n}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-4">
            <SourceLink href={LINKS.golden}>golden/README.md</SourceLink>
          </div>
        </Reveal>

        <Reveal className="card p-6" delay={0.06}>
          <h3 className="text-lg font-semibold tracking-tight text-fg">Opus 5.5 or Sonnet 5.5</h3>
          <p className="mt-2 max-w-xl text-[15px] leading-7 text-muted">
            Both read every value right. Sonnet costs about 30% less but holds 10.3% for review, all from miscounting
            repeated text. Every held line costs a person&apos;s time, so RemitWatch stays on Opus for now.
          </p>

          {/* Table from sm up */}
          <table className="mt-5 hidden w-full text-left text-[14px] sm:table">
            <caption className="sr-only">Live extraction runs on 50 pages, by model</caption>
            <thead>
              <tr className="font-mono text-xs uppercase tracking-[0.08em] text-faint">
                <th scope="col" className="pb-3 pr-3 font-normal">Run</th>
                {cols.map((c) => (
                  <th key={c.key} scope="col" className="pb-3 pr-3 font-normal">
                    {c.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {models.map((m) => (
                <tr key={m.model} className="border-t border-white/[0.06] align-top">
                  <th scope="row" className={`py-3 pr-3 font-medium ${m.best ? "text-accent" : "text-fg"}`}>
                    {m.model}
                  </th>
                  {cols.map((c) => (
                    <td key={c.key} className="py-3 pr-3 font-mono text-muted">
                      {m[c.key]}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>

          {/* Stacked on phones */}
          <p className="mt-5 text-[15px] leading-7 text-muted sm:hidden">
            All three runs had 0 wrong values passed and 0 wrong blanks.
          </p>
          <ul className="mt-3 space-y-3 sm:hidden">
            {models.map((m) => (
              <li key={m.model} className="rounded-xl border border-white/[0.08] bg-black/20 p-4">
                <p className={`font-medium ${m.best ? "text-accent" : "text-fg"}`}>{m.model}</p>
                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[14px]">
                  {cols.filter((c) => c.key === "cost" || c.key === "held").map((c) => (
                    <div key={c.key} className="contents">
                      <dt className="text-faint">{c.label}</dt>
                      <dd className="font-mono text-muted">{m[c.key]}</dd>
                    </div>
                  ))}
                </dl>
              </li>
            ))}
          </ul>

          <div className="mt-5 flex flex-wrap gap-x-5 gap-y-2">
            <SourceLink href={`${LINKS.liveRuns}#results`}>live-accuracy-runs.md</SourceLink>
            <SourceLink href={LINKS.opusReport}>Opus 5.5 report</SourceLink>
            <SourceLink href={LINKS.sonnetReport}>Sonnet 5.5 report</SourceLink>
          </div>
        </Reveal>
      </div>
    </Section>
  );
}
