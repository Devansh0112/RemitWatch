import { Decisions } from "@/components/Decisions";
import { Footer } from "@/components/Footer";
import { Hero } from "@/components/Hero";
import { Nav } from "@/components/Nav";
import { Pipeline } from "@/components/Pipeline";
import { Problem } from "@/components/Problem";
import { ProofDemo } from "@/components/ProofDemo";
import { Results } from "@/components/Results";
import { Roadmap } from "@/components/Roadmap";
import { Safety } from "@/components/Safety";

export default function Home() {
  return (
    <>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-full focus:bg-accent focus:px-4 focus:py-2 focus:text-ink"
      >
        Skip to content
      </a>
      <Nav />
      <main id="main">
        <Hero />
        <Problem />
        <Pipeline />
        <ProofDemo />
        <Results />
        <Decisions />
        <Safety />
        <Roadmap />
      </main>
      <Footer />
    </>
  );
}
