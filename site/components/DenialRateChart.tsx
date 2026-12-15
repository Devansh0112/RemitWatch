"use client";

import { motion, useReducedMotion } from "framer-motion";

// Experian Health State of Claims, as quoted in docs/problem-and-solutions.md.
const data = [
  { year: "2022", value: 31 },
  { year: "2024", value: 38 },
  { year: "2025", value: 41 },
  { year: "2026", value: 40 },
];

export function DenialRateChart() {
  const max = 50;
  const reduce = useReducedMotion();
  return (
    <figure className="card p-6 sm:p-8">
      <figcaption className="text-[15px] text-muted">
        Providers with 10% or more of claims denied
      </figcaption>
      <div
        role="img"
        aria-label="Bar chart. Providers with 10 percent or more of claims denied were 31 percent in 2022, 38 percent in 2024, 41 percent in 2025 and 40 percent in 2026."
        className="mt-8 flex h-56 items-end gap-4 sm:gap-6"
      >
        {data.map((d, i) => (
          <div key={d.year} className="flex h-full flex-1 flex-col items-center justify-end gap-3">
            <span className="font-mono text-[15px] text-fg">{d.value}%</span>
            <motion.div
              className="w-full rounded-t-lg bg-gradient-to-t from-accent/20 to-accent shadow-[0_0_30px_-8px_rgb(62_230_193/0.7)]"
              initial={{ height: 0 }}
              whileInView={{ height: `${(d.value / max) * 100}%` }}
              viewport={{ once: true, margin: "-60px" }}
              transition={reduce ? { duration: 0 } : { duration: 1.1, delay: 0.12 * i, ease: [0.22, 1, 0.36, 1] }}
            />
            <span className="font-mono text-[13px] text-faint">{d.year}</span>
          </div>
        ))}
      </div>
      <p className="mt-6 text-[15px] text-muted">
        48% upgraded their claims tools in the past year. The rate held anyway.
      </p>
    </figure>
  );
}
