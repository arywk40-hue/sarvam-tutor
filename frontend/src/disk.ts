/** Small helpers for this browser's own storage. It can be off or full: then nothing is remembered and the app still works. */
const NAME = "sarvam-tutor", FILE = "sarvam-tutor/";

/** On a shared computer everything stays in this tab: closing it is enough to leave nothing behind. PDFs are only in memory, the rest
 *  is in sessionStorage, so a refresh keeps it. What an earlier student left in this browser is neither shown nor touched. */
const SHARED = "sarvam-tutor-shared", big = new Map<string, unknown>();
export const isShared = () => { try { return sessionStorage.getItem(SHARED) === "1"; } catch { return false; } };
export function setShared(on: boolean) {
  try { for (const key of Object.keys(sessionStorage)) if (key.startsWith(NAME)) sessionStorage.removeItem(key); if (on) sessionStorage.setItem(SHARED, "1"); } catch { /* no storage */ }
}
const small = () => (isShared() ? sessionStorage : localStorage);
export const keysHere = (prefix: string) => { try { return Object.keys(small()).filter((key) => key.startsWith(prefix)); } catch { return []; } };
const inTab = (prefix: string) => [...new Set([...big.keys(), ...keysHere(`${FILE}${prefix}`).map((k) => k.slice(FILE.length))])].filter((k) => k.startsWith(prefix));
const tab = {
  load: <T>(key: string) => (big.get(key) as T | undefined) ?? read<T>(FILE + key),
  save: (key: string, value: unknown) => { if (value instanceof ArrayBuffer || value instanceof Blob) big.set(key, value); else write(FILE + key, value); },
  erase: (key: string) => { big.delete(key); write(FILE + key, null); },
};

/** IndexedDB, for what is big: PDFs, chats and text read from scans. Null when it did not work or there is nothing. */
function disk<T>(act: (s: IDBObjectStore) => IDBRequest, mode: IDBTransactionMode = "readwrite"): Promise<T | null> {
  return new Promise((done) => {
    try {
      const open = indexedDB.open(NAME, 1);
      open.onupgradeneeded = () => open.result.createObjectStore("files");
      open.onerror = () => done(null);
      open.onsuccess = () => {
        const db = open.result, tx = db.transaction("files", mode), r = act(tx.objectStore("files"));
        tx.oncomplete = () => { db.close(); done((r.result as T) ?? null); };
        tx.onerror = tx.onabort = () => { db.close(); done(null); };
      };
    } catch { done(null); }
  });
}
export const load = async <T>(key: string) => (isShared() ? tab.load<T>(key) : await disk<T>((s) => s.get(key), "readonly"));
export const save = async (key: string, value: unknown) => { if (isShared()) tab.save(key, value); else await disk((s) => s.put(value, key)); };
export const erase = async (key: string) => { if (isShared()) tab.erase(key); else await disk((s) => s.delete(key)); };
export const loadAll = async <T>(prefix: string) => (isShared() ? inTab(prefix).map((k) => tab.load<T>(k)!)
  : await disk<T[]>((s) => s.getAll(IDBKeyRange.bound(prefix, `${prefix}\uffff`)), "readonly") ?? []);
export const keysOf = async (prefix: string) => (isShared() ? inTab(prefix)
  : await disk<string[]>((s) => s.getAllKeys(IDBKeyRange.bound(prefix, `${prefix}\uffff`)), "readonly") ?? []);

/** What sync.ts knows about the student's account. Empty for a guest. */
export const ACCOUNT = "sarvam-tutor-account";
/** Deleted here, so the account and the other devices delete it at the next sync. */
export function eraseEverywhere(key: string) {
  const account = read<{ gone: Record<string, 1> }>(ACCOUNT);
  if (account) write(ACCOUNT, { ...account, gone: { ...account.gone, [key]: 1 } });
  return erase(key);
}
/** Nothing of the student stays in this browser. */
export async function clearBrowser() {
  if (isShared()) { big.clear(); setShared(false); return; }
  try { for (const key of Object.keys(localStorage)) if (key.startsWith(NAME)) localStorage.removeItem(key); } catch { /* no storage */ }
  await disk((s) => s.clear());
}

/** localStorage, for small facts that are needed at once. */
export function read<T>(key: string): T | null {
  try { return JSON.parse(small().getItem(key) ?? "null") as T | null; } catch { return null; }
}
export function write(key: string, value: unknown) {
  try { if (value === null) small().removeItem(key); else small().setItem(key, JSON.stringify(value)); } catch { /* see above */ }
}
