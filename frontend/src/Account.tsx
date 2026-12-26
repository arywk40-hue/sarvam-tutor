import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Person } from "./api";
import { clearBrowser } from "./disk";
import { useTask } from "./shared";
import { own, signedOut, sync } from "./sync";

interface Google { accounts: { id: {
  initialize: (o: { client_id: string; callback: (r: { credential: string }) => void }) => void;
  renderButton: (parent: HTMLElement, o: Record<string, string | number>) => void;
  disableAutoSelect: () => void;
} } }
declare global { interface Window { google?: Google } }

/** Google's script loads when someone wants to sign in, not before. */
let script: Promise<Google> | null = null;
const google = () => (script ??= new Promise<Google>((done, fail) => {
  const s = document.createElement("script");
  s.src = "https://accounts.google.com/gsi/client"; s.async = true;
  s.onload = () => (window.google ? done(window.google) : fail()); s.onerror = fail;
  document.head.append(s);
}).catch(() => { script = null; throw new Error("Google sign-in could not load. Check your connection or ad blocker, then try again."); }));

/** person: undefined while it is not known. onSynced: something may have come from another device. */
export function useAccount(onSynced: () => void) {
  const [client, setClient] = useState("");
  const [calls, setCalls] = useState(false);   // whether this server has a spoken tutor
  const [person, setPerson] = useState<Person | null | undefined>(undefined);
  const [trouble, setTrouble] = useState("");
  const told = useRef(onSynced);
  told.current = onSynced;
  const timer = useRef(0);

  const syncNow = useCallback(async () => {
    try { await sync(); setTrouble(""); told.current(); }
    catch (e) { if (signedOut(e)) setPerson(null); else setTrouble((e as Error).message); }
  }, []);
  /** Several changes in a row are sent together. */
  const syncSoon = useCallback(() => { clearTimeout(timer.current); timer.current = window.setTimeout(() => void syncNow(), 1500); }, [syncNow]);

  useEffect(() => {
    api.me().then(async (me) => { setClient(me.client_id); setCalls(me.calls); setPerson(me.person); if (me.person) { await own(me.person); await syncNow(); } }, () => {});
  }, [syncNow]);
  useEffect(() => {   // leaving this tab, or coming back from another device
    const seen = () => void syncNow();
    document.addEventListener("visibilitychange", seen);
    return () => document.removeEventListener("visibilitychange", seen);
  }, [syncNow]);

  const signIn = async (credential: string) => { const p = await api.signIn(credential), other = await own(p); setPerson(p); await syncNow(); if (other) location.reload(); };
  return { client, calls, person, trouble, signIn, syncNow, syncSoon };
}

export function Account({ account, disabled }: { account: ReturnType<typeof useAccount>; disabled: boolean }) {
  const { client, person, trouble, signIn } = account;
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const { busy, error, run } = useTask<"in" | "out" | "delete">();
  const [blocked, setBlocked] = useState("");
  const slot = useRef<HTMLDivElement>(null), box = useRef<HTMLDivElement>(null);
  const enter = useRef((_: string) => {});
  enter.current = (credential) => void run("in", () => signIn(credential));

  useEffect(() => {
    if (!open || person || !client) return;
    let here = true;
    setBlocked("");
    google().then((g) => {
      if (!here || !slot.current) return;
      g.accounts.id.initialize({ client_id: client, callback: (r) => enter.current(r.credential) });
      g.accounts.id.renderButton(slot.current, { type: "standard", theme: "outline", size: "large", shape: "pill", text: "continue_with" });
    }, (e: Error) => { if (here) setBlocked(e.message); });
    return () => { here = false; };
  }, [open, person, client]);
  useEffect(() => {
    if (!open) return;
    const out = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) { setOpen(false); setSure(false); } };
    document.addEventListener("pointerdown", out); document.addEventListener("keydown", out);
    return () => { document.removeEventListener("pointerdown", out); document.removeEventListener("keydown", out); };
  }, [open]);

  if (!client || person === undefined) return null;
  const leave = async () => { await clearBrowser(); window.google?.accounts.id.disableAutoSelect(); location.reload(); };
  // The last work goes to the account first. If that fails, nothing is cleared.
  const out = () => run("out", async () => { await sync(); await api.leave(); await api.signOut(); await leave(); });
  const remove = () => run("delete", async () => { await api.deleteMe(); await api.leave(); await leave(); });

  return (
    <div className="account" ref={box}>
      <button className={person ? "me" : "enter"} aria-expanded={open} aria-label={person ? `Account of ${person.name}` : undefined} disabled={disabled} onClick={() => setOpen(!open)}>
        {person ? [...person.name][0].toUpperCase() : "Sign in"}
      </button>
      {open && (
        <div className="account-panel" role="dialog" aria-label={person ? "Your account" : "Sign in"}>
          {person ? (
            <>
              <h2>Hi, {person.name}</h2>
              <p>{trouble || "Your notes, chats and progress are saved in your account. Sign in on another device to go on there."}</p>
              {error && <p role="alert" className="error inline">{error}</p>}
              <button className="light small" disabled={!!busy} onClick={() => void out()}>{busy === "out" ? "Saving and signing out…" : "Sign out"}</button>
              {sure && <p>This deletes everything saved in your account and in this browser. It can't be undone.</p>}
              <button className="quiet" disabled={!!busy} onClick={() => (sure ? void remove() : setSure(true))}>{sure ? "Yes, delete everything" : "Delete my account"}</button>
            </>
          ) : (
            <>
              <h2>Keep your chats everywhere</h2>
              <p>Sign in to find your notes, chats and progress on any device. What you did in this browser is added to your account.</p>
              {busy && <p role="status">Signing you in…</p>}
              <div className="google" ref={slot} hidden={!!busy} />
              {(error || blocked) && <p role="alert" className="error inline">{error || blocked}</p>}
              <p className="cite">Only your first name and Google ID are saved, not your email. Your password stays with Google.</p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
