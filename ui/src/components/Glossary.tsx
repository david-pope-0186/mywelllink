// Explains acronyms on hover and keyboard focus (PLAN 7.1 "plain language").
import { Fragment, useMemo } from "react";
import { useGlossary } from "../data";

function escape(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function Explained({ text }: { text: string | null | undefined }) {
  const glossary = useGlossary();
  const { re, defs } = useMemo(() => {
    const defs = new Map<string, string>();
    for (const g of glossary ?? []) if (g.acronym) defs.set(g.acronym, `${g.term}${g.definition ? `: ${g.definition}` : ""}`);
    const keys = [...defs.keys()].sort((a, b) => b.length - a.length).map(escape);
    return { re: keys.length ? new RegExp(`(?<![\\w-])(${keys.join("|")})(?![\\w-])`, "g") : null, defs };
  }, [glossary]);

  if (!text) return null;
  if (!re) return <>{text}</>;
  const seen = new Set<string>(); // explain each acronym once per block
  const parts = text.split(re);
  return (
    <>
      {parts.map((p, i) => {
        if (i % 2 === 1 && defs.has(p) && !seen.has(p)) {
          seen.add(p);
          return (
            <abbr key={i} title={defs.get(p)} tabIndex={0} className="cursor-help underline decoration-dotted underline-offset-4">
              {p}
            </abbr>
          );
        }
        return <Fragment key={i}>{p}</Fragment>;
      })}
    </>
  );
}
