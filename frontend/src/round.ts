import type { Grade, Question } from "./api";

export const ROUND = 3;   // questions in one viva; follow-ups come on top

interface Turn { q: Question; grade: Grade | null }
export interface Result {
  score: number | null;   // the average of the marked answers, 0 to 1
  rows: { id: string; page: number; topic: string; score: number | null; answered: boolean }[];
  missed: { page: number; point: string }[];
  weakest: number | null;   // the page to practise next
}

/** Split the questions into vivas of three. A follow-up belongs to the viva of the question before it. */
export function rounds<T extends Turn>(asked: T[]): T[][] {
  const all: T[][] = [];
  let main = 0;
  for (const a of asked) {
    if (!a.q.follow_up && main++ % ROUND === 0) all.push([]);
    all[all.length - 1]?.push(a);
  }
  return all;
}

export const mains = (round: Turn[]) => round.filter((a) => !a.q.follow_up).length;

export function result(round: Turn[]): Result {
  const rows = round.map(({ q, grade }) => ({ id: q.id, page: q.page, topic: q.topic, score: grade?.score ?? null, answered: !!grade }));
  const marked = rows.filter((r) => r.score !== null);
  const low = marked.reduce<(typeof rows)[number] | null>((a, b) => (!a || b.score! < a.score! ? b : a), null);
  return {
    score: marked.length ? marked.reduce((sum, r) => sum + r.score!, 0) / marked.length : null,
    rows,
    missed: round.flatMap(({ q, grade }) => (grade?.points ?? []).filter((p) => p.status === "missed" || p.status === "partial").map((p) => ({ page: q.page, point: p.point }))),
    weakest: low && low.score! < 1 ? low.page : null,
  };
}
