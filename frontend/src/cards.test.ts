import { expect, test } from "vitest";
import { addCards, due, mistakes, review, when, type NewCard } from "./cards";

const now = new Date(2026, 11, 24, 21, 30).getTime();
const day = (n: number) => new Date(2026, 11, 24 + n).getTime();
const q = (id: string, right: boolean): NewCard => ({ id, page: 1, topic: "t", question: "q", language: "en", boxes: [], options: ["a", "b"], answer: 0, explanation: "", points: [], right });

test("a mistake is due at once, a right answer tomorrow", () => {
  const cards = addCards([], [q("bad", false), q("good", true)], now);
  expect(due(cards, now).map((c) => c.id)).toEqual(["bad"]);
  expect(cards.find((c) => c.id === "good")).toMatchObject({ step: 1, due: day(1) });
  expect(mistakes(cards).map((c) => c.id)).toEqual(["bad"]);
});

test("gaps grow, stop at the longest, and a slip starts again", () => {
  let [c] = addCards([], [q("a", true)], now);
  const gaps = [];
  for (let i = 0; i < 6; i++) { const at = c.due; c = review(c, true, at); gaps.push(Math.round((c.due - at) / 86_400_000)); }
  expect(gaps).toEqual([3, 7, 16, 35, 35, 35]);
  expect(review(c, false, now)).toMatchObject({ step: 0, due: now });
});

test("going through a card early changes nothing, but getting it wrong does", () => {
  const [c] = addCards([], [q("a", true)], now);
  expect(review(c, true, now)).toEqual(c);
  expect(review(c, false, now).step).toBe(0);
});

test("the same question in a paper sat again keeps its history", () => {
  const first = addCards([], [q("a", true)], now);
  const second = addCards(first, [q("a", true)], day(1));
  expect(second).toHaveLength(1);
  expect(second[0]).toMatchObject({ step: 2, due: day(4) });
});

test("a full book drops the best known cards, not the mistakes", () => {
  const many = Array.from({ length: 299 }, (_, i) => q(`m${i}`, false));
  const cards = addCards([], [q("known", true), q("known2", true), ...many], now);
  expect(cards).toHaveLength(300);
  expect(mistakes(cards)).toHaveLength(299);
});

test("dates read naturally", () => {
  expect([now, day(1), day(3)].map((d) => when(d, now))).toEqual(["today", "tomorrow", "in 3 days"]);
});
