import { useState } from "react";

const LONGEST = 2000;

/** For a quiet library, or a computer without a microphone. */
export function TypeAnswer({ send, onAnswer }: { send: (text: string) => Promise<void>; onAnswer: () => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit() {
    if (busy || !text.trim()) return;
    setBusy(true); setError("");
    try { await send(text.trim()); setText(""); setOpen(false); setBusy(false); onAnswer(); }
    catch (e) { setError((e as Error).message); setBusy(false); }
  }
  if (!open) return <button className="quiet" onClick={() => setOpen(true)}>Type instead</button>;
  return (
    <form className="typed" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
      <label htmlFor="typed">Type your answer, in any language or a mix</label>
      <textarea id="typed" rows={4} spellCheck={false} maxLength={LONGEST} autoFocus value={text} onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void submit(); } }} />
      <div className="actions">
        <button type="submit" className="dark" disabled={busy || !text.trim()}>{busy ? "Sending…" : "Check my answer"}</button>
        <button type="button" className="quiet" onClick={() => setOpen(false)} disabled={busy}>Cancel</button>
      </div>
      {error && <p role="alert" className="error inline">{error}</p>}
    </form>
  );
}
