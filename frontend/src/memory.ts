import { api, lost, type Doc, type Language, type Progress, type ReadPage, type Session, type Summary } from "./api";
import { addCards, type Card, type NewCard } from "./cards";
import { chatOf, removeChatsOf } from "./chats";
import { erase, eraseEverywhere, load, read, save, write } from "./disk";
import type { Plan } from "./plan";
import { mergeProgress } from "./progress";
import { fromAccount } from "./sync";

/** What this browser remembers, so a refresh or a server restart does not lose the student's place.
 *  The small facts are in localStorage. The PDF is in IndexedDB, to add it again if the server forgot it.
 *  One set of notes is open at a time. The others are put away under their id, each with its own progress. */
interface Kept { id: string; name: string; url: string; mode: string; language: Language; chat?: string; earlier: Progress[]; latest: Progress[]; plan?: Plan }
const KEY = "sarvam-tutor", DRAFT = "sarvam-tutor-paper", CARDS = "sarvam-tutor-cards", NOTES = "sarvam-tutor-notes";
const OPEN = [KEY, DRAFT, CARDS, NOTES], AWAY = "sarvam-tutor:", MOST = 8;   // sets of notes that are kept

/** Null when nothing is saved, or when what is saved is damaged or from an older version. */
export function kept(): Kept | null {
  const k = read<Kept>(KEY);
  return k && /^[0-9a-f]{32}$/.test(k.id) && Array.isArray(k.earlier) && Array.isArray(k.latest) ? k : null;
}
/** Progress from before a restart. Another tab may have opened other notes since. */
export const earlierProgress = (doc: string) => { const k = kept(); return k?.id === doc ? k.earlier : null; };
export const keep = (part: Partial<Kept>) => { const k = kept(); if (k) write(KEY, { ...k, ...part }); };

/** All answers on these notes so far, one row for each page. It needs no server. */
export const progressOf = (doc: string) => { const k = kept(); return k?.id === doc ? mergeProgress(k.earlier, k.latest) : []; };
export function planOf(doc: string): Plan | null {
  const k = kept();
  return k?.id === doc && k.plan && Array.isArray(k.plan.topics) && Array.isArray(k.plan.done) ? k.plan : null;
}
export const keepPlan = (doc: string, plan: Plan | undefined) => { if (kept()?.id === doc) keep({ plan }); };

/** Put the open notes away, with their progress and revision questions. */
function putAway() {
  const k = kept();
  if (k) write(AWAY + k.id, { at: Date.now(), values: OPEN.map((key) => read(key)) });
}
/** Open notes that were put away. False when this browser no longer has them. */
export function takeOut(id: string): boolean {
  if (kept()?.id === id) return true;
  const away = read<{ values: unknown[] }>(AWAY + id);
  if (!away) return false;
  putAway();
  OPEN.forEach((key, i) => write(key, away.values[i] ?? null));
  write(AWAY + id, null);
  return kept()?.id === id;
}
async function clearOut(id: string) {
  write(AWAY + id, null);
  for (const kind of ["notes", "pdf", "read"]) await eraseEverywhere(`${kind}:${id}`);
  await removeChatsOf(id);
}
/** Another device forgot these notes. Their chats are deleted one by one. */
export async function removeNotesHere(id: string) {
  write(AWAY + id, null);
  await erase(`pdf:${id}`); await erase(`read:${id}`);
}

/** Everything small about one set of notes, as an account keeps it. The open chat, tab and language belong to one device. */
export interface Bundle { id: string; open: boolean; content: { name: string; url: string; language: Language; earlier: Progress[]; latest: Progress[]; cards: Card[]; summary: Summary | null; plan?: Plan } }
export function bundles(): Bundle[] {
  const pack = (values: unknown[], open: boolean): Bundle | null => {
    const [k, , cards, notes] = values as [Kept | null, unknown, { doc: string; cards: Card[] } | null, { doc: string; notes: Summary } | null];
    return k && { id: k.id, open, content: { name: k.name, url: k.url, language: k.language, earlier: k.earlier, latest: k.latest, plan: k.plan,
      cards: cards?.doc === k.id ? cards.cards : [], summary: notes?.doc === k.id ? notes.notes : null } };
  };
  let away: string[] = [];
  try { away = Object.keys(localStorage).filter((key) => key.startsWith(AWAY)); } catch { /* no storage */ }
  return [pack(kept() ? OPEN.map((key) => read(key)) : [null], true), ...away.map((key) => pack(read<{ values: unknown[] }>(key)?.values ?? [null], false))]
    .filter((b): b is Bundle => !!b);
}
export function putBundle(id: string, { cards, summary, ...facts }: Bundle["content"], at: number) {
  const open = kept(), mine = open?.id === id, old = mine ? OPEN.map((key) => read(key)) : read<{ values: unknown[] }>(AWAY + id)?.values;
  const k: Kept = { mode: "doubts", ...(old?.[0] as Kept | undefined), ...facts, plan: facts.plan, id };   // a plan deleted on another device goes here too
  if (mine) k.language = open.language;
  const values = [k, old?.[1] ?? null, cards.length ? { doc: id, cards } : null, summary && { doc: id, notes: summary }];
  if (mine) OPEN.forEach((key, i) => write(key, values[i])); else write(AWAY + id, { at, values });
}
/** Both devices were used: their progress, and the questions to revise of both. */
export function joinNotes(theirs: Bundle["content"], ours: Bundle["content"]): Bundle["content"] {
  const cards = new Map(ours.cards.map((c) => [c.id, c]));
  for (const c of theirs.cards) if (c.step >= (cards.get(c.id)?.step ?? 0)) cards.set(c.id, c);
  return { ...theirs, cards: [...cards.values()].sort((a, b) => a.due - b.due), summary: theirs.summary ?? ours.summary, plan: theirs.plan ?? ours.plan };
}
async function onlyTheLatest() {
  let away: { id: string; at: number }[] = [];
  try { away = Object.keys(localStorage).filter((key) => key.startsWith(AWAY)).map((key) => ({ id: key.slice(AWAY.length), at: read<{ at: number }>(key)?.at ?? 0 })); } catch { /* no storage */ }
  for (const { id } of away.sort((a, b) => b.at - a.at).slice(MOST - 1)) await clearOut(id);
}

/** An older version kept one PDF, under the name "notes". It belongs to the notes that are open. */
async function moveOldPdf() {
  const old = await load<ArrayBuffer | Blob>("notes"), k = kept();
  if (!old) return;
  const data = old instanceof Blob ? await old.arrayBuffer().catch(() => null) : old;
  if (k && !k.url && data) await save(`pdf:${k.id}`, data);
  await erase("notes");
}

export async function keepNotes(doc: Doc, language: Language, file: File | null) {
  await moveOldPdf();
  putAway();
  write(DRAFT, null); write(CARDS, null); write(NOTES, null);
  write(KEY, { id: doc.id, name: doc.name, url: doc.url, mode: "doubts", language, earlier: [], latest: [] } satisfies Kept);
  // The bytes, not the File: after a reload Safari uploads a File from IndexedDB as an empty request.
  const data = file && await file.arrayBuffer().catch(() => null);
  if (data) await save(`pdf:${doc.id}`, data);
  await onlyTheLatest();
}

/** Reading a scan costs credits, so its text is kept as well. */
export const keepRead = async (doc: string) => { await save(`read:${doc}`, (await api.read(doc)).pages); };

/** Forget the open notes and everything that belongs to them. */
export async function forget() {
  const k = kept();
  OPEN.forEach((key) => write(key, null));
  await erase("notes");
  if (!k) return;
  await clearOut(k.id);
  await api.remove(k.id).catch(() => {});   // already gone is fine
}

/** Call after something was marked, so the score outlives the server's memory. */
export const keepProgress = (doc: string) => {
  return api.report(doc).then((latest) => { if (kept()?.id === doc) keep({ latest }); }, () => {});
};

/** Questions to revise. They carry their own answers, so they outlive the server's memory. */
export function cardsOf(doc: string): Card[] {
  const saved = read<{ doc: string; cards: Card[] }>(CARDS);
  return saved?.doc === doc && Array.isArray(saved.cards) ? saved.cards : [];
}
export const keepCards = (doc: string, cards: Card[]) => { if (kept()?.id === doc) write(CARDS, { doc, cards }); };
export const toRevise = (doc: string, answered: NewCard[]) => keepCards(doc, addCards(cardsOf(doc), answered, Date.now()));

export function summaryOf(doc: string): Summary | null {
  const saved = read<{ doc: string; notes: Summary }>(NOTES);
  return saved?.doc === doc && Array.isArray(saved.notes?.sections) ? saved.notes : null;
}
export const keepSummary = (doc: string, notes: Summary) => { if (kept()?.id === doc) write(NOTES, { doc, notes }); };

const listeners = new Set<(doc: Doc) => void>();
export const onNotesAgain = (f: (doc: Doc) => void) => { listeners.add(f); return () => { listeners.delete(f); }; };

let adding: Promise<boolean> | null = null;   // several requests can find out at once that the notes are gone
async function addAgain(id: string): Promise<boolean> {
  const k = kept();
  if (k?.id !== id) return false;
  const data = k.url ? null : await load<ArrayBuffer>(`pdf:${id}`) ?? await fromAccount<ArrayBuffer>(`pdf:${id}`);
  if (!k.url && !data?.byteLength) return false;
  let doc = await (data ? api.upload(new File([data], k.name, { type: "application/pdf" }), id) : api.link(k.url, id));
  const pages = doc.scanned_pages ? await load<ReadPage[]>(`read:${id}`) ?? await fromAccount<ReadPage[]>(`read:${id}`) : null;
  if (pages?.length) doc = await api.putRead(id, pages).catch(() => doc);
  keep({ earlier: mergeProgress(k.earlier, k.latest), latest: [] });
  listeners.forEach((f) => f(doc));
  return true;
}
lost.recover = (id) => (adding ??= addAgain(id).finally(() => { adding = null; }));

/** Listen and translate need the answer on the server. After a restart, the copy in this browser goes back first. */
lost.answer = async (doc, id) => {
  const turn = (await chatOf(kept()?.chat))?.turns.find((t) => t.id === id);
  if (!turn) return false;
  await api.putDoubt(doc, turn);
  return true;
};

/** The notes and work from before the refresh. */
export const restore = async (): Promise<Session | null> => { await moveOldPdf(); const k = kept(); return k && api.session(k.id); };

/** Answers of a paper that is not handed in yet, and the time spent on each question. */
export interface Draft { id: string; at: number; choices: Record<string, number>; texts: Record<string, string>; seen: Record<string, boolean>; review: Record<string, boolean>; times: Record<string, number> }
export const keepDraft = (d: Draft) => write(DRAFT, d);
export const draftOf = (paper: string) => { const d = read<Draft>(DRAFT); return d?.id === paper && d.choices && d.texts && d.seen && d.review && d.times ? d : null; };
