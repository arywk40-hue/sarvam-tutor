/** Splits text such as "w^* = (X^T X)^-1 X^T y" into plain, raised and lowered parts. Names such as max_len stay as they are. */
export interface Piece { text: string; kind: "plain" | "sup" | "sub" }

// x^2, X^T, w^*, e^(x + 1) | y_i, f_w, w_(t+1)
const SCRIPT = /\^(?:\(([^()]*)\)|([-+−]?\d+|[*′⊤†]|[A-Za-z](?![A-Za-z])))|_(?:\(([^()]*)\)|(\d+|[A-Za-z])(?![A-Za-z0-9_]))/g;

/** What stands in front decides: a power needs something to stand on, an index a single letter or a closing bracket.
 * (Checked here and not with a lookbehind, which Safari before 16.4 cannot read.) */
const carries = (before: string, up: boolean) =>
  up ? /[^\s^_]$/.test(before) : /[)\]}‖|∑∏]$/.test(before) || /(?:^|[^A-Za-z0-9_])[A-Za-z\u0370-\u03ff]$/.test(before);

export function pieces(text: string): Piece[] {
  const out: Piece[] = [];
  let at = 0;
  for (const m of text.matchAll(SCRIPT)) {
    const up = m[0].startsWith("^");
    if (!carries(text.slice(0, m.index), up)) continue;
    if (m.index > at) out.push({ text: text.slice(at, m.index), kind: "plain" });
    out.push({ text: m[1] ?? m[2] ?? m[3] ?? m[4] ?? "", kind: up ? "sup" : "sub" });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ text: text.slice(at), kind: "plain" });
  return out;
}
