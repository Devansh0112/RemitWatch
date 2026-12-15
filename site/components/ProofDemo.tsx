"use client";

import { AnimatePresence, motion, useInView, useReducedMotion } from "framer-motion";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { Section } from "@/components/Section";
import { EOB_SHA256, EOB_TEXT, PROVEN_FIELDS, type ProvenField } from "@/lib/clm0019";
import { LINKS } from "@/lib/links";

const BLANK_KEY = "allowed_amount";
const BLANK_START = EOB_TEXT.indexOf("—");

const NOTES: Record<string, string> = {
  claim_id: "Read from the Claim row. It ties this remittance to the claim the provider sent.",
  payer_id: "The model quotes the name as printed. The payer table, not the model, turns it into PAYER-ACME.",
  remit_date: "Printed as 06/16/2025 and stored as 2025-06-16. Code checks that both say the same date.",
  payer_claim_control_number: "The payer's own number for this claim, quoted exactly as printed.",
  cpt: "The CPT code, the standard code for what was done. 99213 is the office visit.",
  billed_amount: "$150.00 on the page and 150.00 in the data agree. A value that disagrees with its quote gets no span.",
  paid_amount: "The payer paid nothing on this line.",
  group_code: "CO is the group code for a contractual obligation. CO with any reason code other than 45 is a denial.",
  carc: "Reason code 97 means paid as part of another service. It is matched as a whole token, so 97 never matches inside another number.",
  amount: "The line balances. 150.00 billed equals 0.00 paid plus 150.00 in adjustments.",
  rarc: "M80 is a remark code. It says the service is not covered when done with another the same day. It sits on the line, as in the X12 code standard.",
  [BLANK_KEY]: "This layout prints a blank here. It is stored as blank, never as zero. A blank has no text, so it has no span.",
};

const ORDER = [
  "claim_id",
  "payer_id",
  "remit_date",
  "payer_claim_control_number",
  "cpt",
  "billed_amount",
  BLANK_KEY,
  "paid_amount",
  "group_code",
  "carc",
  "amount",
  "rarc",
];

const byKey = Object.fromEntries(PROVEN_FIELDS.map((f) => [f.key, f])) as Record<string, ProvenField>;

type Segment = { text: string; key?: string; blank?: boolean };

function buildSegments(): Segment[] {
  const marks = [
    ...PROVEN_FIELDS.map((f) => ({ start: f.start, end: f.end, key: f.key, blank: false })),
    { start: BLANK_START, end: BLANK_START + 1, key: BLANK_KEY, blank: true },
  ].sort((a, b) => a.start - b.start);
  const out: Segment[] = [];
  let cursor = 0;
  for (const m of marks) {
    if (m.start > cursor) out.push({ text: EOB_TEXT.slice(cursor, m.start) });
    out.push({ text: EOB_TEXT.slice(m.start, m.end), key: m.key, blank: m.blank });
    cursor = m.end;
  }
  out.push({ text: EOB_TEXT.slice(cursor) });
  return out;
}

export function ProofDemo() {
  const segments = useMemo(buildSegments, []);
  const [active, setActive] = useState<string>("carc");
  const [touched, setTouched] = useState(false);
  const [wide, setWide] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { margin: "-120px" });
  const reduce = useReducedMotion();

  // Auto advance only on wider screens. On a phone the demo waits for a tap.
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 768px)");
    const update = () => setWide(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (touched || reduce || !inView || !wide) return;
    const id = window.setInterval(() => {
      setActive((cur) => ORDER[(ORDER.indexOf(cur) + 1) % ORDER.length]);
    }, 2400);
    return () => window.clearInterval(id);
  }, [touched, reduce, inView, wide]);

  const preRef = useRef<HTMLPreElement>(null);
  useEffect(() => {
    const pre = preRef.current;
    if (!touched && !wide) return;
    const el = pre?.querySelector<HTMLElement>("[data-active='true']");
    if (!pre || !el || pre.scrollWidth <= pre.clientWidth) return;
    const left = el.offsetLeft;
    const right = left + el.offsetWidth;
    if (left < pre.scrollLeft + 16 || right > pre.scrollLeft + pre.clientWidth - 16) {
      pre.scrollTo({ left: Math.max(0, left - pre.clientWidth / 2 + el.offsetWidth / 2), behavior: reduce ? "auto" : "smooth" });
    }
  }, [active, reduce, touched, wide]);

  const pick = (key: string) => {
    setTouched(true);
    setActive(key);
  };

  const field = byKey[active];
  const isBlank = active === BLANK_KEY;

  return (
    <Section
      id="proof"
      eyebrow="03 / Proof on every value"
      title={
        <>
          Pick any value. <span className="accent-text">See where it came from.</span>
        </>
      }
      intro={
        <p>
          This is claim CLM-0019 from the synthetic golden set. An office visit was bundled into a joint injection paid
          on another claim, so the payer denied it with group code CO and reason code 97 (written CO-97), plus remark code M80. CO-97 is a contractual
          adjustment for a bundled service, one the payer says is already paid as part of another. Next to the page is
          the saved output of the live Opus 5.5 run. Each value lights up the exact characters it was read from.
        </p>
      }
      source={[
        { href: LINKS.eob19, label: "data/eobs/CLM-0019.txt" },
        { href: LINKS.run19, label: "runs/claude-opus-5-5/CLM-0019.json" },
        { href: LINKS.schema + "#how-proof-is-attached-to-extracted-values", label: "remittance-schema.md" },
      ]}
    >
      <div ref={ref} className="relative">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 -top-10 bottom-0 rounded-[3rem] bg-[radial-gradient(ellipse_at_center,rgb(62_230_193/0.12),transparent_65%)]"
        />
        <div className="relative grid gap-5 lg:grid-cols-[1.9fr_1fr]">
          {/* EOB page */}
          <div className="card overflow-hidden">
            <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
                <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
                <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
                <span className="ml-3 font-mono text-[13px] text-muted">CLM-0019.txt</span>
              </div>
              <span className="font-mono text-xs uppercase tracking-wider text-faint">EOB page, synthetic</span>
            </div>
            <pre
              ref={preRef}
              className="relative overflow-x-auto p-4 font-mono text-xs leading-6 text-white/75 sm:p-5 md:text-[13px]"
              aria-label="Synthetic EOB page for claim CLM-0019 from Acme Health Plan"
            >
              {segments.map((s, i) => {
                if (!s.key) return <span key={i}>{s.text}</span>;
                const on = s.key === active;
                return (
                  <span
                    key={i}
                    data-active={on}
                    onMouseEnter={() => pick(s.key!)}
                    className={`relative cursor-pointer rounded-[3px] transition-all duration-200 ${
                      on
                        ? s.blank
                          ? "text-[#e3d6ff] outline outline-1 outline-dashed outline-offset-2 outline-[#c2a8ff]"
                          : "bg-accent/30 text-white shadow-[0_0_0_1px_rgb(62_230_193/0.9),0_0_24px_rgb(62_230_193/0.55)]"
                        : s.blank
                          ? ""
                          : "text-white/85 underline decoration-accent/40 decoration-dotted underline-offset-4"
                    }`}
                  >
                    {s.text}
                  </span>
                );
              })}
            </pre>
          </div>

          {/* Extracted JSON */}
          <div className="card flex flex-col overflow-hidden">
            <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
              <span className="font-mono text-[13px] text-muted">extracted remittance</span>
              <span className="rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 font-mono text-xs uppercase tracking-wider text-accent">
                every span checked
              </span>
            </div>
            <pre className="overflow-x-auto p-4 font-mono text-[13px] leading-6 text-white/70 sm:p-5">
              {"{\n  "}
              <Key>&quot;claim_id&quot;</Key>: <ValueButton k="claim_id" active={active} onPick={pick}>&quot;CLM-0019&quot;</ValueButton>
              {",\n  "}
              <Key>&quot;payer_id&quot;</Key>: <ValueButton k="payer_id" active={active} onPick={pick}>&quot;PAYER-ACME&quot;</ValueButton>
              {",\n  "}
              <Key>&quot;remit_date&quot;</Key>: <ValueButton k="remit_date" active={active} onPick={pick}>&quot;2025-06-16&quot;</ValueButton>
              {",\n  "}
              <Key>&quot;payer_claim_control_number&quot;</Key>:{"\n    "}
              <ValueButton k="payer_claim_control_number" active={active} onPick={pick}>&quot;PCN0019958466&quot;</ValueButton>
              {",\n  "}
              <Key>&quot;lines&quot;</Key>
              {": [{\n    "}
              <Key>&quot;cpt&quot;</Key>: <ValueButton k="cpt" active={active} onPick={pick}>&quot;99213&quot;</ValueButton>
              {",\n    "}
              <Key>&quot;billed_amount&quot;</Key>: <ValueButton k="billed_amount" active={active} onPick={pick}>&quot;150.00&quot;</ValueButton>
              {",\n    "}
              <Key>&quot;allowed_amount&quot;</Key>: <ValueButton k={BLANK_KEY} active={active} onPick={pick}>null</ValueButton>
              {",\n    "}
              <Key>&quot;paid_amount&quot;</Key>: <ValueButton k="paid_amount" active={active} onPick={pick}>&quot;0.00&quot;</ValueButton>
              {",\n    "}
              <Key>&quot;adjustments&quot;</Key>
              {": [{\n      "}
              <Key>&quot;group_code&quot;</Key>: <ValueButton k="group_code" active={active} onPick={pick}>&quot;CO&quot;</ValueButton>
              {",\n      "}
              <Key>&quot;carc&quot;</Key>: <ValueButton k="carc" active={active} onPick={pick}>&quot;97&quot;</ValueButton>
              {",\n      "}
              <Key>&quot;amount&quot;</Key>: <ValueButton k="amount" active={active} onPick={pick}>&quot;150.00&quot;</ValueButton>
              {"\n    }],\n    "}
              <Key>&quot;rarcs&quot;</Key>: [<ValueButton k="rarc" active={active} onPick={pick}>&quot;M80&quot;</ValueButton>]
              {"\n  }]\n}"}
            </pre>
          </div>
        </div>

        {/* Readout */}
        <div className="card relative mt-5 min-h-[22rem] overflow-hidden p-5 md:min-h-[8.5rem]" aria-live="polite">
          <AnimatePresence mode="wait">
            <motion.div
              key={active}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2 }}
              className="grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-[repeat(4,auto)_1fr] md:items-center md:gap-8"
            >
              <Readout className="col-span-2 md:col-span-1" label="field" value={field ? field.path : "lines[0].allowed_amount"} />
              <Readout label="value" value={field ? field.value : "blank"} />
              <Readout
                label="span"
                value={isBlank ? "no span" : `chars ${field.start} to ${field.end}`}
                accent={!isBlank}
              />
              <Readout className="col-span-2 md:col-span-1" label="page text" value={field ? JSON.stringify(field.text) : "none"} />
              <p className="col-span-2 text-[15px] leading-7 text-muted md:col-span-1">{NOTES[active]}</p>
            </motion.div>
          </AnimatePresence>
        </div>

        {/* Matcher answer */}
        <div className="mt-5 grid gap-5 lg:grid-cols-[1fr_1.25fr]">
          <div className="card p-5">
            <p className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Then the matcher answers, with no LLM</p>
            <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-[15px]">
              <dt className="text-muted">Status</dt>
              <dd className="font-medium text-accent">Denied</dd>
              <dt className="text-muted">Denial</dt>
              <dd className="font-mono text-fg">CO-97, 150.00</dd>
              <dt className="text-muted">Category</dt>
              <dd className="text-fg">Bundling</dd>
              <dt className="text-muted">Explained by</dt>
              <dd className="font-mono text-fg">M80</dd>
              <dt className="text-muted">Patient owes</dt>
              <dd className="font-mono text-fg">0.00</dd>
              <dt className="text-muted">Appeal deadline</dt>
              <dd className="font-mono text-fg">2025-10-14</dd>
            </dl>
            <p className="mt-4 text-[13px] leading-7 text-faint">
              The deadline is the remittance date, 2025-06-16, plus Acme&apos;s 120 day appeal window.
            </p>
          </div>
          <div className="card p-5">
            <p className="font-mono text-xs uppercase tracking-[0.1em] text-faint">How a biller would fix it</p>
            <p className="mt-4 text-[15px] leading-7 text-muted">
              The visit (99213) was billed the same day as a joint injection on CLM-0018, with no modifier 25 on the
              visit. A near miss in the golden set, CLM-0033, has modifier 25 on the visit and was paid. If the visit was significant and separately documented,
              submit a corrected claim with modifier 25. Otherwise accept the bundling.
            </p>
            <p className="mt-4 break-all font-mono text-xs text-faint">page fingerprint sha256 {EOB_SHA256}</p>
          </div>
        </div>
        <p className="mt-5 text-[15px] text-faint">
          Tap, hover or tab through the values. The patient name and provider on the page are synthetic.
        </p>
        <div className="mt-8 flex flex-col items-start gap-3 sm:flex-row sm:items-center">
          <Link
            href="/proof"
            className="inline-flex h-12 items-center justify-center gap-2 rounded-full border border-accent/40 bg-accent/10 px-6 text-[15px] font-medium text-accent transition-colors hover:bg-accent/20 hover:text-[#c9fff1]"
          >
            Open the proof viewer for all 50 pages
            <span aria-hidden="true">&rarr;</span>
          </Link>
          <span className="text-[15px] text-faint">Both models, every span, checked in your browser.</span>
        </div>
      </div>
    </Section>
  );
}

function Readout({
  label,
  value,
  accent = false,
  className = "",
}: {
  label: string;
  value: string;
  accent?: boolean;
  className?: string;
}) {
  return (
    <div className={`min-w-0 ${className}`}>
      <p className="font-mono text-xs uppercase tracking-[0.1em] text-faint">{label}</p>
      <p className={`mt-1 break-words font-mono text-[15px] ${accent ? "text-accent" : "text-fg"}`}>{value}</p>
    </div>
  );
}

function Key({ children }: { children: React.ReactNode }) {
  return <span className="text-[#8fb4ff]">{children}</span>;
}

function ValueButton({
  k,
  active,
  onPick,
  children,
}: {
  k: string;
  active: string;
  onPick: (k: string) => void;
  children: React.ReactNode;
}) {
  const on = active === k;
  return (
    <button
      type="button"
      onMouseEnter={() => onPick(k)}
      onFocus={() => onPick(k)}
      onClick={() => onPick(k)}
      aria-pressed={on}
      aria-label={`Show where ${k} came from`}
      className={`rounded px-1 transition-all duration-200 ${
        on
          ? "bg-accent text-ink shadow-[0_0_20px_rgb(62_230_193/0.6)]"
          : k === BLANK_KEY
            ? "text-[#c2a8ff] hover:bg-white/10"
            : "text-[#9ff3df] hover:bg-accent/15"
      }`}
    >
      {children}
    </button>
  );
}
