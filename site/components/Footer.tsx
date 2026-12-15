import { LogoMark } from "@/components/Icons";
import { ExtLink, GitHubButton, ProblemButton } from "@/components/Links";
import { LINKS } from "@/lib/links";

const links = [
  { href: LINKS.repo, label: "GitHub repository" },
  { href: LINKS.problem, label: "Problem statement" },
  { href: LINKS.designDocs, label: "Design docs" },
  { href: LINKS.reports, label: "Accuracy reports" },
  { href: LINKS.golden, label: "Golden dataset" },
  { href: LINKS.log, label: "Build log" },
];

export function Footer() {
  return (
    <footer className="relative overflow-hidden border-t border-white/[0.06]">
      <div aria-hidden="true" className="absolute left-1/2 top-0 h-64 w-[700px] -translate-x-1/2 rounded-full bg-accent/10 blur-[120px]" />
      <div className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <div className="grid gap-12 lg:grid-cols-[1.3fr_1fr]">
          <div>
            <div className="flex items-center gap-2 text-lg font-semibold tracking-tight text-fg">
              <LogoMark className="h-7 w-7" />
              RemitWatch
            </div>
            <h2 className="glow-text mt-6 max-w-lg text-3xl font-semibold tracking-tight sm:text-4xl">
              Building in public. Follow along or pitch in.
            </h2>
            <p className="mt-4 max-w-md text-muted">
              Every decision, test and accuracy run is in the repo. The daily build log says what shipped, what got stuck
              and what comes next.
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row">
              <GitHubButton size="lg" label="Star on GitHub" />
              <ProblemButton size="lg" />
            </div>
          </div>
          <nav aria-label="Footer">
            <p className="font-mono text-[13px] uppercase tracking-[0.1em] text-faint">Read the source</p>
            <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
              {links.map((l) => (
                <li key={l.href}>
                  <ExtLink href={l.href} className="text-muted underline decoration-white/15 underline-offset-4 transition-colors hover:text-accent hover:decoration-accent/60">
                    {l.label}
                  </ExtLink>
                </li>
              ))}
            </ul>
          </nav>
        </div>
        <div className="mt-16 flex flex-col gap-3 border-t border-white/[0.06] pt-8 text-[13px] leading-7 text-faint sm:flex-row sm:justify-between">
          <p>All data is synthetic. No real patients, providers or payers appear anywhere.</p>
          <p>Scores are on our own golden set and 3 layouts, not on real payer EOBs.</p>
        </div>
      </div>
    </footer>
  );
}
