import { expect, test } from "vitest";
import { readError } from "./api";
import { bboxToRect, columns, fitScale, joinMarks, uniqueBoxes } from "./bbox";

test("scales a box from PDF points to pixels", () => {
  expect(bboxToRect([10, 20, 30, 50], 2)).toEqual({ left: 20, top: 40, width: 40, height: 60 });
});
test("fits a page to its container with a readable minimum", () => {
  expect(fitScale(600, 300)).toBe(0.5);
  expect(fitScale(600, 0)).toBe(0.3);
});
test("draws a repeated box once", () => {
  expect(uniqueBoxes([[1, 2, 3, 4], [1, 2, 3, 4], [5, 6, 7, 8]])).toHaveLength(2);
});
test("reads our error format and survives a non-JSON reply", async () => {
  const ours = new Response(JSON.stringify({ error: { code: "no_credits", message: "No credits" } }), { status: 402 });
  expect((await readError(ours)).message).toBe("No credits");
  expect((await readError(new Response("<html>", { status: 502 }))).code).toBe("server");
});
test("a sentence behind two points is marked once, and as close when only one was said", () => {
  const same = [[1, 2, 3, 4]], other = [[5, 6, 7, 8]];
  expect(joinMarks([{ n: 1, status: "covered", boxes: same }, { n: 2, status: "missed", boxes: same }, { n: 3, status: "missed", boxes: other }]))
    .toEqual([{ ns: [1, 2], status: "partial", boxes: same, left: 1 }, { ns: [3], status: "missed", boxes: other, left: 5 }]);
});
test("the numbers of close lines stand side by side", () => {
  expect(columns([10, 20, 30, 100], 22)).toEqual([0, 1, 2, 0]);
  expect(columns([10, 25, 40], 22)).toEqual([0, 1, 0]);
});
