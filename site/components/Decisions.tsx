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
    glyph: "[ 97 ]",
  },
  {
    title: "The model quotes, code counts",
    chose: "The model copies text and names its line. Code finds the positions.",
    over: "The model returns character positions itself, or the API's citation feature.",
    why: "Models are good at copying text and bad at counting characters.",
    href: `${LINKS.extraction}#how-each-value-gets-its-span`,
    doc: "extraction-service.md",
    glyph: "L10",
  },
  {
    title: "Remarks on the line",
    chose: "Remark codes sit on the line, beside the adjustments, as in X12.",
    over: "Remark codes stored inside the adjustment they seem to explain.",
    why: "The page never says which adjustment a remark belongs to, and no span could prove a guess.",
    href: `${LINKS.schema}#where-remark-codes-sit`,
    doc: "remittance-schema.md",
    glyph: "M80",
  },
  {
    title: "Blank is not zero",
    chose: "A field the page leaves empty is stored as blank.",
    over: "Fill in a value and record why, or send every EOB with a blank to review.",
    why: "Filling in values the document never stated is exactly what RemitWatch exists to prevent.",
    href: `${LINKS.schema}#fields-the-eob-does-not-print`,
    doc: "remittance-schema.md",
    glyph: "null",
  },
  {
    title: "Review one line at a time",
    chose: "Only the line that fails goes to review. The rest go on to the matcher.",
    over: "Send the whole EOB to review when any line fails.",
    why: "A billing team wants the good lines worked now, not held up by one bad line.",
    href: `${LINKS.schema}#how-much-goes-to-review`,
    doc: "remittance-schema.md",
    glyph: "line 2",
  },
  {
    title: "Patient ID only",
    chose: "The schema stores a patient ID like PT-027 and never the name.",
    over: "Store the name so a screen can show it directly.",
    why: "Finding a denial needs codes and amounts, not a name. A name never stored cannot leak.",
    href: `${LINKS.schema}#patient-names`,
    doc: "remittance-schema.md",
    glyph: "PT-027",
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
      <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
        {decisions.map((d, i) => (
          <Reveal key={d.title} delay={(i % 3) * 0.08} className="card group relative flex flex-col overflow-hidden p-6 transition-colors hover:border-accent/40">
            <div
              aria-hidden="true"
              className="absolute -right-8 -top-8 h-28 w-28 rounded-full bg-accent/0 blur-3xl transition-colors duration-500 group-hover:bg-accent/20"
            />
            <span className="relative w-fit rounded-md border border-accent/25 bg-accent/10 px-2 py-1 font-mono text-[13px] text-accent">
              {d.glyph}
            </span>
            <h3 className="relative mt-5 text-lg font-semibold tracking-tight text-fg">{d.title}</h3>
            <dl className="relative mt-4 space-y-4 text-[15px] leading-7">
              <div>
                <dt className="font-mono text-xs uppercase tracking-[0.1em] text-accent">Chosen</dt>
                <dd className="mt-1 text-fg">{d.chose}</dd>
              </div>
              <div>
                <dt className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Instead of</dt>
                <dd className="mt-1 text-muted">{d.over}</dd>
              </div>
              <div>
                <dt className="font-mono text-xs uppercase tracking-[0.1em] text-faint">Why</dt>
                <dd className="mt-1 text-muted">{d.why}</dd>
              </div>
            </dl>
            <div className="relative mt-auto pt-6">
              <SourceLink href={d.href}>{d.doc}</SourceLink>
            </div>
          </Reveal>
        ))}
      </div>
    </Section>
  );
}
