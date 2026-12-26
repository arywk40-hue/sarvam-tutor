import { expect, test } from "vitest";
import type { Progress } from "./api";
import { addDays, ahead, answered, dayOf, daysTo, finished, isDay, needed, newPlan, pagesText, planFor, replan, soFar, titles, toAsk, type Topic } from "./plan";

const topics = (n: number): Topic[] => Array.from({ length: n }, (_, i) => ({ page: i + 2, title: `T${i + 2}` }));
const row = (page: number, score: number, answers = 1): Progress => ({ page, topic: "t", answers, score });
const D = "2026-12-26";

test("days are counted in the student's calendar, also over a new year and a clock change", () => {
  expect(daysTo("2026-12-26", "2027-01-02")).toBe(7);
  expect(daysTo("2026-03-28", "2026-03-30")).toBe(2);
  expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  expect(dayOf(new Date(2026, 11, 26, 23, 59).getTime())).toBe(D);
  expect([isDay("2027-02-28"), isDay("2027-02-30"), isDay(""), isDay("20270-1-1")]).toEqual([true, false, false, false]);
});

test("the pages are shared out, and the last day is a mock paper", () => {
  const p = newPlan(addDays(D, 5), topics(20), [], D);   // 5 days: 4 with new pages, 1 for the paper
  expect(p.today!.pages).toEqual([2, 3, 4, 5, 6]);
  const next = ahead(p, [], D);
  expect(next.map((d) => [d.kind, d.topics.length])).toEqual([["study", 5], ["study", 5], ["study", 5], ["mock", 0], ["exam", 0]]);
  expect(next.flatMap((d) => d.topics.map((t) => t.page))).toEqual(topics(20).slice(5).map((t) => t.page));   // nothing is left out or doubled
});

test("every page has a day, whatever the numbers are", () => {
  for (const n of [1, 2, 3, 7, 20, 61]) for (const days of [1, 2, 3, 4, 9, 40]) {
    const p = newPlan(addDays(D, days), topics(n), [], D);
    const all = [...p.today!.pages, ...ahead(p, [], D).flatMap((d) => d.topics.map((t) => t.page))];
    expect(all, `${n} pages, ${days} days`).toEqual(topics(n).map((t) => t.page));
  }
});

test("a day stays as it is until the next one", () => {
  const p = newPlan(addDays(D, 5), topics(8), [], D);
  expect(planFor(p, [row(2, 1), row(3, 1)], D)).toBe(p);
});

test("a missed day is spread over the days that are left", () => {
  const p = newPlan(addDays(D, 5), topics(12), [], D);
  expect(p.today!.pages).toHaveLength(3);
  const later = planFor(p, [], addDays(D, 2));   // two days gone, nothing done
  expect(later.today!.pages).toEqual([2, 3, 4, 5, 6, 7]);
  expect(later.days).toBe(0);
});

test("a finished day moves on, and a weak page comes back", () => {
  const p = newPlan(addDays(D, 4), topics(12), [], D);   // 4 pages a day
  const rows = [row(2, 1), row(3, 0.2), row(4, 0.5)];     // three answers finish the day, page 5 was only read
  expect(finished(p.today!, rows)).toBe(true);
  const next = planFor(p, rows, addDays(D, 1));
  expect(next).toMatchObject({ days: 1, done: [2, 3, 4, 5] });
  expect(next.today!.pages[0]).toBe(3);
  expect(next.today!.pages).not.toContain(5);
  expect(soFar(p, [])).toEqual({ pages: 0, days: 0 });
  expect(soFar(p, rows)).toEqual({ pages: 3, days: 1 });   // page 3 went badly
  expect(ahead(p, rows, D)[0].topics.map((t) => t.page)).toEqual([3, 6, 7, 8, 9]);
  expect(toAsk(p.today!, rows)).toEqual([5, 2, 3, 4]);
  expect(answered(next.today!, rows)).toBe(0);            // yesterday's answer does not tick today's box
  expect(answered(next.today!, [row(2, 1), row(3, 0.6, 2), row(4, 0.5)])).toBe(1);
});

test("a day with many pages asks for more answers", () => {
  const need = (n: number) => needed({ date: D, pages: topics(n).map((t) => t.page), before: {}, read: false });
  expect([1, 3, 4, 6, 7, 16].map(need)).toEqual([1, 3, 3, 3, 4, 8]);
});

test("a new date keeps what is learnt", () => {
  const p = newPlan(addDays(D, 4), topics(6), [], D);
  const rows = [row(2, 1), row(3, 1)];
  const q = replan(p, { ready: addDays(D, 10) }, rows, D);
  expect(q.today!.pages).toEqual([4]);
  expect(q.days).toBe(1);
  expect(replan(p, { topics: topics(9) }, [], D).today!.pages).toEqual([2, 3, 4]);
});

test("on the day itself and after it there are no new pages", () => {
  const p = newPlan(addDays(D, 2), topics(6), [], D);
  expect(planFor(p, [], addDays(D, 2)).today!.pages).toEqual([]);
  expect(ahead(planFor(p, [], addDays(D, 3)), [], addDays(D, 3))).toEqual([]);
  expect(finished(planFor(p, [], addDays(D, 2)).today!, [])).toBe(false);
});

test("pages are named the way people say them", () => {
  expect([[4], [4, 5], [6, 4, 5], [2, 5, 9]].map(pagesText)).toEqual(["page 4", "pages 4 and 5", "pages 4 to 6", "pages 2, 5 and 9"]);
  expect(pagesText([1, 3, 5, 7, 9, 11, 13])).toBe("7 pages from 1 to 13");
  expect(titles([{ page: 1, title: "A" }, { page: 2, title: "" }, { page: 3, title: "A" }])).toEqual(["A"]);
});
