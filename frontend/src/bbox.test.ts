import { expect, test } from "vitest";
import { readError } from "./api";
import { bboxToRect, fitScale, uniqueBoxes } from "./bbox";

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
