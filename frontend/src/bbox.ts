// Adapted from the earlier project's frontend/src/bbox.ts (see REUSED.md).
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

/** Two points often quote the same block: draw each box once. */
export function uniqueBoxes(boxes: number[][]): number[][] {
  return [...new Map(boxes.map((b) => [b.join(), b])).values()];
}
