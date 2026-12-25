import { Fragment, type ReactNode } from "react";
import type { Block } from "./markup";
import Rich, { Formula } from "./Rich";

/** An answer as headings, paragraphs, lists and formulas. `label` says where a block comes from. */
export default function Answer({ of, label }: { of: Block[]; label: (b: Block) => ReactNode }) {
  const groups: Block[][] = [];   // list items that follow one another share one list
  for (const b of of) {
    const last = groups[groups.length - 1];
    if (last && b.style !== "text" && !b.heading && last[0]!.style === b.style) last.push(b); else groups.push([b]);
  }
  const body = (b: Block) => b.lines.map((l, i) => (
    <Fragment key={i}>
      <Rich of={l.text} />{i === b.lines.length - 1 && <>{" "}{label(b)}</>}{l.formula ? <Formula latex={l.formula} block /> : " "}
      {l.added && <span className="aside added" lang="en">Formula not in your notes</span>}
    </Fragment>
  ));
  return groups.map((g, i) => {
    const first = g[0]!, List = first.style === "step" ? "ol" : "ul";
    return (
      <Fragment key={i}>
        {first.heading && <h3><Rich of={first.heading} /></h3>}
        {first.style === "text" || g.length === 1 ? <p>{body(first)}</p> : <List>{g.map((b, k) => <li key={k}>{body(b)}</li>)}</List>}
      </Fragment>
    );
  });
}
