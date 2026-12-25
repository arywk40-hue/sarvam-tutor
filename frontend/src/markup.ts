import type { Said } from "./api";

/** An answer's text as the tutor writes it: $x_i$ is a formula and **word** is bold. */
export type Part = { kind: "text" | "math" | "bold"; text: string };

const MARKUP = /\$(?![\s$])([^$\n]{1,300}?)\$(?![\d$])|\*\*(\S(?:.*?\S)?)\*\*/g;

export function parts(text: string): Part[] {
  const out: Part[] = [];
  let at = 0;
  for (const m of text.matchAll(MARKUP)) {
    if (m[1] && /\s$/.test(m[1])) continue;   // "$5 and $10" is money
    if (m.index > at) out.push({ kind: "text", text: text.slice(at, m.index) });
    out.push(m[1] ? { kind: "math", text: m[1] } : { kind: "bold", text: m[2]! });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ kind: "text", text: text.slice(at) });
  return out;
}

export interface Line { text: string; formula: string; added?: boolean }
/** Statements in a row that come from the same place read as one paragraph and carry one label. */
export interface Block { heading: string; style: Said["style"]; lines: Line[]; from: Said; boxes: number[][] }

export function blocks(statements: Said[], texts: string[], headings: string[]): Block[] {
  const out: Block[] = [];
  statements.forEach((s, i) => {
    const line = { text: texts[i] ?? s.text, formula: s.formula ?? "", ...(s.formula_added && { added: true }) }, heading = headings[i] ?? s.heading ?? "", style = s.style ?? "text";
    const last = out[out.length - 1];
    if (last && !heading && style === "text" && last.style === "text" && last.from.origin === s.origin && last.from.page === s.page && last.lines.length < 2) {
      last.lines.push(line); last.boxes = [...last.boxes, ...s.boxes];
    } else out.push({ heading, style, lines: [line], from: s, boxes: s.boxes });
  });
  return out;
}

const SIGNS: Record<string, string> = { times: "×", cdot: "·", alpha: "α", beta: "β", eta: "η", theta: "θ", lambda: "λ", mu: "μ", rho: "ρ", sigma: "σ", Omega: "Ω", Delta: "Δ", partial: "∂", nabla: "∇", sum: "∑", leq: "≤", geq: "≥", neq: "≠", approx: "≈", infty: "∞", rightarrow: "→", to: "→", quad: " ", left: "", right: "", ",": " ", "|": "‖" };

/** A formula in plain characters: what is copied, and what is shown if a formula cannot be drawn. */
export const plain = (latex: string) => {
  let t = latex, before = "";
  while (t !== before) {
    before = t;
    t = t.replace(/\\(?:text|mathrm|mathbf|operatorname)\{([^{}]*)\}/g, "$1").replace(/\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}/g, "($1)/($2)").replace(/\\sqrt\{([^{}]*)\}/g, "√($1)")
      .replace(/([\^_])\{([^{}])\}/g, "$1$2").replace(/([\^_])\{([^{}\\]*)\}/g, "$1($2)");
  }
  return t.replace(/\\([a-zA-Z]+|[,|])/g, (_, name: string) => SIGNS[name] ?? name).replace(/\(([A-Za-z0-9]|[A-Za-z]_[A-Za-z0-9])\)\//g, "$1/").replace(/\/\(([A-Za-z0-9]|[A-Za-z]_[A-Za-z0-9])\)/g, "/$1").replace(/[\\{}]/g, "").replace(/\s+/g, " ").trim();
};

export const readable = (text: string) => parts(text).map((p) => (p.kind === "math" ? plain(p.text) : p.text)).join("");

/** The whole answer as text for the clipboard. */
export function copyText(all: Block[]): string {
  let step = 0;
  return all.map((b) => {
    step = b.style === "step" ? step + 1 : 0;
    const mark = b.style === "bullet" ? "• " : b.style === "step" ? `${step}. ` : "";
    const body = b.lines.map((l) => readable(l.text) + (l.formula ? `\n${plain(l.formula)}\n` : " ")).join("").trim();
    return `${b.heading ? `${b.heading}\n` : ""}${mark}${body}${b.from.page ? ` (page ${b.from.page})` : ""}`;
  }).join("\n\n");
}
