import { HeroBackground } from "@/components/HeroBackground";
import { GitHubButton, ProblemButton } from "@/components/Links";

// The hero renders fully visible in the server HTML. The fade in is pure CSS and
// only runs when the visitor has not asked for reduced motion (see globals.css).
export function Hero() {
  return (
    <section id="top" aria-labelledby="hero-title" className="relative isolate overflow-hidden">
      <HeroBackground />
      <div className="relative mx-auto max-w-6xl px-5 pb-20 pt-10 sm:px-8 sm:pb-24 sm:pt-28">
        <p
          className="hero-in inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 font-mono text-xs uppercase tracking-[0.1em] text-muted"
        >
          <span className="relative flex h-1.5 w-1.5">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-accent opacity-60 motion-reduce:hidden" />
            <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-accent" />
          </span>
          Open source. Building in public.
        </p>

        <h1
          id="hero-title"
          style={{ animationDelay: "80ms" }}
          className="hero-in mt-5 max-w-3xl text-[2.1rem] font-semibold leading-[1.04] tracking-tight sm:text-6xl lg:text-7xl"
        >
          <span className="glow-text">A trust layer for </span>
          <span className="accent-text">AI denial tools</span>
          <span className="glow-text"> in healthcare billing.</span>
        </h1>

        <div style={{ animationDelay: "180ms" }} className="hero-in mt-5 max-w-xl text-base leading-7 text-muted sm:mt-7 sm:text-lg">
          <p>
            A remittance is the statement an insurer, the payer, sends back to say what it paid on a claim and why. AI tools that read
            remittances can return confident values that were never on the page. RemitWatch makes every value prove the
            exact characters it came from. Then plain code finds the denials, with no LLM in the loop.
          </p>
        </div>

        <div
          style={{ animationDelay: "280ms" }}
          className="hero-in mt-6 flex flex-col gap-3 sm:mt-10 sm:flex-row sm:items-center"
        >
          <GitHubButton size="lg" label="View on GitHub" />
          <ProblemButton size="lg" />
        </div>
      </div>
    </section>
  );
}
