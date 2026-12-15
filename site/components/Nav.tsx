import { LogoMark } from "@/components/Icons";
import { GitHubButton, ProblemButton } from "@/components/Links";

const items = [
  { href: "/#problem", label: "Problem" },
  { href: "/#how", label: "How it works" },
  { href: "/proof", label: "Proof viewer" },
  { href: "/#results", label: "Results" },
  { href: "/#decisions", label: "Decisions" },
  { href: "/#safety", label: "Safety" },
  { href: "/#roadmap", label: "Roadmap" },
];

export function Nav() {
  return (
    <header className="sticky top-0 z-50 border-b border-white/[0.06] bg-ink/70 backdrop-blur-xl">
      <nav aria-label="Main" className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-8">
        <a href="/" className="flex shrink-0 items-center gap-2 font-semibold tracking-tight text-fg">
          <LogoMark className="h-6 w-6" />
          <span className="hidden min-[400px]:inline">RemitWatch</span>
          <span className="sr-only min-[400px]:hidden">RemitWatch home</span>
        </a>
        <ul className="hidden items-center gap-5 text-[13px] text-muted lg:flex xl:gap-6">
          {items.map((i) => (
            <li key={i.href}>
              <a href={i.href} className="transition-colors hover:text-fg">
                {i.label}
              </a>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-2">
          <ProblemButton size="sm" shortLabel="Problem statement" shortUntil="xl" />
          <GitHubButton size="sm" />
        </div>
      </nav>
    </header>
  );
}
