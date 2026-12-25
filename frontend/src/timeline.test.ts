import { expect, test } from "vitest";
import { captionAt, captions, GAP, sceneAt, silentLength, timeline } from "./timeline";

test("scenes follow each other with a pause", () => {
  const { scenes, total } = timeline([2, 3]);
  expect(scenes[1]!.start).toBeCloseTo(2 + GAP);
  expect(total).toBeCloseTo(5 + 2 * GAP);
  expect([0, 2.1, 2.8, 99].map((t) => sceneAt(scenes, t))).toEqual([0, 0, 1, 1]);
});

test("captions keep every word and stay short", () => {
  const text = "During aerobic respiration the pyruvate is broken down completely into carbon dioxide and water, which releases far more energy than the anaerobic pathway can.";
  const parts = captions(text);
  expect(parts.join(" ")).toBe(text);
  expect(parts.length).toBeGreaterThan(1);
  expect(Math.max(...parts.map((p) => p.length))).toBeLessThanOrEqual(84);
});

test("captions follow the voice", () => {
  const parts = ["aaaa", "bbbbbbbbbbbb"];
  expect([0, 0.9, 1.1, 4, 9].map((t) => captionAt(parts, 4, t)[0])).toEqual(["a", "a", "b", "b", "b"]);
  expect(silentLength("hi")).toBe(3);
});
