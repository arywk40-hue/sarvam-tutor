import { expect, test } from "vitest";
import type { Card } from "./cards";
import { joinTurns } from "./chats";
import { joinNotes, type Bundle } from "./memory";
import type { Doubt } from "./api";
import { mergeProgress } from "./progress";

const turn = (id: string) => ({ id }) as Doubt;
const card = (id: string, step: number, due: number) => ({ id, step, due }) as Card;
const notes = (cards: Card[], more: Partial<Bundle["content"]> = {}): Bundle["content"] => ({ name: "n", url: "", language: "en", progress: {}, cards, summary: null, ...more });

test("a chat used on two devices keeps every turn once", () => {
  expect(joinTurns([turn("a"), turn("b")], [turn("a"), turn("c")]).map((t) => t.id)).toEqual(["a", "b", "c"]);
  expect(joinTurns([], [turn("a")])).toHaveLength(1);
});

test("revision questions of two devices are joined, and the better known one counts", () => {
  const joined = joinNotes(notes([card("a", 2, 9), card("b", 0, 1)]), notes([card("a", 0, 1), card("b", 3, 20), card("c", 0, 2)]));
  expect(joined.cards.map((c) => [c.id, c.step])).toEqual([["c", 0], ["a", 2], ["b", 3]]);
});

test("answers of two devices are added up, and a device is never counted twice", () => {
  const row = (page: number, answers: number, score: number) => ({ page, topic: "t", answers, score });
  const before = { phone: [row(1, 2, 1)], laptop: [row(1, 1, 0)] };
  const joined = joinNotes(notes([], { progress: { ...before, phone: [row(1, 3, 1)] } }), notes([], { progress: { ...before, laptop: [row(1, 1, 0), row(4, 2, 0.5)] } }));
  expect(mergeProgress(...Object.values(joined.progress))).toEqual([row(4, 2, 0.5), row(1, 4, 0.75)]);
  expect(joinNotes(joined, joined).progress).toEqual(joined.progress);
  expect(Object.keys(joined.progress)).toEqual(["laptop", "phone"]);   // one order, or the devices would sync for ever
});

test("a plan for the same day keeps what either device covered", () => {
  const plan = (ready: string, done: number[], days: number) => ({ ready, done, days, topics: [], today: null });
  const join = (a: ReturnType<typeof plan>, b: ReturnType<typeof plan>) => joinNotes(notes([], { plan: a }), notes([], { plan: b })).plan;
  expect(join(plan("2027-01-02", [2, 3], 1), plan("2027-01-02", [3, 5], 2))).toMatchObject({ done: [2, 3, 5], days: 2 });
  expect(join(plan("2027-01-02", [2], 1), plan("2027-02-01", [9], 1))).toMatchObject({ ready: "2027-01-02", done: [2] });
});
