import type { Progress } from "./api";

/** Joins progress reports about the same notes: one row for each page, weakest first. */
export function mergeProgress(...reports: Progress[][]): Progress[] {
  const rows = new Map<number, Progress>();
  for (const r of reports.flat()) {
    const old = rows.get(r.page);
    const answers = r.answers + (old?.answers ?? 0);
    rows.set(r.page, { page: r.page, topic: r.topic, answers, score: (r.score * r.answers + (old ? old.score * old.answers : 0)) / answers });
  }
  return [...rows.values()].sort((x, y) => x.score - y.score || x.page - y.page);
}

/** Progress of each device that studied these notes. A device only ever adds to its own, so its longer report is its newer one. */
export type ByDevice = Record<string, Progress[]>;
const answers = (rows: Progress[]) => rows.reduce((n, r) => n + r.answers, 0);
export function joinDevices(a: ByDevice, b: ByDevice): ByDevice {
  const joined: ByDevice = {};
  for (const id of [...new Set([...Object.keys(a), ...Object.keys(b)])].sort()) joined[id] = answers(b[id] ?? []) > answers(a[id] ?? []) ? b[id] : a[id] ?? b[id];
  return joined;
}
