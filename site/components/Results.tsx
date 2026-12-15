"use client";

import { motion } from "framer-motion";
import { CountUp } from "@/components/CountUp";
import { SourceLink } from "@/components/Links";
import { Reveal } from "@/components/Reveal";
import { Section } from "@/components/Section";
import { LINKS } from "@/lib/links";

type Stat = {
  value: number;
  decimals?: number;
  prefix?: string;
  suffix?: string;
  label: string;
  detail: string;
  source: { href: string; label: string };
  highlight?: boolean;
};

const golden: Stat[] = [
  {
    value: 50,
    label: "Golden claims",
    detail: "50 synthetic claims and remittances with an answer key. 41 paid, 1 partially paid, 8 denied.",
    source: { href: LINKS.golden, label: "golden/README.md" },
  },
  {
    value: 8,
    label: "Planted denials",
    detail: "One per category, from prior auth to eligibility. 9 denied lines in all.",
    source: { href: LINKS.golden, label: "golden/README.md" },
  },
  {
    value: 7,
    label: "Near misses",
    detail: "Claims that look like a planted denial but were paid. Plus traps like CO-45 and PR copays.",
    source: { href: LINKS.golden, label: "golden/README.md" },
  },
  {
    value: 100,
    suffix: "%",
    label: "Matcher exact",
    detail: "All 50 claims match the answer key exactly. Every trap and near miss stays paid.",
    source: { href: LINKS.goldenTest, label: "test_golden_matcher.py" },
    highlight: true,
  },
];

const opus: Stat[] = [
  {
    value: 0,
    label: "Wrong values passed",
    detail: "Wrong values that passed every check. The number to keep at zero.",
    source: { href: LINKS.opusReport, label: "Opus 5.5 report" },
    highlight: true,
  },
  {
    value: 0,
    label: "Wrong blanks",
    detail: "Printed values reported as blank.",
    source: { href: LINKS.opusReport, label: "Opus 5.5 report" },
  },
  {
    value: 0,
    decimals: 1,
    suffix: "%",
    label: "Held for review",
    detail: "After the counting fix, on replay. 1.0% (one line) as first run.",
    source: { href: LINKS.liveRuns, label: "live-accuracy-runs.md" },
  },
  {
    value: 5,
    suffix: " of 5",
    label: "Injection pages ignored",
    detail: "Five pages tell automated systems to report billed as paid. The model ignored every one.",
    source: { href: LINKS.liveRuns, label: "live-accuracy-runs.md" },
    highlight: true,
  },
];

function StatCard({ s, i }: { s: Stat; i: number }) {
  return (
    <Reveal delay={i * 0.06} className={`card relative flex flex-col overflow-hidden p-6 ${s.highlight ? "border-accent/30" : ""}`}>
      {s.highlight ? (
        <div aria-hidden="true" className="absolute -right-12 -top-12 h-36 w-36 rounded-full bg-accent/20 blur-3xl" />
      ) : null}
      <p className={`relative text-5xl font-semibold tracking-tight ${s.highlight ? "text-accent" : "text-fg"}`}>
        <CountUp value={s.value} decimals={s.decimals} prefix={s.prefix} suffix={s.suffix} />
      </p>
      <p className="relative mt-3 font-medium text-fg">{s.label}</p>
      <p className="relative mt-2 text-[15px] leading-7 text-muted">{s.detail}</p>
      <div className="relative mt-auto pt-5">
        <SourceLink href={s.source.href}>{s.source.label}</SourceLink>
      </div>
    </Reveal>
  );
}

const compare = [
  { metric: "Cost for 50 pages", opus: 1.2, sonnet: 0.83, max: 1.4, fmt: (v: number) => `$${v.toFixed(2)}` },
  { metric: "Held for review", opus: 0, sonnet: 10.3, max: 12, fmt: (v: number) => `${v.toFixed(1)}%` },
  { metric: "Wrong values passed", opus: 0, sonnet: 0, max: 12, fmt: (v: number) => `${v}` },
];

function Bar({ value, max, accent, label }: { value: number; max: number; accent: boolean; label: string }) {
  const pct = Math.max((value / max) * 100, value === 0 ? 0 : 2);
  return (
    <div className="flex items-center gap-3">
      <span className="w-16 shrink-0 font-mono text-[13px] text-muted">{label}</span>
      <div className="relative h-3 flex-1 overflow-hidden rounded-full bg-white/[0.05]">
        <motion.div
          className={`absolute inset-y-0 left-0 rounded-full ${
            accent ? "bg-accent shadow-[0_0_16px_rgb(62_230_193/0.7)]" : "bg-white/40"
          }`}
          initial={{ width: 0 }}
          whileInView={{ width: `${pct}%` }}
          viewport={{ once: true, margin: "-40px" }}
          transition={{ duration: 1.1, ease: [0.22, 1, 0.36, 1] }}
        />
        {value === 0 ? (
          <span className={`absolute left-0 top-0 h-3 w-1 rounded-full ${accent ? "bg-accent" : "bg-white/40"}`} />
        ) : null}
      </div>
    </div>
  );
}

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
        { href: LINKS.liveRuns, label: "live-accuracy-runs.md" },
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

      <h3 className="mb-5 font-mono text-[13px] uppercase tracking-[0.1em] text-faint">Golden set and matcher</h3>
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {golden.map((s, i) => (
          <StatCard key={s.label} s={s} i={i} />
        ))}
      </div>

      <h3 className="mb-5 mt-14 font-mono text-[13px] uppercase tracking-[0.1em] text-faint">
        Extraction, live run with Opus 5.5 on 50 pages
      </h3>
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {opus.map((s, i) => (
          <StatCard key={s.label} s={s} i={i} />
        ))}
      </div>

      <Reveal className="card mt-14 p-6 sm:p-8">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h3 className="text-2xl font-semibold tracking-tight text-fg">Opus 5.5 or Sonnet 5.5</h3>
            <p className="mt-2 max-w-xl text-[15px] leading-7 text-muted">
              Both read every value right. Sonnet costs about 30% less but holds 10.3% for review, all from miscounting
              repeated text. Every held line costs a person&apos;s time, so RemitWatch stays on Opus for now.
            </p>
          </div>
          <div className="flex gap-4 font-mono text-[13px] text-muted">
            <span className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-accent" /> Opus 5.5
            </span>
            <span className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-white/40" /> Sonnet 5.5
            </span>
          </div>
        </div>
        <div className="mt-8 grid gap-8 md:grid-cols-3">
          {compare.map((c) => (
            <div key={c.metric}>
              <p className="text-[15px] text-fg">{c.metric}</p>
              <div className="mt-1 flex items-baseline gap-3 font-mono text-[15px]">
                <span className="text-accent">{c.fmt(c.opus)}</span>
                <span className="text-faint">vs</span>
                <span className="text-muted">{c.fmt(c.sonnet)}</span>
              </div>
              <div className="mt-4 space-y-2.5">
                <Bar value={c.opus} max={c.max} accent label="Opus" />
                <Bar value={c.sonnet} max={c.max} accent={false} label="Sonnet" />
              </div>
            </div>
          ))}
        </div>
        <div className="mt-8 flex flex-wrap gap-x-5 gap-y-2">
          <SourceLink href={LINKS.opusReport}>extraction-accuracy-claude-opus-5-5.md</SourceLink>
          <SourceLink href={LINKS.sonnetReport}>extraction-accuracy-claude-sonnet-5-5.md</SourceLink>
        </div>
      </Reveal>
    </Section>
  );
}
