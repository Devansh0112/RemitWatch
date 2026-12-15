"use client";

import { motion } from "framer-motion";
import { HeroBackground } from "@/components/HeroBackground";
import { GitHubButton, ProblemButton } from "@/components/Links";

const ease = [0.22, 1, 0.36, 1] as const;

export function Hero() {
  return (
    <section id="top" aria-labelledby="hero-title" className="relative isolate overflow-hidden">
      <HeroBackground />
      <div className="relative mx-auto max-w-6xl px-5 pb-24 pt-20 sm:px-8 sm:pb-32 sm:pt-28">
        <motion.p
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, ease }}
          className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 font-mono text-[11px] uppercase tracking-[0.18em] text-muted"
        >
          <span className="relative flex h-1.5 w-1.5">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-accent opacity-60 motion-reduce:hidden" />
            <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-accent" />
          </span>
          Open source. Building in public.
        </motion.p>

        <motion.h1
          id="hero-title"
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.08, ease }}
          className="mt-7 max-w-3xl text-[2.6rem] font-semibold leading-[1.04] tracking-tight sm:text-6xl lg:text-7xl"
        >
          <span className="glow-text">A trust layer for </span>
          <span className="accent-text">AI denial tools</span>
          <span className="glow-text"> in healthcare billing.</span>
        </motion.h1>

        <motion.p
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.18, ease }}
          className="mt-7 max-w-xl text-lg leading-relaxed text-muted"
        >
          AI tools that read remittances can return confident values that were never on the page. RemitWatch makes
          every value prove the exact characters it came from. Then plain code finds the denials, with no LLM in the
          loop.
        </motion.p>

        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.8, delay: 0.28, ease }}
          className="mt-10 flex flex-col gap-3 sm:flex-row sm:items-center"
        >
          <GitHubButton size="lg" label="View on GitHub" />
          <ProblemButton size="lg" />
        </motion.div>

        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 1, delay: 0.5 }}
          className="mt-14 grid max-w-xl grid-cols-1 gap-3 font-mono text-[12px] sm:grid-cols-[auto_1fr]"
        >
          <div className="card flex items-center gap-3 px-4 py-3">
            <span className="text-faint">paid_amount</span>
            <span className="text-fg">0.00</span>
          </div>
          <div className="card flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
            <span className="text-faint">proved by</span>
            <span className="rounded bg-accent/20 px-1.5 text-[#c9fff1]">$0.00</span>
            <span className="text-faint">chars 393 to 398 of CLM-0019</span>
          </div>
        </motion.div>

        <p className="mt-6 max-w-xl text-sm text-faint">
          All data in this project is synthetic. No real patients, providers or payers appear anywhere.
        </p>
      </div>
    </section>
  );
}
