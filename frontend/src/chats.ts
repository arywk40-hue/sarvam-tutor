import type { Doubt } from "./api";
import { erase, eraseEverywhere, load, loadAll, save } from "./disk";
import { readable } from "./markup";

/** Chats live in this browser, because there are no accounts and the server forgets. */
export interface Chat { id: string; doc: string; notes: string; turns: Doubt[]; updated: number }
const MOST = 60;   // chats that are kept; the oldest go first
const key = (id: string) => `chat:${id}`;

export const newChat = (doc: { id: string; name: string }, turns: Doubt[] = []): Chat =>
  ({ id: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`, doc: doc.id, notes: doc.name, turns, updated: Date.now() });
export const chatOf = (id: string | undefined) => (id ? load<Chat>(key(id)) : Promise.resolve(null));

/** Newest first. */
export async function allChats(): Promise<Chat[]> {
  return (await loadAll<Chat>("chat:")).filter((c) => Array.isArray(c?.turns) && c.turns.length).sort((a, b) => b.updated - a.updated);
}
export async function saveChat(chat: Chat) {
  await save(key(chat.id), chat);
  for (const old of (await allChats()).slice(MOST)) await removeChat(old.id);
}
/** An answer can arrive after the student moved to another chat, so it is added to what is saved and not to what is shown. */
export async function saveTurn(chat: Chat, turn: Doubt) {
  const now = await chatOf(chat.id) ?? chat;
  await saveChat({ ...now, turns: [...now.turns, turn], updated: Date.now() });
}
export const removeChat = (id: string) => eraseEverywhere(key(id));
export const removeHere = (id: string) => erase(key(id));   // it was deleted on another device

/** The same chat from two devices: their turns, then the ones that only this device has. */
export const joinTurns = (theirs: Doubt[], ours: Doubt[]) => [...theirs, ...ours.filter((t) => !theirs.some((x) => x.id === t.id))];
export const removeChatsOf = async (doc: string) => { for (const c of await allChats()) if (c.doc === doc) await removeChat(c.id); };

/** What a chat is called in the list: its first question. */
export function titleOf(chat: Chat): string {
  const q = readable(chat.turns[0]?.question ?? "").replace(/\s+/g, " ").trim();
  return q.length > 64 ? `${q.slice(0, 64).replace(/\s+\S*$/, "")}…` : q;
}
export function dayOf(at: number, now = Date.now()): string {
  const days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(at).setHours(0, 0, 0, 0)) / 86_400_000);
  return days <= 0 ? "Today" : days === 1 ? "Yesterday" : new Date(at).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/** How a chat began and its last part, as the server needs them to understand "but why?". */
export const talkOf = (turns: Doubt[]) => (turns.length > 8 ? [turns[0], ...turns.slice(-7)] : turns).map((t) => (
  { question: t.question.slice(0, 1000) || "?", answer: t.statements.map((s) => s.text).join(" ").slice(0, 1500) }));
