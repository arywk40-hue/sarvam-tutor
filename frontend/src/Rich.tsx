import "katex/dist/katex.min.css";
import katex from "katex";
import { useMemo } from "react";
import { parts, plain } from "./markup";
import { Words } from "./Words";

/** One formula, drawn like in a textbook. A formula that KaTeX cannot read is shown in plain characters, never as code. */
export function Formula({ latex, block = false }: { latex: string; block?: boolean }) {
  const html = useMemo(() => {
    try { return katex.renderToString(latex, { displayMode: block, strict: "ignore", trust: false, maxSize: 10, maxExpand: 200 }); } catch { return null; }
  }, [latex, block]);
  if (html === null) return <span className={block ? "equation" : undefined}><Words of={plain(latex)} /></span>;
  return <span className={block ? "equation" : "inline"} dangerouslySetInnerHTML={{ __html: html }} />;   // KaTeX escapes the text, and trust is off
}

export default function Rich({ of }: { of: string }) {
  return parts(of).map((p, i) => p.kind === "math" ? <Formula key={i} latex={p.text} /> : p.kind === "bold" ? <strong key={i}><Words of={p.text} /></strong> : <Words key={i} of={p.text} />);
}
