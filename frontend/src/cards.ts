import type { Grade, Language, PaperResult, Question, QuizQuestion, QuizResult, Status } from "./api";

/** One question the student has answered, kept for revision. Nothing here needs the server. */
export interface Card {
  id: string; page: number; topic: string; question: string; language: Language; boxes: number[][];
  options: string[]; answer: number; explanation: string;   // multiple choice; no options for a spoken or written question
  points: string[];                                         // what a complete answer says
  step: number; due: number;                                // how often it was right in a row, and when to ask again
}
export type NewCard = Omit<Card, "step" | "due"> & { right: boolean };

const GAPS = [1, 3, 7, 16, 35];   // days until the next time, a little longer after each right answer
const MAX_CARDS = 300;
const KNOWN = 0.75;               // a written or spoken answer this complete counts as right

/** Midnight in the student's own time zone, so "tomorrow" starts when the day does. */
function dayAfter(now: number, days: number): number {
  const d = new Date(now);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + days).getTime();
}

/** Right moves a card further away, but only when it was due: repeating it on one day does not prove memory. */
export function review(card: Card, right: boolean, now: number): Card {
  if (!right) return { ...card, step: 0, due: now };
  if (card.due > now) return card;
  return { ...card, step: card.step + 1, due: dayAfter(now, GAPS[Math.min(card.step, GAPS.length - 1)]) };
}

/** Add answered questions. A question that is already there keeps its history. */
export function addCards(cards: Card[], fresh: NewCard[], now: number): Card[] {
  const all = new Map(cards.map((c) => [c.id, c]));
  for (const { right, ...c } of fresh) all.set(c.id, review({ ...c, step: all.get(c.id)?.step ?? 0, due: all.get(c.id)?.due ?? now }, right, now));
  // Too many: the best known cards go first.
  return [...all.values()].sort((a, b) => a.due - b.due).slice(0, MAX_CARDS);
}

export const due = (cards: Card[], now: number) => cards.filter((c) => c.due <= now);
export const mistakes = (cards: Card[]) => cards.filter((c) => c.step === 0);

export function when(at: number, now: number): string {
  const days = Math.round((dayAfter(at, 0) - dayAfter(now, 0)) / 86_400_000);
  return days <= 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`;
}

export const fromQuiz = (q: QuizQuestion, r: QuizResult): NewCard => ({
  id: q.id, page: r.page, topic: q.topic, question: q.question, language: q.language, boxes: r.boxes,
  options: q.options, answer: r.answer, explanation: r.explanation, points: [], right: r.choice === r.answer });

export const fromViva = (q: Question, g: Grade): NewCard[] => (g.score === null ? [] : [{
  id: q.id, page: q.page, topic: q.topic, question: q.question, language: q.language, boxes: g.points.flatMap((p) => p.boxes),
  options: [], answer: -1, explanation: "", points: g.points.map((p: { point: string; status: Status }) => p.point), right: g.score >= KNOWN }]);

export const fromPaper = (r: PaperResult): NewCard[] => r.questions.filter((q) => q.out_of > 0).map((q) => ({
  id: q.id, page: q.page, topic: q.topic, question: q.question, language: r.language, boxes: q.boxes,
  ...(q.kind === "mcq" ? { options: q.options, answer: q.answer, explanation: q.explanation, points: [] } : { options: [], answer: -1, explanation: "", points: q.points.map((p) => p.point) }),
  right: q.marks / q.out_of >= KNOWN }));
