import { api, lost, type Doc, type Language, type Progress, type Session, type Summary } from "./api";
import { addCards, type Card, type NewCard } from "./cards";
import { mergeProgress } from "./progress";

/** What this browser remembers, so a refresh or a server restart does not lose the student's place.
 *  The small facts are in localStorage. The PDF is in IndexedDB, to add it again if the server forgot it. */
interface Kept { id: string; name: string; url: string; mode: string; language: Language; earlier: Progress[]; latest: Progress[] }
const KEY = "sarvam-tutor", DRAFT = "sarvam-tutor-paper", CARDS = "sarvam-tutor-cards", NOTES = "sarvam-tutor-notes";

// Storage can be off or full. Then the app works as before, without a memory.
function read<T>(key: string): T | null {
  try { return JSON.parse(localStorage.getItem(key) ?? "null") as T | null; } catch { return null; }
}
function write(key: string, value: unknown) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(value)); } catch { /* see above */ }
}

function files(act: (s: IDBObjectStore) => IDBRequest, mode: IDBTransactionMode = "readwrite"): Promise<unknown> {
  return new Promise((done) => {
    try {
      const open = indexedDB.open(KEY, 1);
      open.onupgradeneeded = () => open.result.createObjectStore("files");
      open.onerror = () => done(null);
      open.onsuccess = () => {
        const db = open.result, tx = db.transaction("files", mode), r = act(tx.objectStore("files"));
        tx.oncomplete = () => { db.close(); done(r.result ?? null); };
        tx.onerror = tx.onabort = () => { db.close(); done(null); };
      };
    } catch { done(null); }
  });
}

/** Null when nothing is saved, or when what is saved is damaged or from an older version. */
export function kept(): Kept | null {
  const k = read<Kept>(KEY);
  return k && /^[0-9a-f]{32}$/.test(k.id) && Array.isArray(k.earlier) && Array.isArray(k.latest) ? k : null;
}
/** Progress from before a restart. Another tab may have opened other notes since. */
export const earlierProgress = (doc: string) => { const k = kept(); return k?.id === doc ? k.earlier : null; };
export const keep = (part: Partial<Kept>) => { const k = kept(); if (k) write(KEY, { ...k, ...part }); };

export async function keepNotes(doc: Doc, language: Language, file: File | null) {
  write(DRAFT, null); write(CARDS, null); write(NOTES, null);
  write(KEY, { id: doc.id, name: doc.name, url: doc.url, mode: "doubts", language, earlier: [], latest: [] } satisfies Kept);
  // The bytes, not the File: after a reload Safari uploads a File from IndexedDB as an empty request.
  const data = file && await file.arrayBuffer().catch(() => null);
  await files((s) => (data ? s.put(data, "notes") : s.delete("notes")));
}

export async function forget() {
  const k = kept();
  write(KEY, null); write(DRAFT, null); write(CARDS, null); write(NOTES, null);
  await files((s) => s.delete("notes"));
  if (k) await api.remove(k.id).catch(() => {});   // already gone is fine
}

/** Call after something was marked, so the score outlives the server's memory. */
export const keepProgress = (doc: string) => {
  api.report(doc).then((latest) => { if (kept()?.id === doc) keep({ latest }); }, () => {});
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
  const saved = k.url ? null : await files((s) => s.get("notes"), "readonly") as ArrayBuffer | Blob | null;
  const data = saved instanceof Blob ? await saved.arrayBuffer().catch(() => null) : saved;   // a Blob is from an older version
  if (!k.url && !data?.byteLength) return false;
  const doc = await (data ? api.upload(new File([data], k.name, { type: "application/pdf" }), id) : api.link(k.url, id));
  keep({ earlier: mergeProgress(k.earlier, k.latest), latest: [] });
  listeners.forEach((f) => f(doc));
  return true;
}
lost.recover = (id) => (adding ??= addAgain(id).finally(() => { adding = null; }));

/** The notes and work from before the refresh. */
export const restore = async (): Promise<Session | null> => { const k = kept(); return k && api.session(k.id); };

/** Answers of a paper that is not handed in yet, and the time spent on each question. */
export interface Draft { id: string; at: number; choices: Record<string, number>; texts: Record<string, string>; seen: Record<string, boolean>; review: Record<string, boolean>; times: Record<string, number> }
export const keepDraft = (d: Draft) => write(DRAFT, d);
export const draftOf = (paper: string) => { const d = read<Draft>(DRAFT); return d?.id === paper && d.choices && d.texts && d.seen && d.review && d.times ? d : null; };
