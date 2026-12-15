import type { Metadata } from "next";
import { Suspense } from "react";
import { Footer } from "@/components/Footer";
import { SourceLink } from "@/components/Links";
import { Nav } from "@/components/Nav";
import { ProofViewer } from "@/components/ProofViewer";
import { LINKS } from "@/lib/links";

export const metadata: Metadata = {
  title: "Proof viewer | RemitWatch",
  description:
    "Every value two models read from 50 synthetic remittance pages, with the exact characters it came from, checked again in your browser.",
};

export default function ProofPage() {
  return (
    <>
      <a
        href="#viewer"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-full focus:bg-accent focus:px-4 focus:py-2 focus:text-ink"
      >
        Skip to the viewer
      </a>
      <Nav />
      <main className="relative">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute left-1/2 top-0 h-72 w-[760px] max-w-full -translate-x-1/2 rounded-full bg-accent/10 blur-[120px]"
        />
        <div className="relative mx-auto max-w-[1400px] px-4 pb-24 pt-12 sm:px-8 sm:pt-16">
          <p className="font-mono text-xs uppercase tracking-[0.12em] text-accent">50 pages, 2 models</p>
          <h1 className="glow-text mt-3 text-4xl font-semibold tracking-tight sm:text-5xl">Proof viewer</h1>
          <div className="mt-5 max-w-3xl space-y-3 text-base leading-7 text-muted sm:text-lg">
            <p>
              Every value two models read from all 50 synthetic remittance pages, with the exact characters it came
              from. Pick a page, then hover a value to light up its span on the page.
            </p>
            <p>
              Your browser checks every span and the page fingerprint again, so you don&apos;t have to take our word
              for it. Change one digit and watch the proof fail.
            </p>
          </div>
          <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2">
            <span className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Source</span>
            <SourceLink href={LINKS.liveRuns}>live-accuracy-runs.md</SourceLink>
            <SourceLink href={LINKS.schema}>remittance-schema.md</SourceLink>
            <SourceLink href={LINKS.golden}>golden dataset</SourceLink>
          </div>

          <div id="viewer" className="mt-10 scroll-mt-20">
            <Suspense fallback={<p className="text-muted">Loading the viewer…</p>}>
              <ProofViewer />
            </Suspense>
          </div>

          <p className="mt-12 max-w-3xl border-t border-white/[0.06] pt-6 text-[15px] leading-7 text-faint">
            Outputs are the saved model replies from the live runs, replayed with the current code. All data is
            synthetic. The pages use three tidy payer layouts, so this is not a score on real EOBs.
          </p>
        </div>
      </main>
      <Footer />
    </>
  );
}
