import type { Progress } from "./api";

/** A page worth studying, with its heading if it has one. */
export interface Topic { page: number; title: string }
/** Dates are days in the student's own time zone, written as 2026-12-31. */
export interface Plan {
  ready: string;             // the day of the exam, or the day the student wants to be ready
  topics: Topic[];
  done: number[];            // pages of the days that were finished
  days: number;              // how many days were finished
  today: Today | null;
}
/** Fixed when the day starts, so finishing a page does not add another one to the same day. */
export interface Today { date: string; pages: number[]; before: Record<number, number>; read: boolean }
export interface Ahead { date: string; kind: "study" | "revise" | "mock" | "exam"; topics: Topic[] }

const KNOWN = 0.5;           // a page with less than half of the marks stays in the plan
const QUESTIONS = 3;         // one viva is enough for up to six pages, then an answer on half of them
const DAY = 86_400_000;

const two = (n: number) => String(n).padStart(2, "0");
export const dayOf = (at: number) => { const d = new Date(at); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`; };
const noon = (day: string) => Date.UTC(+day.slice(0, 4), +day.slice(5, 7) - 1, +day.slice(8, 10), 12);   // no clock change can move noon to another day
export const daysTo = (from: string, to: string) => Math.round((noon(to) - noon(from)) / DAY);
export const addDays = (day: string, n: number) => new Date(noon(day) + n * DAY).toISOString().slice(0, 10);
export const isDay = (day: string) => /^\d{4}-\d{2}-\d{2}$/.test(day) && addDays(day, 0) === day;

/** Days that bring new pages. The last one before the exam is for a mock paper, unless there are too few. */
const studyDays = (left: number) => (left >= 3 ? left - 1 : left);

const answersOn = (rows: Progress[], page: number) => rows.find((r) => r.page === page)?.answers ?? 0;
export function learnt(plan: Plan, rows: Progress[], page: number): boolean {
  const row = rows.find((r) => r.page === page);
  return row ? row.score >= KNOWN : plan.done.includes(page);
}
export const answered = (t: Today, rows: Progress[]) => t.pages.filter((p) => answersOn(rows, p) > (t.before[p] ?? 0)).length;
/** The pages of today, those without an answer first. */
export const toAsk = (t: Today, rows: Progress[]) => [...t.pages].sort((a, b) => +(answersOn(rows, a) > (t.before[a] ?? 0)) - +(answersOn(rows, b) > (t.before[b] ?? 0)));
export const needed = (t: Today) => Math.min(t.pages.length, Math.max(QUESTIONS, Math.ceil(t.pages.length / 2)));
export const finished = (t: Today, rows: Progress[]) => t.pages.length > 0 && answered(t, rows) >= needed(t);

const share = (topics: Topic[], days: number) => topics.slice(0, Math.ceil(topics.length / Math.max(1, days)));

/** The plan with today's work counted, if it is finished. */
const closed = (plan: Plan, rows: Progress[]): Plan => (plan.today && finished(plan.today, rows)
  ? { ...plan, done: [...new Set([...plan.done, ...plan.today.pages])], days: plan.days + 1, today: null } : plan);
/** What to show next to the bar. A page of today that went badly is not learnt, also when the day is finished. */
export function soFar(plan: Plan, rows: Progress[]) {
  const now = closed(plan, rows);
  return { pages: now.topics.filter((t) => learnt(now, rows, t.page)).length, days: now.days };
}

/** The plan for this day. A day that was missed is spread over the days that are left. Returns the same object when nothing changed. */
export function planFor(plan: Plan, rows: Progress[], date: string): Plan {
  if (plan.today?.date === date) return plan;
  const next = closed(plan, rows);
  const left = daysTo(date, plan.ready);
  const pages = left < 1 ? [] : share(next.topics.filter((t) => !learnt(next, rows, t.page)), studyDays(left)).map((t) => t.page);
  return { ...next, today: { date, pages, before: Object.fromEntries(pages.map((p) => [p, answersOn(rows, p)])), read: false } };
}

export const newPlan = (ready: string, topics: Topic[], rows: Progress[], date: string): Plan => planFor({ ready, topics, done: [], days: 0, today: null }, rows, date);

/** Another date, or more pages after a scan was read: today is planned again, and what is learnt stays learnt. */
export function replan(plan: Plan, change: Partial<Pick<Plan, "ready" | "topics">>, rows: Progress[], date: string): Plan {
  return planFor({ ...closed(planFor(plan, rows, date), rows), ...change, today: null }, rows, date);
}

/** Every day after today, up to the exam. */
export function ahead(plan: Plan, rows: Progress[], date: string): Ahead[] {
  const total = daysTo(date, plan.ready);
  const now = closed(plan, rows);   // a weak page of a finished day comes back tomorrow
  let rest = now.topics.filter((t) => !learnt(now, rows, t.page) && !now.today?.pages.includes(t.page));
  const days: Ahead[] = [];
  for (let n = 1; n < total; n++) {
    const left = total - n, last = left === 1 && total >= 3;
    const topics = last ? [] : share(rest, total >= 3 ? left - 1 : left);
    rest = rest.slice(topics.length);
    days.push({ date: addDays(date, n), kind: last ? "mock" : topics.length ? "study" : "revise", topics });
  }
  if (total > 0) days.push({ date: plan.ready, kind: "exam", topics: [] });
  return days;
}

/** "page 4", "pages 4 to 6", "pages 2, 5 and 9" */
export function pagesText(pages: number[]): string {
  const p = [...pages].sort((a, b) => a - b);
  if (p.length === 1) return `page ${p[0]}`;
  if (p.length > 2 && p[p.length - 1] - p[0] === p.length - 1) return `pages ${p[0]} to ${p[p.length - 1]}`;
  if (p.length > 6) return `${p.length} pages from ${p[0]} to ${p[p.length - 1]}`;
  return `pages ${p.slice(0, -1).join(", ")} and ${p[p.length - 1]}`;
}
export const titles = (topics: Topic[]) => [...new Set(topics.map((t) => t.title).filter(Boolean))];
