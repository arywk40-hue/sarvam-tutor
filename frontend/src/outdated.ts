const KEY = "sarvam-tutor-reloaded";
const AGAIN = 60_000;
// How Chrome, Safari and Firefox say that a part of the app could not be downloaded.
const MISSING = /dynamically imported module|importing a module script failed|error loading dynamically/i;

/** True once a minute at most, when this tab is older than the version on the server and a reload brings the new one. */
export function shouldReload(error: Error, now: number, store: Pick<Storage, "getItem" | "setItem">): boolean {
  if (!MISSING.test(error.message)) return false;
  try {
    if (now - Number(store.getItem(KEY) ?? 0) < AGAIN) return false;
    store.setItem(KEY, String(now));
    return true;
  } catch { return false; }   // storage is blocked: without the note, this could reload for ever
}
