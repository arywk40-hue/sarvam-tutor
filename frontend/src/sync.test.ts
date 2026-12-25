import { expect, test } from "vitest";
import type { Card } from "./cards";
import { joinTurns } from "./chats";
import { joinNotes, type Bundle } from "./memory";
import type { Doubt } from "./api";

const turn = (id: string) => ({ id }) as Doubt;
const card = (id: string, step: number, due: number) => ({ id, step, due }) as Card;
const notes = (cards: Card[], more: Partial<Bundle["content"]> = {}): Bundle["content"] => ({ name: "n", url: "", language: "en", earlier: [], latest: [], cards, summary: null, ...more });

test("a chat used on two devices keeps every turn once", () => {
  expect(joinTurns([turn("a"), turn("b")], [turn("a"), turn("c")]).map((t) => t.id)).toEqual(["a", "b", "c"]);
  expect(joinTurns([], [turn("a")])).toHaveLength(1);
});

test("revision questions of two devices are joined, and the better known one counts", () => {
  const joined = joinNotes(notes([card("a", 2, 9), card("b", 0, 1)]), notes([card("a", 0, 1), card("b", 3, 20), card("c", 0, 2)]));
  expect(joined.cards.map((c) => [c.id, c.step])).toEqual([["c", 0], ["a", 2], ["b", 3]]);
});
