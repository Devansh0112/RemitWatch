import { EOB_TEXT, PROVEN_FIELDS } from "@/lib/clm0019";

// Decorative only. Shows the real CLM-0019 page with its proven spans pulsing.
function PageWithSpans() {
  const parts: React.ReactNode[] = [];
  let cursor = 0;
  const spans = [...PROVEN_FIELDS].sort((a, b) => a.start - b.start);
  spans.forEach((f, i) => {
    if (f.start > cursor) parts.push(EOB_TEXT.slice(cursor, f.start));
    parts.push(
      <span key={f.key + f.start} className="anim-span" style={{ animationDelay: `${(i * 0.55).toFixed(2)}s` }}>
        {EOB_TEXT.slice(f.start, f.end)}
      </span>,
    );
    cursor = f.end;
  });
  parts.push(EOB_TEXT.slice(cursor));
  return <>{parts}</>;
}

export function HeroBackground() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      <div className="grid-bg absolute inset-0 [mask-image:radial-gradient(ellipse_70%_60%_at_50%_30%,black,transparent)]" />
      <div className="anim-drift absolute -top-40 left-1/2 h-[520px] w-[820px] -translate-x-1/2 rounded-full bg-accent/20 blur-[120px]" />
      <div
        className="anim-drift absolute top-60 -left-40 h-[380px] w-[480px] rounded-full bg-[#1b6cff]/10 blur-[120px]"
        style={{ animationDelay: "-6s" }}
      />
      <div className="absolute inset-x-0 bottom-0 h-40 bg-gradient-to-b from-transparent to-ink" />
      <div className="absolute right-[-120px] top-24 hidden w-[620px] rotate-[-4deg] opacity-[0.22] md:block xl:right-[-40px] [mask-image:linear-gradient(90deg,transparent,black_30%,black_80%,transparent)]">
        <div className="relative overflow-hidden rounded-xl border border-white/10 bg-white/[0.02] p-5">
          <pre className="font-mono text-[11px] leading-6 text-white/70">
            <PageWithSpans />
          </pre>
          <div className="anim-scan absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-transparent via-accent/25 to-transparent" />
        </div>
      </div>
    </div>
  );
}
