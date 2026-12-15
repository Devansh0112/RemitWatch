"use client";

import { motion, useInView } from "framer-motion";
import { useRef } from "react";
import { Section } from "@/components/Section";
import { LINKS } from "@/lib/links";

type Step = { n: string; title: string; body: React.ReactNode; tag: string; visual: React.ReactNode };

const steps: Step[] = [
  {
    n: "01",
    title: "EOB page",
    tag: "input",
    body: "An EOB, or explanation of benefits, is a remittance printed as a page. Its text is stored unchanged, and code puts a label on every line.",
    visual: (
      <div className="space-y-1 font-mono text-xs leading-5 text-white/70">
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
      <div className="font-mono text-xs leading-5 text-white/70">
        <div>{"{ value \"97\","}</div>
        <div className="pl-2">{"quote \"97\", line \"L10\" }"}</div>
      </div>
    ),
  },
  {
    n: "03",
    title: "Code proves every value",
    tag: "proof check",
    body: "Code finds each quote on its line and records its span, the exact start and end character of the value on the page. Then it checks codes, line balance and claim totals.",
    visual: (
      <div className="font-mono text-xs leading-5 text-white/70">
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
      <div className="font-mono text-xs leading-5 text-white/70">
        <div>CO + reason 97</div>
        <div>
          is a denial. <span className="text-accent">bundling</span>
        </div>
      </div>
    ),
  },
];

const outcomes = [
  { title: "Denial with category and remarks", body: "The reason code, its category and the remark codes that explain it." },
  { title: "Appeal deadline", body: "The remittance date plus the payer's appeal window." },
];

const REVIEW = {
  title: "Human review",
  body: "A line that fails a check goes to a person on its own, and the other lines go on. The whole remittance goes to review if its lines do not add up to the claim totals, or if the payer or a header value cannot be proven.",
};

// Travelling dot. It runs three times once the connector scrolls into view, then rests.
function Connector({ vertical = false, dashed = false }: { vertical?: boolean; dashed?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { once: true, margin: "-80px" });
  const line = dashed
    ? vertical
      ? "border-l border-dashed border-white/25"
      : "border-t border-dashed border-white/25"
    : vertical
      ? "w-px bg-gradient-to-b from-white/5 via-accent/40 to-white/5"
      : "h-px bg-gradient-to-r from-white/5 via-accent/40 to-white/5";
  return vertical ? (
    <div ref={ref} aria-hidden="true" className={`relative mx-auto h-10 ${line}`}>
      {!dashed && inView ? (
        <span className="anim-travel-y absolute left-1/2 h-2 w-2 -translate-x-1/2 rounded-full bg-accent shadow-[0_0_12px_3px_rgb(62_230_193/0.7)]" />
      ) : null}
    </div>
  ) : (
    <div ref={ref} aria-hidden="true" className={`relative my-auto w-full ${line}`}>
      {!dashed && inView ? (
        <span className="anim-travel-x absolute top-1/2 h-2 w-2 -translate-y-1/2 rounded-full bg-accent shadow-[0_0_12px_3px_rgb(62_230_193/0.7)]" />
      ) : null}
    </div>
  );
}

const ease = [0.22, 1, 0.36, 1] as const;

function StepCard({ step, i }: { step: Step; i: number }) {
  return (
    <motion.div
      role="listitem"
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.6, delay: i * 0.12, ease }}
      className="card group relative flex flex-col p-5 transition-colors hover:border-accent/40"
    >
      <div className="flex items-center justify-between">
        <span className="font-mono text-[13px] text-faint">{step.n}</span>
        <span className="rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 font-mono text-xs uppercase tracking-wider text-accent">
          {step.tag}
        </span>
      </div>
      <h3 className="mt-4 text-lg font-semibold tracking-tight text-fg">{step.title}</h3>
      <p className="mt-2 text-[15px] leading-7 text-muted">{step.body}</p>
      <div className="mt-auto pt-5">
        <div className="rounded-lg border border-white/[0.06] bg-black/30 p-3">{step.visual}</div>
      </div>
    </motion.div>
  );
}

function ReviewCard({ delay = 0.4, label = true }: { delay?: number; label?: boolean }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.5, delay, ease }}
      className="rounded-2xl border border-dashed border-white/25 bg-white/[0.02] p-5"
    >
      {label ? <p className="mb-2 font-mono text-xs uppercase tracking-[0.1em] text-faint">Fails a check</p> : null}
      <p className="font-semibold text-fg">{REVIEW.title}</p>
      <p className="mt-1.5 text-[15px] leading-7 text-muted">{REVIEW.body}</p>
    </motion.div>
  );
}

function OutcomeCards({ delay = 0.5 }: { delay?: number }) {
  return (
    <ul className="grid gap-4">
      {outcomes.map((o, i) => (
        <motion.li
          key={o.title}
          initial={{ opacity: 0, y: 12 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: "-60px" }}
          transition={{ duration: 0.5, delay: delay + i * 0.1, ease }}
          className="rounded-2xl border border-accent/30 bg-accent/[0.06] p-5 shadow-[0_0_40px_-20px_rgb(62_230_193/0.6)]"
        >
          <p className="font-semibold text-fg">{o.title}</p>
          <p className="mt-1.5 text-[15px] leading-7 text-muted">{o.body}</p>
        </motion.li>
      ))}
    </ul>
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
        { href: `${LINKS.extraction}#what-sends-what-to-review`, label: "extraction-service.md" },
        { href: LINKS.matcher, label: "denial-matcher.md" },
      ]}
    >
      <figure>
        <figcaption className="sr-only">
          Pipeline in four steps. An EOB page goes to the model, which quotes text and names its line. Code finds each
          quote, records its span and checks codes, line balance and claim totals. A line that fails a check branches
          off to human review on its own. The whole remittance goes to review if its lines do not add up to the claim
          totals, or if the payer or a header value cannot be proven. The lines that pass go to a deterministic matcher with no LLM. The matcher gives each denial with its
          category and remarks, and the appeal deadline.
        </figcaption>

        {/* Desktop. Horizontal flow, with the review branch under step 03 and the results under step 04. */}
        <div className="hidden lg:block">
          <div role="list" className="grid grid-cols-[1fr_28px_1fr_28px_1fr_28px_1fr] items-stretch">
            {steps.map((s, i) => (
              <div key={s.n} className="contents">
                <StepCard step={s} i={i} />
                {i < steps.length - 1 ? <Connector /> : null}
              </div>
            ))}
          </div>
          <div className="grid grid-cols-[1fr_28px_1fr_28px_1fr_28px_1fr] items-start">
            <div className="col-start-5">
              <Connector vertical dashed />
              <ReviewCard />
            </div>
            <div className="col-start-7">
              <Connector vertical />
              <OutcomeCards />
            </div>
          </div>
        </div>

        {/* Mobile and tablet. Vertical flow, with the review branch stepping off to the side after step 03. */}
        <div className="lg:hidden">
          <div role="list" className="grid">
            {steps.map((s, i) => (
              <div key={s.n}>
                <StepCard step={s} i={i} />
                <Connector vertical />
              </div>
            ))}
          </div>
          <OutcomeCards delay={0.1} />
          <p className="mb-3 mt-8 font-mono text-xs uppercase tracking-[0.1em] text-faint">When a check fails at step 03</p>
          <ReviewCard delay={0.1} label={false} />
        </div>
      </figure>
    </Section>
  );
}
