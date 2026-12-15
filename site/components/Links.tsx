import { ArrowIcon, DocIcon, GitHubIcon } from "@/components/Icons";
import { LINKS } from "@/lib/links";

type ExtLinkProps = React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string };

export function ExtLink({ href, children, ...rest }: ExtLinkProps) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" {...rest}>
      {children}
    </a>
  );
}

const base =
  "inline-flex items-center justify-center gap-2 rounded-full font-medium transition-all duration-200 whitespace-nowrap";

const sizes = {
  sm: "h-9 px-3.5 text-[13px]",
  md: "h-11 px-5 text-[15px]",
  lg: "h-12 px-6 text-[15px]",
};

export function GitHubButton({ size = "md", label = "GitHub" }: { size?: keyof typeof sizes; label?: string }) {
  return (
    <ExtLink
      href={LINKS.repo}
      className={`${base} ${sizes[size]} bg-accent text-ink shadow-[0_0_0_1px_rgb(62_230_193/0.4),0_8px_30px_-6px_rgb(62_230_193/0.55)] hover:bg-[#6cf0d3] hover:shadow-[0_0_0_1px_rgb(62_230_193/0.6),0_10px_40px_-4px_rgb(62_230_193/0.7)]`}
      aria-label={`${label} (opens the RemitWatch repository in a new tab)`}
    >
      <GitHubIcon />
      <span>{label}</span>
    </ExtLink>
  );
}

export function ProblemButton({
  size = "md",
  label = "Read the problem statement",
  shortLabel,
  shortUntil = "sm",
}: {
  size?: keyof typeof sizes;
  label?: string;
  shortLabel?: string;
  shortUntil?: "sm" | "xl";
}) {
  return (
    <ExtLink
      href={LINKS.problem}
      className={`${base} ${sizes[size]} border border-white/15 bg-white/[0.04] text-fg backdrop-blur hover:border-accent/60 hover:bg-accent/10 hover:text-white`}
      aria-label={`${label} (opens in a new tab)`}
    >
      <DocIcon />
      {shortLabel ? (
        <>
          <span className={shortUntil === "xl" ? "xl:hidden" : "sm:hidden"}>{shortLabel}</span>
          <span className={shortUntil === "xl" ? "hidden xl:inline" : "hidden sm:inline"}>{label}</span>
        </>
      ) : (
        <span>{label}</span>
      )}
    </ExtLink>
  );
}

export function SourceLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <ExtLink
      href={href}
      className="group inline-flex items-center gap-1.5 font-mono text-[13px] text-muted underline decoration-white/20 underline-offset-4 transition-colors hover:text-accent hover:decoration-accent/60"
    >
      <span>{children}</span>
      <ArrowIcon className="h-3 w-3 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
    </ExtLink>
  );
}
