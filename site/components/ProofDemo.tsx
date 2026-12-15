"use client";

import { AnimatePresence, motion, useInView, useReducedMotion } from "framer-motion";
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
  cpt: "The procedure code for the office visit.",
  billed_amount: "$150.00 on the page and 150.00 in the data agree. A value that disagrees with its quote gets no span.",
  paid_amount: "The payer paid nothing on this line.",
  group_code: "CO is a contractual obligation. CO with any reason code other than 45 is a denial.",
  carc: "Found as a whole token on the named line, so 97 can never match inside another number.",
  amount: "The line balances. 150.00 billed equals 0.00 paid plus 150.00 in adjustments.",
  rarc: "M80 sits on the line beside the adjustment, as in X12. The matcher pairs it with the denial.",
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
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { margin: "-120px" });
  const reduce = useReducedMotion();

  useEffect(() => {
    if (touched || reduce || !inView) return;
    const id = window.setInterval(() => {
      setActive((cur) => ORDER[(ORDER.indexOf(cur) + 1) % ORDER.length]);
    }, 2400);
    return () => window.clearInterval(id);
  }, [touched, reduce, inView]);

  const preRef = useRef<HTMLPreElement>(null);
  useEffect(() => {
    const pre = preRef.current;
    const el = pre?.querySelector<HTMLElement>("[data-active='true']");
    if (!pre || !el || pre.scrollWidth <= pre.clientWidth) return;
    const left = el.offsetLeft;
    const right = left + el.offsetWidth;
    if (left < pre.scrollLeft + 16 || right > pre.scrollLeft + pre.clientWidth - 16) {
      pre.scrollTo({ left: Math.max(0, left - pre.clientWidth / 2 + el.offsetWidth / 2), behavior: reduce ? "auto" : "smooth" });
    }
  }, [active, reduce]);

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
          Hover any value. <span className="accent-text">See where it came from.</span>
        </>
      }
      intro={
        <p>
          This is a real golden example, CLM-0019. An office visit was bundled into a joint injection paid on another
          claim, so the payer denied it with CO-97 and remark M80. The output on the right is the live Opus 5.5 run.
          Each value lights up the exact characters it was read from.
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
          className="pointer-events-none absolute -inset-x-10 -top-10 bottom-0 rounded-[3rem] bg-[radial-gradient(ellipse_at_center,rgb(62_230_193/0.12),transparent_65%)]"
        />
        <div className="relative grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          {/* EOB page */}
          <div className="card overflow-hidden">
            <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
                <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
                <span className="h-2.5 w-2.5 rounded-full bg-white/15" />
                <span className="ml-3 font-mono text-xs text-muted">CLM-0019.txt</span>
              </div>
              <span className="font-mono text-[10px] uppercase tracking-wider text-faint">EOB page, synthetic</span>
            </div>
            <pre
              ref={preRef}
              className="relative overflow-x-auto p-4 font-mono text-[10.5px] leading-6 text-white/60 sm:p-5 sm:text-[11.5px]"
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
              <span className="font-mono text-xs text-muted">extracted remittance</span>
              <span className="rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-accent">
                every span checked
              </span>
            </div>
            <pre className="overflow-x-auto p-4 font-mono text-[11px] leading-6 text-white/55 sm:p-5 sm:text-[12px]">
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
        <div className="card relative mt-5 overflow-hidden p-5" aria-live="polite">
          <AnimatePresence mode="wait">
            <motion.div
              key={active}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2 }}
              className="grid gap-4 md:grid-cols-[repeat(4,auto)_1fr] md:items-center md:gap-8"
            >
              <Readout label="field" value={field ? field.path : "lines[0].allowed_amount"} />
              <Readout label="value" value={field ? field.value : "blank"} />
              <Readout label="page text" value={field ? JSON.stringify(field.text) : "none"} />
              <Readout
                label="span"
                value={isBlank ? "no span" : `chars ${field.start} to ${field.end}`}
                accent={!isBlank}
              />
              <p className="text-sm leading-relaxed text-muted">{NOTES[active]}</p>
            </motion.div>
          </AnimatePresence>
        </div>

        {/* Matcher answer */}
        <div className="mt-5 grid gap-5 lg:grid-cols-[1fr_1.25fr]">
          <div className="card p-5">
            <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-faint">Then the matcher answers, with no LLM</p>
            <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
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
            <p className="mt-4 text-xs leading-relaxed text-faint">
              The deadline is the remittance date, 2025-06-16, plus Acme&apos;s 120 day appeal window.
            </p>
          </div>
          <div className="card p-5">
            <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-faint">How a biller would fix it</p>
            <p className="mt-4 text-sm leading-relaxed text-muted">
              The visit (99213) was billed the same day as a joint injection on CLM-0018, with no modifier 25. If the
              visit was significant and separately documented, submit a corrected claim with modifier 25. Otherwise
              accept the bundling.
            </p>
            <p className="mt-4 break-all font-mono text-[10.5px] text-faint">page fingerprint sha256 {EOB_SHA256}</p>
          </div>
        </div>
        <p className="mt-5 text-sm text-faint">
          Hover, tap or tab through the values. The patient name and provider on the page are synthetic.
        </p>
      </div>
    </Section>
  );
}

function Readout({ label, value, accent = false }: { label: string; value: string; accent?: boolean }) {
  return (
    <div>
      <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-faint">{label}</p>
      <p className={`mt-1 font-mono text-sm ${accent ? "text-accent" : "text-fg"}`}>{value}</p>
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
