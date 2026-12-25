/** Small helpers for this browser's own storage. It can be off or full: then nothing is remembered and the app still works. */
const NAME = "sarvam-tutor";

/** IndexedDB, for what is big: PDFs, chats and text read from scans. Null when it did not work or there is nothing. */
export function disk<T>(act: (s: IDBObjectStore) => IDBRequest, mode: IDBTransactionMode = "readwrite"): Promise<T | null> {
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
export const load = <T>(key: string) => disk<T>((s) => s.get(key), "readonly");
export const save = (key: string, value: unknown) => disk((s) => s.put(value, key));
export const erase = (key: string) => disk((s) => s.delete(key));
export const loadAll = async <T>(prefix: string) => await disk<T[]>((s) => s.getAll(IDBKeyRange.bound(prefix, `${prefix}\uffff`)), "readonly") ?? [];

export const keysOf = async (prefix: string) => await disk<string[]>((s) => s.getAllKeys(IDBKeyRange.bound(prefix, `${prefix}\uffff`)), "readonly") ?? [];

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
  try { for (const key of Object.keys(localStorage)) if (key.startsWith(NAME)) localStorage.removeItem(key); } catch { /* no storage */ }
  await disk((s) => s.clear());
}

/** localStorage, for small facts that are needed at once. */
export function read<T>(key: string): T | null {
  try { return JSON.parse(localStorage.getItem(key) ?? "null") as T | null; } catch { return null; }
}
export function write(key: string, value: unknown) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(value)); } catch { /* see above */ }
}
