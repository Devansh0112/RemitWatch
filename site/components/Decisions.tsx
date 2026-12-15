import { SourceLink } from "@/components/Links";
import { Reveal } from "@/components/Reveal";
import { Section } from "@/components/Section";
import { LINKS } from "@/lib/links";

const decisions = [
  {
    title: "A span on every value",
    chose: "Every extracted value carries its own span.",
    over: "Plain values plus a separate list of spans, or no spans and spot checks by hand.",
    why: "With the span on the value, the schema itself refuses a value without proof.",
    href: `${LINKS.schema}#how-proof-is-attached-to-extracted-values`,
    doc: "remittance-schema.md",
  },
  {
    title: "The model quotes, code counts",
    chose: "The model copies text and names its line. Code finds the positions.",
    over: "The model returns character positions itself, or the API's citation feature.",
    why: "Models are good at copying text and bad at counting characters.",
    href: `${LINKS.extraction}#how-each-value-gets-its-span`,
    doc: "extraction-service.md",
  },
  {
    title: "Remarks on the line",
    chose: "Remark codes sit on the line, beside the adjustments, as in X12.",
    over: "Remark codes stored inside the adjustment they seem to explain.",
    why: "The page never says which adjustment a remark belongs to, and no span could prove a guess.",
    href: `${LINKS.schema}#where-remark-codes-sit`,
    doc: "remittance-schema.md",
  },
  {
    title: "Blank is not zero",
    chose: "A field the page leaves empty is stored as blank.",
    over: "Fill in a value and record why, or send every EOB with a blank to review.",
    why: "Filling in values the document never stated is exactly what RemitWatch exists to prevent.",
    href: `${LINKS.schema}#fields-the-eob-does-not-print`,
    doc: "remittance-schema.md",
  },
  {
    title: "Review one line at a time",
    chose: "Only the line that fails goes to review. The rest go on to the matcher.",
    over: "Send the whole EOB to review when any line fails.",
    why: "A billing team wants the good lines worked now, not held up by one bad line.",
    href: `${LINKS.schema}#how-much-goes-to-review`,
    doc: "remittance-schema.md",
  },
  {
    title: "Patient ID only",
    chose: "The schema stores a patient ID like PT-027 and never the name.",
    over: "Store the name so a screen can show it directly.",
    why: "Finding a denial needs codes and amounts, not a name. A name never stored cannot leak.",
    href: `${LINKS.schema}#patient-names`,
    doc: "remittance-schema.md",
  },
];

export function Decisions() {
  return (
    <Section
      id="decisions"
      eyebrow="05 / Design decisions"
      title="Every choice weighed in the open."
      intro={<p>Each design doc lists the options we weighed, with pros and cons, and why one won.</p>}
      source={[
        { href: `${LINKS.schema}#alternatives-considered`, label: "remittance-schema.md" },
        { href: `${LINKS.extraction}#alternatives-considered`, label: "extraction-service.md" },
      ]}
    >
      {/* Desktop. One comparison table. */}
      <Reveal className="card hidden overflow-hidden lg:block">
        <table className="w-full text-left text-[15px] leading-7">
          <caption className="sr-only">Design decisions, what we chose, what we chose it over, and why</caption>
          <thead>
            <tr className="border-b border-white/[0.08] font-mono text-xs uppercase tracking-[0.1em] text-faint">
              <th scope="col" className="w-[16%] px-5 py-4 font-normal">Decision</th>
              <th scope="col" className="w-[24%] px-5 py-4 font-normal text-accent">We chose</th>
              <th scope="col" className="w-[24%] px-5 py-4 font-normal">Instead of</th>
              <th scope="col" className="w-[24%] px-5 py-4 font-normal">Why</th>
              <th scope="col" className="w-[12%] px-5 py-4 font-normal">Source</th>
            </tr>
          </thead>
          <tbody>
            {decisions.map((d) => (
              <tr key={d.title} className="border-t border-white/[0.05] align-top transition-colors hover:bg-white/[0.02]">
                <th scope="row" className="px-5 py-4 font-semibold tracking-tight text-fg">
                  {d.title}
                </th>
                <td className="px-5 py-4 text-fg">{d.chose}</td>
                <td className="px-5 py-4 text-muted">{d.over}</td>
                <td className="px-5 py-4 text-muted">{d.why}</td>
                <td className="whitespace-nowrap px-5 py-4">
                  <SourceLink href={d.href}>{d.doc.startsWith("remittance") ? "schema doc" : "extraction doc"}</SourceLink>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Reveal>

      {/* Mobile and tablet. One expandable row per decision. */}
      <div className="space-y-3 lg:hidden">
        {decisions.map((d, i) => (
          <Reveal key={d.title} delay={(i % 3) * 0.05}>
            <details className="card group p-5 open:border-accent/30">
              <summary className="flex cursor-pointer list-none items-start justify-between gap-4 [&::-webkit-details-marker]:hidden">
                <span>
                  <span className="block font-semibold tracking-tight text-fg">{d.title}</span>
                  <span className="mt-1 block text-[15px] leading-7 text-muted">{d.chose}</span>
                </span>
                <span
                  aria-hidden="true"
                  className="mt-1 shrink-0 font-mono text-lg leading-none text-accent transition-transform group-open:rotate-45"
                >
                  +
                </span>
              </summary>
              <dl className="mt-4 space-y-3 border-t border-white/[0.06] pt-4 text-[15px] leading-7">
                <div>
                  <dt className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Instead of</dt>
                  <dd className="mt-1 text-muted">{d.over}</dd>
                </div>
                <div>
                  <dt className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Why</dt>
                  <dd className="mt-1 text-muted">{d.why}</dd>
                </div>
              </dl>
              <div className="mt-4">
                <SourceLink href={d.href}>{d.doc}</SourceLink>
              </div>
            </details>
          </Reveal>
        ))}
      </div>
    </Section>
  );
}
