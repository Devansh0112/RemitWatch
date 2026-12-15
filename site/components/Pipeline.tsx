"use client";

import { motion } from "framer-motion";
import { Section } from "@/components/Section";
import { LINKS } from "@/lib/links";

type Step = { n: string; title: string; body: string; tag: string; visual: React.ReactNode };

const steps: Step[] = [
  {
    n: "01",
    title: "EOB page",
    tag: "input",
    body: "Remittance text arrives and is stored unchanged. Code puts a label on every line.",
    visual: (
      <div className="space-y-1 font-mono text-[10px] leading-4 text-white/50">
        <div><span className="text-accent/80">L01</span> Acme Health Plan</div>
        <div><span className="text-accent/80">L04</span> Claim CLM-0019</div>
        <div><span className="text-accent/80">L10</span> 99213 $150.00 CO 97</div>
      </div>
    ),
  },
  {
    n: "02",
    title: "Model quotes text",
    tag: "LLM reads",
    body: "The model copies the text it read and names its line. It never counts characters.",
    visual: (
      <div className="font-mono text-[10px] leading-4 text-white/50">
        <div>{"{ value \"97\","}</div>
        <div className="pl-2">{"quote \"97\", line \"L10\" }"}</div>
      </div>
    ),
  },
  {
    n: "03",
    title: "Code proves every value",
    tag: "span check",
    body: "Code finds each quote on its line and records the span. Then it checks codes, line balance and claim totals.",
    visual: (
      <div className="font-mono text-[10px] leading-4 text-white/50">
        <div>
          <span className="rounded bg-accent/25 px-1 text-[#c9fff1]">97</span> at 411 to 413
        </div>
        <div className="text-accent">150.00 = 0.00 + 150.00</div>
      </div>
    ),
  },
  {
    n: "04",
    title: "Deterministic matcher",
    tag: "no LLM",
    body: "Fixed rules and versioned lookup tables. It never sees a span or the page. Same input, same answer.",
    visual: (
      <div className="font-mono text-[10px] leading-4 text-white/50">
        <div>CO + reason 97</div>
        <div>
          is a denial. <span className="text-accent">bundling</span>
        </div>
      </div>
    ),
  },
];

const outcomes = [
  { title: "Denial", body: "Reason code, category and the remarks that explain it." },
  { title: "Appeal deadline", body: "Remittance date plus the payer's appeal window." },
  { title: "Human review", body: "Anything unproven goes to a person, one line at a time." },
];

function Connector({ vertical = false }: { vertical?: boolean }) {
  return vertical ? (
    <div aria-hidden="true" className="relative mx-auto h-10 w-px bg-gradient-to-b from-white/5 via-accent/40 to-white/5">
      <span className="anim-travel-y absolute left-1/2 h-2 w-2 -translate-x-1/2 rounded-full bg-accent shadow-[0_0_12px_3px_rgb(62_230_193/0.7)]" />
    </div>
  ) : (
    <div aria-hidden="true" className="relative my-auto h-px w-full bg-gradient-to-r from-white/5 via-accent/40 to-white/5">
      <span className="anim-travel-x absolute top-1/2 h-2 w-2 -translate-y-1/2 rounded-full bg-accent shadow-[0_0_12px_3px_rgb(62_230_193/0.7)]" />
    </div>
  );
}

function StepCard({ step, i }: { step: Step; i: number }) {
  return (
    <motion.div
      role="listitem"
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.6, delay: i * 0.12, ease: [0.22, 1, 0.36, 1] }}
      className="card group relative flex flex-col p-5 transition-colors hover:border-accent/40"
    >
      <div className="flex items-center justify-between">
        <span className="font-mono text-xs text-faint">{step.n}</span>
        <span className="rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-accent">
          {step.tag}
        </span>
      </div>
      <h3 className="mt-4 text-lg font-semibold tracking-tight text-fg">{step.title}</h3>
      <p className="mt-2 text-sm leading-relaxed text-muted">{step.body}</p>
      <div className="mt-auto pt-5">
        <div className="rounded-lg border border-white/[0.06] bg-black/30 p-3">{step.visual}</div>
      </div>
    </motion.div>
  );
}

export function Pipeline() {
  return (
    <Section
      id="how"
      eyebrow="02 / How it works"
      title={
        <>
          The model only reads. <span className="accent-text">Code decides.</span>
        </>
      }
      intro={
        <p>
          Every payer lays out its remittance differently, so a model reads the page. But the trust rests on checks in
          code, not on the model being right.
        </p>
      }
      source={[
        { href: LINKS.extraction, label: "extraction-service.md" },
        { href: LINKS.matcher, label: "denial-matcher.md" },
      ]}
    >
      <figure>
        <figcaption className="sr-only">
          Pipeline. An EOB page goes to the model, which quotes text and names its line. Code finds each quote, records
          its span and checks codes, balance and totals. A deterministic matcher with no LLM reads the plain values. The
          result is a denial with its category, an appeal deadline, or a line sent to human review.
        </figcaption>

        {/* Desktop: horizontal flow */}
        <div role="list" className="hidden items-stretch lg:grid lg:grid-cols-[1fr_28px_1fr_28px_1fr_28px_1fr]">
          {steps.map((s, i) => (
            <div key={s.n} className="contents">
              <StepCard step={s} i={i} />
              {i < steps.length - 1 ? <Connector /> : null}
            </div>
          ))}
        </div>

        {/* Mobile and tablet: vertical flow */}
        <div role="list" className="grid gap-0 lg:hidden">
          {steps.map((s, i) => (
            <div key={s.n}>
              <StepCard step={s} i={i} />
              <Connector vertical />
            </div>
          ))}
        </div>

        <div className="relative mt-0 lg:mt-6">
          <div aria-hidden="true" className="mx-auto hidden h-10 w-px bg-gradient-to-b from-accent/50 to-white/5 lg:block" />
          <ul className="grid gap-4 sm:grid-cols-3">
            {outcomes.map((o, i) => (
              <motion.li
                key={o.title}
                initial={{ opacity: 0, scale: 0.96 }}
                whileInView={{ opacity: 1, scale: 1 }}
                viewport={{ once: true, margin: "-60px" }}
                transition={{ duration: 0.5, delay: 0.5 + i * 0.1 }}
                className={`rounded-2xl border p-5 ${
                  o.title === "Human review"
                    ? "border-dashed border-white/20 bg-white/[0.02]"
                    : "border-accent/30 bg-accent/[0.06] shadow-[0_0_40px_-20px_rgb(62_230_193/0.6)]"
                }`}
              >
                <p className="font-semibold text-fg">{o.title}</p>
                <p className="mt-1.5 text-sm leading-relaxed text-muted">{o.body}</p>
              </motion.li>
            ))}
          </ul>
        </div>
      </figure>
    </Section>
  );
}
