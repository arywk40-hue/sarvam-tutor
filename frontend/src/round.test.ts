import { expect, test } from "vitest";
import type { Grade, Question, Status } from "./api";
import { mains, result, rounds } from "./round";

const turn = (id: string, page: number, score?: number | null, follow_up = false, statuses: Status[] = []) => ({
  q: { id, page, topic: `t${id}`, question: "q", language: "en", follow_up } as Question,
  grade: score === undefined ? null : { page, score, feedback: "", points: statuses.map((status, i) => ({ status, point: `${id}${i}`, page, quote: "", boxes: [] })) } as Grade,
});

test("three questions make a viva, and a follow-up stays with its question", () => {
  const all = [turn("a", 1, 1), turn("b", 2, 0), turn("b2", 2, 1, true), turn("c", 3, 0), turn("c2", 3, 1, true), turn("d", 4)];
  expect(rounds(all).map((r) => r.map((a) => a.q.id))).toEqual([["a", "b", "b2", "c", "c2"], ["d"]]);
  expect(rounds(all).map(mains)).toEqual([3, 1]);
  expect(rounds([])).toEqual([]);
});

test("the result averages the marked answers and names what to practise", () => {
  const r = result([turn("a", 1, 1, false, ["covered"]), turn("b", 2, 0.5, false, ["partial", "covered", "missed", "unclear"]), turn("c", 3)]);
  expect(r).toMatchObject({ score: 0.75, weakest: 2, missed: [{ page: 2, point: "b0" }, { page: 2, point: "b2" }] });
  expect(r.rows.map((x) => x.answered)).toEqual([true, true, false]);
});

test("an answer that could not be marked does not count as zero", () => {
  expect(result([turn("a", 1, null), turn("b", 2, 1)])).toMatchObject({ score: 1, weakest: null });
  expect(result([turn("a", 1)])).toMatchObject({ score: null, weakest: null, missed: [] });
});
