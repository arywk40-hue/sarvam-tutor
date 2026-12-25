import { describe, expect, it } from "vitest";
import type { Doubt } from "./api";
import { dayOf, newChat, talkOf, titleOf } from "./chats";

const turn = (question: string, text = "Because."): Doubt => ({ id: "a", question, language: "en", mode: "brief", found: true, partly: false,
  statements: [{ text, origin: "page", page: 1, quote: "", boxes: [], heading: "", style: "text", formula: "" }] });
const chat = (...questions: string[]) => newChat({ id: "d", name: "n.pdf" }, questions.map((q) => turn(q)));

describe("saved chats", () => {
  it("are named after the first question, cut at a word", () => {
    expect(titleOf(chat("Why  does it\nfail?", "And then?"))).toBe("Why does it fail?");
    const long = titleOf(chat("Explain how gradient descent works when the learning rate is far too large"));
    expect(long).toBe("Explain how gradient descent works when the learning rate is…");
  });
  it("say when they were used", () => {
    const now = new Date(2026, 11, 25, 0, 30).getTime();
    expect(dayOf(now - 60_000, now)).toBe("Today");
    expect(dayOf(now - 3_600_000, now)).toBe("Yesterday");
    expect(dayOf(new Date(2026, 11, 20, 12).getTime(), now)).toMatch(/20/);
  });
  it("send how they began and the latest part, not everything", () => {
    const sent = talkOf(chat(...Array.from({ length: 12 }, (_, i) => `Question ${i}`)).turns);
    expect(sent.map((s) => s.question)).toEqual(["Question 0", ...[5, 6, 7, 8, 9, 10, 11].map((i) => `Question ${i}`)]);
    expect(talkOf([turn("Why?", "x".repeat(5000))])[0].answer).toHaveLength(1500);
    expect(talkOf([])).toEqual([]);
  });
});
