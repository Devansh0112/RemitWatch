import { Reveal } from "@/components/Reveal";
import { SourceLink } from "@/components/Links";

export function Section({
  id,
  eyebrow,
  title,
  intro,
  source,
  children,
  className = "",
}: {
  id: string;
  eyebrow: string;
  title: React.ReactNode;
  intro?: React.ReactNode;
  source?: { href: string; label: string }[];
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className={`relative py-24 sm:py-32 ${className}`}>
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <Reveal>
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-accent">{eyebrow}</p>
          <h2 id={`${id}-title`} className="glow-text mt-4 max-w-3xl text-3xl font-semibold tracking-tight sm:text-5xl sm:leading-[1.08]">
            {title}
          </h2>
          {intro ? <div className="mt-5 max-w-2xl text-base leading-relaxed text-muted sm:text-lg">{intro}</div> : null}
          {source && source.length > 0 ? (
            <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2">
              <span className="font-mono text-[11px] uppercase tracking-[0.18em] text-faint">Source</span>
              {source.map((s) => (
                <SourceLink key={s.href} href={s.href}>
                  {s.label}
                </SourceLink>
              ))}
            </div>
          ) : null}
        </Reveal>
        <div className="mt-14">{children}</div>
      </div>
    </section>
  );
}
