// Adapted from the earlier project's frontend/src/bbox.ts (see REUSED.md).
import type { Status } from "./api";
// Boxes are PDF points with the origin at the page's top-left, the same as the PDF.js viewport.

export interface Rect { left: number; top: number; width: number; height: number }

/** CSS rectangle (px) for a box [x0, y0, x1, y1] in points at `scale` px per point. */
export function bboxToRect(bbox: number[], scale: number): Rect {
  const [x0, y0, x1, y1] = bbox;
  return { left: x0 * scale, top: y0 * scale, width: (x1 - x0) * scale, height: (y1 - y0) * scale };
}

/** Scale that makes a page `pageWidthPts` wide fill `containerPx`, never below a readable minimum. */
export function fitScale(pageWidthPts: number, containerPx: number, min = 0.3): number {
  return Math.max(min, containerPx / pageWidthPts);
}

/** A point of an answer, with where it stands on the page and whether the student said it. */
export interface Mark { n: number; status: Status; boxes: number[][] }
/** Two points can come from the same sentence. It is drawn once, with both numbers, and as "close" when only one of them was said. */
export function joinMarks(marks: Mark[]): { ns: number[]; status: Status; boxes: number[][] }[] {
  const at = new Map<string, { ns: number[]; status: Status; boxes: number[][] }>();
  for (const m of marks) {
    const key = JSON.stringify(m.boxes), same = at.get(key);
    if (same) { same.ns.push(m.n); if (same.status !== m.status) same.status = "partial"; }
    else at.set(key, { ns: [m.n], status: m.status, boxes: m.boxes });
  }
  return [...at.values()];
}

/** Two points often quote the same block: draw each box once. */
export function uniqueBoxes(boxes: number[][]): number[][] {
  return [...new Map(boxes.map((b) => [b.join(), b])).values()];
}
