import { expect, test } from "vitest";
import { mergeProgress } from "./progress";

test("answers from before and after a restart count equally", () => {
  const before = [{ page: 2, topic: "Lungs", answers: 3, score: 1 }, { page: 5, topic: "Heart", answers: 1, score: 0.5 }];
  const after = [{ page: 2, topic: "Lungs", answers: 1, score: 0 }, { page: 9, topic: "Plants", answers: 1, score: 0 }];
  expect(mergeProgress(before, after)).toEqual([
    { page: 9, topic: "Plants", answers: 1, score: 0 }, { page: 5, topic: "Heart", answers: 1, score: 0.5 }, { page: 2, topic: "Lungs", answers: 4, score: 0.75 }]);
  expect(mergeProgress([], [])).toEqual([]);
});
