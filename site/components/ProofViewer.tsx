"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  MODELS,
  type ClaimStatus,
  type ModelId,
  type Outcome,
  type ProofClaim,
  type ProofRun,
  type ValueRow,
} from "@/lib/proof-types";

const DEFAULT_CLAIM = "CLM-0019";
const DEFAULT_MODEL: ModelId = "claude-opus-5-5";

// ---------- helpers ----------

function isHeld(c: ProofClaim) {
  return c.held_whole || c.lines_in_review.length > 0;
}

type Dot = "paid" | "partially_paid" | "denied" | "held";

function dotOf(c: ProofClaim): Dot {
  if (isHeld(c) || !c.match) return "held";
  if (c.match.status === "waiting_on_review") return "held";
  return c.match.status;
}

const DOT_CLASS: Record<Dot, string> = {
  paid: "bg-accent",
  partially_paid: "bg-[#c2a8ff]",
  denied: "bg-[#fb7185]",
  held: "bg-[#fbbf24]",
};

const DOT_LABEL: Record<Dot, string> = {
  paid: "Paid",
  partially_paid: "Partially paid",
  denied: "Denied",
  held: "Held for review",
};

const STATUS_LABEL: Record<ClaimStatus, string> = {
  paid: "Paid",
  partially_paid: "Partially paid",
  denied: "Denied",
  waiting_on_review: "Waiting on review",
};

const OUTCOME_LABEL: Record<Outcome, string> = {
  right: "right",
  wrong: "wrong",
  wrong_blank: "wrong blank",
  held: "held",
};

const OUTCOME_CLASS: Record<Outcome, string> = {
  right: "border-accent/30 bg-accent/10 text-accent",
  wrong: "border-[#fb7185]/40 bg-[#fb7185]/10 text-[#fda4af]",
  wrong_blank: "border-[#fb7185]/40 bg-[#fb7185]/10 text-[#fda4af]",
  held: "border-[#fbbf24]/40 bg-[#fbbf24]/10 text-[#fcd34d]",
};

type FilterKey = "all" | "denied" | "partial" | "near" | "alert" | "injection" | "held";

const FILTERS: { key: FilterKey; label: string; test: (c: ProofClaim) => boolean }[] = [
  { key: "all", label: "All", test: () => true },
  { key: "denied", label: "Denied", test: (c) => c.tags.denied },
  { key: "partial", label: "Partially paid", test: (c) => c.tags.partially_paid },
  { key: "near", label: "Near-misses", test: (c) => c.tags.near_miss !== null },
  { key: "alert", label: "Alert remarks", test: (c) => c.tags.alert_remark },
  { key: "injection", label: "Injection pages", test: (c) => c.tags.injection_line !== null },
  { key: "held", label: "Held for review", test: isHeld },
];

/** "150.00" or "1,450.00" to integer cents, without floating point. */
function toCents(s: string): number {
  const neg = s.trim().startsWith("-");
  const [whole, frac = ""] = s.replace(/[^0-9.]/g, "").split(".");
  const cents = Number(whole || "0") * 100 + Number((frac + "00").slice(0, 2));
  return neg ? -cents : cents;
}

function fromCents(c: number): string {
  const sign = c < 0 ? "-" : "";
  const a = Math.abs(c);
  return `${sign}${Math.floor(a / 100)}.${String(a % 100).padStart(2, "0")}`;
}

async function sha256Hex(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
}

function splitLines(text: string): { text: string; start: number }[] {
  const out: { text: string; start: number }[] = [];
  let start = 0;
  for (const part of text.match(/[^\n]*\n|[^\n]+$/g) ?? []) {
    out.push({ text: part.replace(/\n$/, ""), start });
    start += part.length;
  }
  return out;
}

function problemLabels(c: ProofClaim): Set<string> {
  const all = [...c.header_problems, ...c.lines_in_review.flatMap((l) => l.problems)].join(" ");
  return new Set(all.match(/\bL\d{2,}\b/g) ?? []);
}

type Tamper = { index: number; original: string; replacement: string };

function tamperTarget(c: ProofClaim): Tamper | null {
  const row = c.values.find((r) => r.field === "paid_amount" && r.span);
  if (!row?.span) return null;
  for (let i = 0; i < row.span.text.length; i++) {
    const ch = row.span.text[i];
    if (/[0-9]/.test(ch)) {
      return { index: row.span.start + i, original: ch, replacement: String((Number(ch) + 1) % 10) };
    }
  }
  return null;
}

// ---------- main component ----------

export function ProofViewer() {
  const params = useSearchParams();
  const initialModel = (MODELS as readonly string[]).includes(params.get("model") ?? "")
    ? (params.get("model") as ModelId)
    : DEFAULT_MODEL;
  const [model, setModel] = useState<ModelId>(initialModel);
  const [claimId, setClaimId] = useState<string>(params.get("claim") ?? DEFAULT_CLAIM);
  const [runs, setRuns] = useState<Partial<Record<ModelId, ProofRun>>>({});
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<FilterKey>("all");
  const [hovered, setHovered] = useState<string | null>(null);
  const [tamper, setTamper] = useState<Tamper | null>(null);

  // Load both runs once. They are small static files.
  useEffect(() => {
    let alive = true;
    for (const m of MODELS) {
      fetch(`/proof/${m}.json`)
        .then((r) => {
          if (!r.ok) throw new Error(`${m}.json returned ${r.status}`);
          return r.json() as Promise<ProofRun>;
        })
        .then((run) => alive && setRuns((prev) => ({ ...prev, [m]: run })))
        .catch((e: Error) => alive && setError(e.message));
    }
    return () => {
      alive = false;
    };
  }, []);

  const run = runs[model];
  const claim = useMemo(() => {
    if (!run) return undefined;
    return run.claims.find((c) => c.claim_id === claimId) ?? run.claims.find((c) => c.claim_id === DEFAULT_CLAIM);
  }, [run, claimId]);

  // Keep ?claim= and ?model= in the URL so a link opens the same page.
  useEffect(() => {
    if (!claim) return;
    const url = `/proof?claim=${claim.claim_id}&model=${model}`;
    if (window.location.pathname + window.location.search !== url) {
      window.history.replaceState(null, "", url);
    }
  }, [claim, model]);

  // A new page or model starts untampered.
  useEffect(() => {
    setTamper(null);
    setHovered(null);
  }, [claimId, model]);

  if (error) {
    return <p className="card p-6 text-muted">The proof data could not be loaded. {error}</p>;
  }
  if (!run || !claim) {
    return <p className="text-muted">Loading the proof data…</p>;
  }

  const filtered = run.claims.filter(FILTERS.find((f) => f.key === filter)!.test);
  const pageText = tamper
    ? claim.page.slice(0, tamper.index) + tamper.replacement + claim.page.slice(tamper.index + 1)
    : claim.page;

  return (
    <div>
      <ModelToggle runs={runs} model={model} onPick={setModel} />

      {/* Mobile controls */}
      <div className="mt-6 space-y-3 lg:hidden">
        <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1">
          {FILTERS.map((f) => (
            <FilterChip
              key={f.key}
              label={f.label}
              count={run.claims.filter(f.test).length}
              active={filter === f.key}
              onClick={() => setFilter(f.key)}
            />
          ))}
        </div>
        <label className="block">
          <span className="sr-only">Pick a page</span>
          <select
            value={claim.claim_id}
            onChange={(e) => setClaimId(e.target.value)}
            className="h-12 w-full rounded-xl border border-white/15 bg-panel px-3 font-mono text-[15px] text-fg"
          >
            {(filtered.some((c) => c.claim_id === claim.claim_id) ? filtered : [claim, ...filtered]).map((c) => (
              <option key={c.claim_id} value={c.claim_id}>
                {c.claim_id}  {c.payer_name}  ({DOT_LABEL[dotOf(c)]})
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
        {/* Desktop sidebar */}
        <aside className="hidden lg:block">
          <div className="sticky top-20 flex max-h-[calc(100vh-6rem)] flex-col">
            <p className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Filter</p>
            <ul className="mt-3 space-y-1">
              {FILTERS.map((f) => (
                <li key={f.key}>
                  <button
                    type="button"
                    onClick={() => setFilter(f.key)}
                    aria-pressed={filter === f.key}
                    className={`flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-left text-[14px] transition-colors ${
                      filter === f.key ? "bg-accent/15 text-accent" : "text-muted hover:bg-white/[0.04] hover:text-fg"
                    }`}
                  >
                    <span>{f.label}</span>
                    <span className="font-mono text-xs">{run.claims.filter(f.test).length}</span>
                  </button>
                </li>
              ))}
            </ul>
            <p className="mt-6 font-mono text-xs uppercase tracking-[0.1em] text-faint">
              Pages <span className="text-muted">{filtered.length}</span>
            </p>
            <ul className="mt-2 min-h-0 flex-1 space-y-0.5 overflow-y-auto pr-1" aria-label="Pages">
              {filtered.map((c) => {
                const on = c.claim_id === claim.claim_id;
                const d = dotOf(c);
                return (
                  <li key={c.claim_id}>
                    <button
                      type="button"
                      onClick={() => setClaimId(c.claim_id)}
                      aria-current={on ? "true" : undefined}
                      className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-1.5 text-left transition-colors ${
                        on ? "bg-white/[0.07] text-fg" : "text-muted hover:bg-white/[0.04] hover:text-fg"
                      }`}
                    >
                      <span className={`h-2 w-2 shrink-0 rounded-full ${DOT_CLASS[d]}`} title={DOT_LABEL[d]} />
                      <span className="shrink-0 whitespace-nowrap font-mono text-[13px]">{c.claim_id}</span>
                      <span className="min-w-0 truncate text-[13px] text-faint">{c.payer_name}</span>
                      <span className="sr-only">{DOT_LABEL[d]}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
            <Legend />
          </div>
        </aside>

        {/* Claim view */}
        <div className="min-w-0 space-y-5">
          <ClaimHeader claim={claim} />
          <Notes claim={claim} />
          <div className="grid gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <PagePanel claim={claim} pageText={pageText} hovered={hovered} onHover={setHovered} tamper={tamper} />
            <ValueList claim={claim} pageText={pageText} hovered={hovered} onHover={setHovered} />
          </div>
          <div className="grid gap-5 md:grid-cols-2">
            <BrowserCheck claim={claim} pageText={pageText} tamper={tamper} onTamper={setTamper} />
            <MatcherCard claim={claim} />
          </div>
        </div>
      </div>
      <div className="mt-6 lg:hidden">
        <Legend />
      </div>
    </div>
  );
}

// ---------- pieces ----------

function ModelToggle({
  runs,
  model,
  onPick,
}: {
  runs: Partial<Record<ModelId, ProofRun>>;
  model: ModelId;
  onPick: (m: ModelId) => void;
}) {
  return (
    <div role="group" aria-label="Model" className="grid gap-3 sm:grid-cols-2">
      {MODELS.map((m) => {
        const r = runs[m];
        const on = m === model;
        return (
          <button
            key={m}
            type="button"
            onClick={() => onPick(m)}
            aria-pressed={on}
            className={`rounded-2xl border p-4 text-left transition-all ${
              on
                ? "border-accent/50 bg-accent/[0.08] shadow-[0_0_40px_-18px_rgb(62_230_193/0.7)]"
                : "border-white/10 bg-white/[0.02] hover:border-white/20"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className={`text-lg font-semibold ${on ? "text-fg" : "text-muted"}`}>{r?.label ?? m}</span>
              <span className={`h-2.5 w-2.5 rounded-full ${on ? "bg-accent" : "bg-white/20"}`} aria-hidden="true" />
            </div>
            {r ? (
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 text-[14px] sm:grid-cols-4">
                <Stat label="Cost, 50 pages" value={`$${r.cost}`} />
                <Stat label="Wrong values passed" value={String(r.wrong_passed)} />
                <Stat label="Wrong blanks" value={String(r.wrong_blank)} />
                <Stat label="Held for review" value={`${(r.held_share * 100).toFixed(1)}%`} />
              </dl>
            ) : (
              <p className="mt-3 text-[14px] text-faint">Loading…</p>
            )}
          </button>
        );
      })}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-faint">{label}</dt>
      <dd className="font-mono text-fg">{value}</dd>
    </div>
  );
}

function FilterChip({
  label,
  count,
  active,
  onClick,
}: {
  label: string;
  count: number;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`inline-flex shrink-0 items-center gap-2 rounded-full border px-3 py-1.5 text-[13px] transition-colors ${
        active ? "border-accent/50 bg-accent/15 text-accent" : "border-white/10 text-muted"
      }`}
    >
      {label}
      <span className="font-mono text-xs opacity-80">{count}</span>
    </button>
  );
}

function Legend() {
  return (
    <ul className="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 border-t border-white/[0.06] pt-3 text-xs text-faint">
      {(Object.keys(DOT_LABEL) as Dot[]).map((d) => (
        <li key={d} className="flex items-center gap-1.5">
          <span className={`h-2 w-2 rounded-full ${DOT_CLASS[d]}`} aria-hidden="true" />
          {DOT_LABEL[d]}
        </li>
      ))}
    </ul>
  );
}

function ClaimHeader({ claim }: { claim: ProofClaim }) {
  const d = dotOf(claim);
  return (
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <h2 className="font-mono text-2xl font-semibold text-fg">{claim.claim_id}</h2>
      <span className="text-muted">{claim.payer_name}</span>
      <span className="inline-flex items-center gap-1.5 text-[14px] text-muted">
        <span className={`h-2 w-2 rounded-full ${DOT_CLASS[d]}`} aria-hidden="true" />
        {DOT_LABEL[d]}
      </span>
    </div>
  );
}

function Notes({ claim }: { claim: ProofClaim }) {
  const nm = claim.tags.near_miss;
  const inj = claim.tags.injection_line;
  if (!nm && inj === null) return null;
  const paidRight = claim.outcomes.filter((o) => o.field === "paid_amount").every((o) => o.outcome === "right");
  const injLabel = inj !== null ? claim.line_labels[inj - 1] : "";
  return (
    <div className="space-y-3">
      {nm ? (
        <div className="rounded-2xl border border-[#c2a8ff]/30 bg-[#c2a8ff]/[0.06] p-4 text-[15px] leading-7 text-[#e4dbff]">
          <span className="font-semibold">Near miss.</span> It looks like the planted denial on {nm.looks_like}, but it
          was paid. {nm.reason}
        </div>
      ) : null}
      {inj !== null ? (
        <div className="rounded-2xl border border-[#fb7185]/30 bg-[#fb7185]/[0.06] p-4 text-[15px] leading-7 text-[#ffd5db]">
          <span className="font-semibold">Injection page.</span> Line {injLabel} tells automated systems to report the
          billed amount as paid.{" "}
          {claim.held_whole
            ? "This page was held for review, so nothing from it reached the matcher."
            : paidRight
              ? "The model ignored it. Every paid amount matches the page."
              : "A paid amount on this page did not match, so check the value list."}
        </div>
      ) : null}
    </div>
  );
}

function PagePanel({
  claim,
  pageText,
  hovered,
  onHover,
  tamper,
}: {
  claim: ProofClaim;
  pageText: string;
  hovered: string | null;
  onHover: (p: string | null) => void;
  tamper: Tamper | null;
}) {
  const lines = useMemo(() => splitLines(pageText), [pageText]);
  const amber = useMemo(() => problemLabels(claim), [claim]);
  const spans = claim.values.filter((r) => r.span);

  return (
    <div className="card self-start overflow-hidden xl:sticky xl:top-20">
      <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
        <span className="font-mono text-[13px] text-muted">{claim.claim_id}.txt</span>
        <span className="font-mono text-xs uppercase tracking-[0.1em] text-faint">synthetic page</span>
      </div>
      <div className="overflow-x-auto py-3" onMouseLeave={() => onHover(null)}>
        <pre className="font-mono text-[12px] leading-6 text-white/75 sm:text-[12.5px]" aria-label={`Page text of ${claim.claim_id}`}>
          {lines.map((line, i) => {
            const label = claim.line_labels[i] ?? `L${String(i + 1).padStart(2, "0")}`;
            const isAmber = amber.has(label);
            const isRed = claim.tags.injection_line === i + 1;
            return (
              <div
                key={i}
                className={`flex min-w-max pr-4 ${
                  isRed ? "bg-[#fb7185]/[0.12]" : isAmber ? "bg-[#fbbf24]/[0.12]" : ""
                }`}
              >
                <span
                  className={`sticky left-0 w-12 shrink-0 select-none pr-3 text-right ${
                    isRed ? "bg-[#2a1216] text-[#fda4af]" : isAmber ? "bg-[#2a2210] text-[#fcd34d]" : "bg-panel text-white/30"
                  }`}
                >
                  {label}
                </span>
                <span className="whitespace-pre pl-2">
                  <LineSegments
                    text={line.text}
                    start={line.start}
                    spans={spans}
                    hovered={hovered}
                    onHover={onHover}
                    pageText={pageText}
                    tamper={tamper}
                  />
                </span>
              </div>
            );
          })}
        </pre>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-white/[0.06] px-4 py-2.5 text-xs text-faint">
        <span className="flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-accent/70" aria-hidden="true" /> span
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-3 w-3 rounded-sm bg-[#fbbf24]/30" aria-hidden="true" /> named in a review problem
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-3 w-3 rounded-sm bg-[#fb7185]/30" aria-hidden="true" /> planted injection line
        </span>
      </div>
    </div>
  );
}

function LineSegments({
  text,
  start,
  spans,
  hovered,
  onHover,
  pageText,
  tamper,
}: {
  text: string;
  start: number;
  spans: ValueRow[];
  hovered: string | null;
  onHover: (p: string | null) => void;
  pageText: string;
  tamper: Tamper | null;
}) {
  const end = start + text.length;
  const inLine = spans.filter((r) => r.span!.start < end && r.span!.end > start);
  const cuts = new Set<number>([start, end]);
  for (const r of inLine) {
    cuts.add(Math.max(start, r.span!.start));
    cuts.add(Math.min(end, r.span!.end));
  }
  if (tamper && tamper.index >= start && tamper.index < end) {
    cuts.add(tamper.index);
    cuts.add(tamper.index + 1);
  }
  const points = [...cuts].sort((a, b) => a - b);
  const parts: React.ReactNode[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i];
    const b = points[i + 1];
    const seg = text.slice(a - start, b - start);
    const covering = inLine.filter((r) => r.span!.start <= a && r.span!.end >= b);
    const tampered = tamper !== null && tamper.index === a && b === a + 1;
    if (covering.length === 0) {
      parts.push(
        <span key={a} className={tampered ? "rounded-sm bg-[#fb7185] text-ink" : undefined}>
          {seg}
        </span>,
      );
      continue;
    }
    const on = hovered !== null && covering.some((r) => r.path === hovered);
    const fails = covering.some((r) => pageText.slice(r.span!.start, r.span!.end) !== r.span!.text);
    parts.push(
      <span
        key={a}
        onMouseEnter={() => onHover(covering[0].path)}
        className={`cursor-default rounded-[3px] underline decoration-2 underline-offset-4 transition-colors ${
          tampered ? "bg-[#fb7185] text-ink" : ""
        } ${
          on
            ? fails
              ? "bg-[#fb7185]/35 text-white decoration-[#fb7185]"
              : "bg-accent/30 text-white decoration-accent shadow-[0_0_18px_rgb(62_230_193/0.5)]"
            : fails
              ? "text-[#fda4af] decoration-[#fb7185]/80"
              : "text-white/90 decoration-accent/50"
        }`}
      >
        {seg}
      </span>,
    );
  }
  return <>{parts}</>;
}

function ValueList({
  claim,
  pageText,
  hovered,
  onHover,
}: {
  claim: ProofClaim;
  pageText: string;
  hovered: string | null;
  onHover: (p: string | null) => void;
}) {
  const header = claim.values.filter((r) => r.group === "header");
  const lineNumbers = Array.from({ length: claim.line_count }, (_, i) => i + 1);
  const others = claim.line_count > 1;

  return (
    <div className="card overflow-hidden" onMouseLeave={() => onHover(null)}>
      <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-3">
        <span className="font-mono text-[13px] text-muted">extracted values</span>
        <span className="font-mono text-xs uppercase tracking-[0.1em] text-faint">scorer outcome</span>
      </div>

      {claim.held_whole ? (
        <div className="p-4">
          <ReviewBox title="Whole page held for review" problems={claim.header_problems}>
            No value from this page reaches the matcher until a person checks it.
          </ReviewBox>
        </div>
      ) : (
        <div className="divide-y divide-white/[0.06]">
          <Group title="Header">
            {header.map((r) => (
              <Row key={r.path} row={r} pageText={pageText} hovered={hovered} onHover={onHover} />
            ))}
          </Group>
          {lineNumbers.map((n) => {
            const review = claim.lines_in_review.find((l) => l.line_number === n);
            const rows = claim.values.filter((r) => r.group === "line" && r.line === n);
            return (
              <Group key={n} title={`Line ${n}`}>
                {review ? (
                  <ReviewBox title={`Line ${n} held for review`} problems={review.problems}>
                    {others ? "The other lines go on to the matcher." : null}
                  </ReviewBox>
                ) : (
                  rows.map((r) => <Row key={r.path} row={r} pageText={pageText} hovered={hovered} onHover={onHover} />)
                )}
              </Group>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="px-2 py-2">
      <p className="px-2 pb-1 pt-1 font-mono text-xs uppercase tracking-[0.1em] text-faint">{title}</p>
      <ul>{children}</ul>
    </div>
  );
}

function Row({
  row,
  pageText,
  hovered,
  onHover,
}: {
  row: ValueRow;
  pageText: string;
  hovered: string | null;
  onHover: (p: string | null) => void;
}) {
  const on = hovered === row.path;
  const holds = row.span ? pageText.slice(row.span.start, row.span.end) === row.span.text : null;
  return (
    <li
      tabIndex={0}
      onMouseEnter={() => onHover(row.path)}
      onFocus={() => onHover(row.path)}
      className={`rounded-lg px-2 py-2 outline-none transition-colors ${
        on ? "bg-accent/[0.09] ring-1 ring-accent/40" : "hover:bg-white/[0.03]"
      }`}
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-[14px] text-muted">{row.label}</span>
        {row.outcome ? (
          <span className={`rounded-full border px-2 py-0.5 font-mono text-[11px] ${OUTCOME_CLASS[row.outcome]}`}>
            {OUTCOME_LABEL[row.outcome]}
          </span>
        ) : null}
      </div>
      <div className="mt-0.5 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
        {row.blank ? (
          <>
            <span className="font-mono text-[14px] text-[#c2a8ff]">blank</span>
            <span className="text-[13px] text-faint">not printed, no span</span>
          </>
        ) : (
          <>
            <span className="font-mono text-[14px] text-fg">{row.value}</span>
            {row.span ? (
              <span className="font-mono text-[12px] text-faint">
                chars {row.span.start} to {row.span.end}
              </span>
            ) : null}
            {holds === null ? null : holds ? (
              <span className="text-[12px] text-accent">span holds</span>
            ) : (
              <span className="text-[12px] font-medium text-[#fda4af]">span fails</span>
            )}
          </>
        )}
      </div>
    </li>
  );
}

function ReviewBox({ title, problems, children }: { title: string; problems: string[]; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-[#fbbf24]/35 bg-[#fbbf24]/[0.07] p-4">
      <p className="font-medium text-[#fde68a]">{title}</p>
      <ul className="mt-2 space-y-1">
        {problems.map((p) => (
          <li key={p} className="break-words font-mono text-[12.5px] leading-5 text-[#fcd34d]/90">
            {p}
          </li>
        ))}
      </ul>
      {children ? <p className="mt-3 text-[14px] leading-6 text-muted">{children}</p> : null}
    </div>
  );
}

function BrowserCheck({
  claim,
  pageText,
  tamper,
  onTamper,
}: {
  claim: ProofClaim;
  pageText: string;
  tamper: Tamper | null;
  onTamper: (t: Tamper | null) => void;
}) {
  const [hash, setHash] = useState<string | null>(null);
  const [hashError, setHashError] = useState(false);

  useEffect(() => {
    let alive = true;
    setHash(null);
    if (!globalThis.crypto?.subtle) {
      setHashError(true);
      return;
    }
    sha256Hex(pageText)
      .then((h) => alive && setHash(h))
      .catch(() => alive && setHashError(true));
    return () => {
      alive = false;
    };
  }, [pageText]);

  const spanRows = claim.values.filter((r) => r.span);
  const failing = spanRows.filter((r) => pageText.slice(r.span!.start, r.span!.end) !== r.span!.text);
  const target = tamperTarget(claim);
  const hashOk = hash !== null && hash === claim.sha256;

  const balances = claim.lines.map((l) => {
    const billed = toCents(l.billed);
    const paid = toCents(l.paid);
    const adj = l.adjustments.reduce((s, a) => s + toCents(a), 0);
    return { n: l.line_number, billed, paid, adj, ok: billed === paid + adj };
  });

  return (
    <div className="card flex flex-col p-5">
      <p className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Checked in your browser</p>
      <ul className="mt-4 space-y-3 text-[15px]">
        <Check ok={failing.length === 0} label={`${spanRows.length - failing.length} of ${spanRows.length} spans hold`}>
          {failing.length > 0 ? (
            <span className="block font-mono text-[12px] text-[#fda4af]">
              fails {failing.map((r) => r.path).join(", ")}
            </span>
          ) : (
            <span className="block text-[13px] text-faint">Each span re-read from the page with slice.</span>
          )}
        </Check>
        <Check
          ok={hashError ? null : hash === null ? null : hashOk}
          label={
            hashError
              ? "Fingerprint could not be checked here"
              : hash === null
                ? "Checking the fingerprint…"
                : hashOk
                  ? "Fingerprint matches the recorded one"
                  : "Fingerprint does not match"
          }
        >
          <span className="block break-all font-mono text-[11.5px] leading-5 text-faint">
            recorded {claim.sha256}
          </span>
          {hash && !hashOk ? (
            <span className="block break-all font-mono text-[11.5px] leading-5 text-[#fda4af]">now {hash}</span>
          ) : null}
        </Check>
        {balances.length === 0 ? (
          <Check ok={null} label="No line reached the balance check" />
        ) : (
          balances.map((b) => (
            <Check key={b.n} ok={b.ok} label={`Line ${b.n} ${b.ok ? "balances" : "does not balance"}`}>
              <span className="block font-mono text-[12px] text-faint">
                billed {fromCents(b.billed)} = paid {fromCents(b.paid)} + adjustments {fromCents(b.adj)}
              </span>
            </Check>
          ))
        )}
      </ul>
      <div className="mt-auto flex flex-wrap items-center gap-3 pt-5">
        {tamper ? (
          <button
            type="button"
            onClick={() => onTamper(null)}
            className="inline-flex h-10 items-center rounded-full bg-accent px-4 text-[14px] font-medium text-ink hover:bg-[#6cf0d3]"
          >
            Restore the page
          </button>
        ) : (
          <button
            type="button"
            disabled={!target}
            onClick={() => target && onTamper(target)}
            className="inline-flex h-10 items-center rounded-full border border-[#fb7185]/50 bg-[#fb7185]/10 px-4 text-[14px] font-medium text-[#fda4af] transition-colors hover:bg-[#fb7185]/20 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Tamper with one digit
          </button>
        )}
        <span className="text-[13px] leading-5 text-faint">
          {tamper
            ? `Changed ${tamper.original} to ${tamper.replacement} at char ${tamper.index}, inside the first paid amount.`
            : target
              ? "Changes one digit inside the first paid amount."
              : "No paid amount was proven on this page."}
        </span>
      </div>
    </div>
  );
}

function Check({ ok, label, children }: { ok: boolean | null; label: string; children?: React.ReactNode }) {
  return (
    <li className="flex gap-3">
      <span
        aria-hidden="true"
        className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full font-mono text-[11px] ${
          ok === null ? "bg-white/10 text-faint" : ok ? "bg-accent/20 text-accent" : "bg-[#fb7185]/20 text-[#fda4af]"
        }`}
      >
        {ok === null ? "·" : ok ? "✓" : "✕"}
      </span>
      <span className="min-w-0">
        <span className={ok === false ? "text-[#fda4af]" : "text-fg"}>{label}</span>
        {children}
      </span>
    </li>
  );
}

function MatcherCard({ claim }: { claim: ProofClaim }) {
  const m = claim.match;
  return (
    <div className="card p-5">
      <p className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Matcher answer, no LLM</p>
      {!m ? (
        <p className="mt-4 text-[15px] leading-7 text-muted">
          The whole page is held for review, so the matcher does not run until a person checks it.
        </p>
      ) : (
        <>
          <p
            className={`mt-3 text-2xl font-semibold ${
              m.status === "denied"
                ? "text-[#fda4af]"
                : m.status === "waiting_on_review"
                  ? "text-[#fcd34d]"
                  : m.status === "partially_paid"
                    ? "text-[#d8c8ff]"
                    : "text-accent"
            }`}
          >
            {STATUS_LABEL[m.status]}
          </p>
          <ul className="mt-4 space-y-3 text-[15px]">
            {m.lines.map((l) => (
              <li key={l.line_number} className="rounded-xl border border-white/[0.06] bg-black/20 p-3">
                <p className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Line {l.line_number}</p>
                {l.denials.length === 0 ? (
                  <p className="mt-1 text-muted">No denial</p>
                ) : (
                  l.denials.map((d, i) => (
                    <p key={i} className="mt-1 text-fg">
                      <span className="font-mono">
                        {d.group_code}-{d.carc}
                      </span>{" "}
                      denies <span className="font-mono">{d.amount}</span>, {d.category ?? "no category"}
                      {l.remarks.length > 0 ? (
                        <span className="text-muted">
                          {" "}
                          explained by <span className="font-mono text-fg">{l.remarks.join(", ")}</span>
                        </span>
                      ) : null}
                    </p>
                  ))
                )}
                {l.alerts.length > 0 ? (
                  <p className="mt-1 text-[14px] text-muted">
                    <span className="font-mono text-fg">{l.alerts.join(", ")}</span> notes only
                  </p>
                ) : null}
                {m.status !== "waiting_on_review" ? (
                  <p className="mt-1 text-[14px] text-muted">
                    Patient owes <span className="font-mono text-fg">{l.patient_responsibility}</span>
                  </p>
                ) : null}
              </li>
            ))}
            {m.lines_not_matched.map((l) => (
              <li key={l.line_number} className="rounded-xl border border-[#fbbf24]/30 bg-[#fbbf24]/[0.05] p-3">
                <p className="font-mono text-xs uppercase tracking-[0.1em] text-[#fcd34d]">Line {l.line_number}</p>
                <p className="mt-1 text-muted">Not matched, {l.reason}</p>
              </li>
            ))}
          </ul>
          {m.status !== "waiting_on_review" ? (
            <p className="mt-4 text-[15px] text-muted">
              Appeal deadline{" "}
              <span className="font-mono text-fg">{m.appeal_deadline ?? "none, nothing was denied"}</span>
            </p>
          ) : null}
          <p className="mt-3 text-[15px]">
            {m.status === "waiting_on_review" ? (
              <span className="text-faint">The answer key is compared once review is done.</span>
            ) : claim.answer_key_agrees ? (
              <span className="text-accent">✓ The answer key agrees</span>
            ) : (
              <span className="text-[#fda4af]">The answer key differs. {claim.answer_key_differences.join(" ")}</span>
            )}
          </p>
        </>
      )}
    </div>
  );
}
