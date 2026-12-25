import { api, ApiError, type Person } from "./api";
import { allChats, chatOf, removeHere, joinTurns, saveChat, type Chat } from "./chats";
import { ACCOUNT, clearBrowser, keysOf, load, read, save, write } from "./disk";
import { bundles, joinNotes, putBundle, removeNotesHere, type Bundle } from "./memory";

/** Keeps this browser and the student's account the same. The browser stays the working copy, so studying never waits for this.
 *  Chats are joined turn by turn. For everything else the newest version counts. PDFs go up here and come down when they are opened. */
type Shelf = Record<string, { at: number; gone: boolean }>;
/** owner: whose data this is. seen: what both sides had after the last sync. gone: deleted here, not yet in the account. */
interface State { owner: string; seen: Record<string, { at: number; print?: string }>; gone: Record<string, 1> }
const state = (): State | null => read<State>(ACCOUNT);
const see = (key: string, at: number, print?: string) => { const s = state(); if (s) { s.seen[key] = { at, print }; write(ACCOUNT, s); } };
const json = (value: unknown) => new Blob([JSON.stringify(value)]);
const after = (r?: { at: number }) => Math.max(Date.now(), (r?.at ?? 0) + 1);   // clocks of two devices can differ

export const owner = () => state()?.owner ?? null;

/** Call after signing in. What a guest did in this browser joins the account; what belongs to somebody else does not.
 *  True when the browser was cleared for that reason. */
export async function own(person: Person): Promise<boolean> {
  const now = owner();
  if (now === person.id) return false;
  if (now) await clearBrowser();
  write(ACCOUNT, { owner: person.id, seen: {}, gone: {} } satisfies State);
  return !!now;
}

async function chats(shelf: Shelf) {
  const here = new Map((await allChats()).map((c) => [`chat:${c.id}`, c]));
  const keys = new Set([...here.keys(), ...Object.keys(shelf).filter((k) => k.startsWith("chat:") && !shelf[k].gone)]);
  await each([...keys], async (key) => {
    const r = shelf[key], mine = here.get(key), id = key.slice(5);
    if (r?.gone && mine && r.at >= mine.updated) return void await removeHere(id);
    if (mine && r?.at === mine.updated) return see(key, r.at);
    let chat = mine;
    if (r && !r.gone && state()?.seen[key]?.at !== r.at) {   // another device was here
      const theirs = await (await api.takeSaved(key)).text().then((t) => JSON.parse(t) as Chat);
      const latest = await chatOf(id);   // an answer may have arrived in the meantime
      const turns = joinTurns(theirs.turns, latest?.turns ?? []);
      chat = { ...theirs, turns, updated: turns.length > theirs.turns.length ? after(r) : r.at };
      await saveChat(chat);
      if (chat.updated === r.at) return see(key, r.at);
    }
    if (!chat) return;
    if (r && chat.updated <= r.at) await saveChat(chat = { ...chat, updated: after(r) });
    await api.putSaved(key, chat.updated, json(chat));
    see(key, chat.updated);
  });
}

async function notes(shelf: Shelf) {
  const here = new Map(bundles().map((b) => [`notes:${b.id}`, b]));
  for (const key of new Set([...here.keys(), ...Object.keys(shelf).filter((k) => k.startsWith("notes:") && !shelf[k].gone)])) {
    const r = shelf[key], mine = here.get(key), seen = state()?.seen[key], id = key.slice(6);
    if (r?.gone && mine && !mine.open) { await removeNotesHere(id); continue; }
    const print = mine && JSON.stringify(mine.content), changed = !!mine && print !== seen?.print;
    if (r && !r.gone && r.at !== seen?.at) {
      const theirs = JSON.parse(await (await api.takeSaved(key)).text()) as Bundle["content"];
      const content = changed && seen ? joinNotes(theirs, mine.content) : theirs;
      putBundle(id, content, r.at);
      see(key, r.at, JSON.stringify(theirs));
      if (changed && seen) again = true;   // what was joined still has to go up
      continue;
    }
    if (!mine || (r && !r.gone && !changed)) continue;
    const at = after(r);
    await api.putSaved(key, at, json(mine.content));
    see(key, at, print);
  }
}

/** PDFs and the text of scans never change, so they go up once. */
async function files(shelf: Shelf) {
  const known = new Set(bundles().map((b) => b.id));
  for (const key of [...await keysOf("pdf:"), ...await keysOf("read:")]) {
    const r = shelf[key];
    if ((r && !r.gone) || !known.has(key.slice(key.indexOf(":") + 1))) continue;
    const value = await load<ArrayBuffer | object>(key);
    if (value) await api.putSaved(key, after(r), value instanceof ArrayBuffer ? new Blob([value]) : json(value));
  }
}

/** A PDF or the text of a scan that another device saved. Null for a guest, or when it is not there. */
export async function fromAccount<T extends ArrayBuffer | object>(key: string): Promise<T | null> {
  if (!owner()) return null;
  try {
    const got = await api.takeSaved(key);
    const value = key.startsWith("pdf:") ? await got.arrayBuffer() : JSON.parse(await got.text());
    await save(key, value);
    return value as T;
  } catch { return null; }
}

async function once() {
  const shelf: Shelf = await api.saved();
  for (const key of Object.keys(state()?.gone ?? {})) {
    if (shelf[key] && !shelf[key].gone) { const at = after(shelf[key]); await api.deleteSaved(key, at); shelf[key] = { at, gone: true }; }
    const s = state();
    if (s) { delete s.gone[key]; delete s.seen[key]; write(ACCOUNT, s); }
  }
  await notes(shelf); await chats(shelf);
  await files(shelf);   // last, because a full account should still get the chats
}

let running: Promise<void> | null = null, again = false;
/** One at a time. A call during a sync starts one more afterwards. */
export function sync(): Promise<void> {
  if (!owner()) return Promise.resolve();
  if (running) { again = true; return running; }
  running = (async () => { do { again = false; await once(); } while (again); })().finally(() => { running = null; });
  return running;
}

async function each<T>(items: T[], job: (item: T) => Promise<void>, workers = 4) {
  const queue = [...items];
  await Promise.all(Array.from({ length: workers }, async () => { for (let x = queue.shift(); x !== undefined; x = queue.shift()) await job(x); }));
}
export const signedOut = (e: unknown) => e instanceof ApiError && e.code === "signed_out";
