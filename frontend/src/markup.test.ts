import katex from "katex";
import { expect, test } from "vitest";
import type { Said } from "./api";
import { blocks, copyText, parts, plain, readable } from "./markup";

const said = (text: string, more: Partial<Said> = {}): Said => ({ text, origin: "page", page: 1, quote: "", boxes: [[0, 0, 1, 1]], heading: "", style: "text", formula: "", ...more });
const lay = (all: Said[]) => blocks(all, all.map((s) => s.text), all.map((s) => s.heading));

test("formulas and bold words are found, money is not", () => {
  expect(parts("The **weights** $w^*$ cost.").map((p) => p.kind)).toEqual(["text", "bold", "text", "math", "text"]);
  expect(parts("It costs $5 and $10 today.")).toHaveLength(1);
  expect(parts("$x_i$ और $y_i$").map((p) => p.kind)).toEqual(["math", "text", "math"]);
});

test("a formula that cannot be drawn is never shown as code", () => {
  expect(plain("w^* = (X^T X)^{-1} X^T y")).toBe("w^* = (X^T X)^(-1) X^T y");
  expect(plain("\\frac{1}{R} = \\frac{1}{R_1}")).toBe("1/R = 1/R_1");
  expect(plain("w_{t+1} = w_t - \\alpha \\frac{\\partial L}{\\partial w}")).toBe("w_(t+1) = w_t - α (∂ L)/(∂ w)");
  expect(readable("Here $\\eta$ is **small**.")).toBe("Here η is small.");
});

test("statements from one page become one paragraph with one label", () => {
  const all = lay([said("One."), said("Two."), said("Three.", { page: 2 }), said("Four.", { page: 2, heading: "Next" }), said("Five.", { style: "bullet" }), said("Six.", { style: "bullet" })]);
  expect(all.map((b) => b.lines.map((l) => l.text).join(" "))).toEqual(["One. Two.", "Three.", "Four.", "Five.", "Six."]);
  expect(all[0]!.boxes).toHaveLength(2);
});

test("an answer from before this version still shows", () => {
  const old = { text: "Old.", origin: "page", page: 3, quote: "", boxes: [] } as unknown as Said;
  expect(blocks([old], ["Old."], [])[0]).toMatchObject({ heading: "", style: "text", lines: [{ text: "Old.", formula: "" }] });
});

test("copied text reads well on its own", () => {
  expect(copyText(lay([said("Use this:", { formula: "V = I R" }), said("Add.", { style: "step", page: 2 }), said("Divide.", { style: "step", page: 2 })])))
    .toBe("Use this:\nV = I R (page 1)\n\n1. Add. (page 2)\n\n2. Divide. (page 2)");
});

test.each(["w_{t+1} = w_t - \\alpha \\frac{\\partial L}{\\partial w} \\bigg|_{w_t}", "L(w) = \\frac{1}{N} \\sum_{i=1}^{N} \\| f_w(x_i^0) - y_i^0 \\|_2^2", "6\\,\\Omega"])("KaTeX draws %s", (latex) => {
  expect(katex.renderToString(latex, { displayMode: true, strict: "ignore" })).toContain("katex-html");
});

test("a formula the notes do not have is marked on its own", () => {
  expect(lay([said("Words.", { formula: "a = b", formula_added: true })])[0]!.lines[0]).toEqual({ text: "Words.", formula: "a = b", added: true });
});
