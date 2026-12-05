// Glossary terms in a student text (docs/20): a dotted underline that opens the definition, in the words of the
// lesson's level. Shared by the tablet screens; the server sends only the terms taught at that level.
import { useState, type ReactNode } from "react";

export type GlossaryTerm = { term: string; def: string };

/** Glossary terms inside a text get a dotted underline and open their definition. */
export function withTerms(text: string, glossary: { term: string; def: string }[]): ReactNode[] {
  const terms = [...glossary].sort((a, b) => b.term.length - a.term.length);
  if (!terms.length) return [text];
  const re = new RegExp(`(${terms.map((g) => g.term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "g");
  const used = new Set<string>();
  return text.split(re).map((part, i) => {
    const g = terms.find((x) => x.term === part);
    if (!g || used.has(g.term)) return part;
    used.add(g.term);                     // one underline per term per text is enough
    return <Term key={i} word={part} term={g.term} def={g.def} />;
  });
}

/** Round 2, 5.6: an inline button, not <details>: a block element there swallowed the space after the
 * word ("לעומסהמכני") and broke the line before a comma. */
function Term({ word, term, def }: { word: string; term: string; def: string }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="term-w">
      <button type="button" className="term-b" aria-expanded={open} onClick={() => setOpen(!open)}>{word}</button>
      {open && <span className="tip-pop term-pop" role="note" onClick={() => setOpen(false)}><b>{term}:</b> {def}</span>}
    </span>
  );
}

