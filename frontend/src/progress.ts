import type { Progress } from "./api";

/** Joins two progress reports about the same notes: one row for each page, weakest first. */
export function mergeProgress(a: Progress[], b: Progress[]): Progress[] {
  const rows = new Map<number, Progress>();
  for (const r of [...a, ...b]) {
    const old = rows.get(r.page);
    const answers = r.answers + (old?.answers ?? 0);
    rows.set(r.page, { page: r.page, topic: r.topic, answers, score: (r.score * r.answers + (old ? old.score * old.answers : 0)) / answers });
  }
  return [...rows.values()].sort((x, y) => x.score - y.score || x.page - y.page);
}
