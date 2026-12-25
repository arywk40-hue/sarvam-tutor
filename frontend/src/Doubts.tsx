import { useRef, useState } from "react";
import { api, type Depth, type Doubt, type Language, type Said } from "./api";
import { Listen } from "./Listen";
import { shrink } from "./photo";
import { Recorder } from "./Recorder";
import { LANGUAGES, PageView, useTask, type Shown } from "./shared";
import { Words } from "./Words";

const LONGEST = 1000;
const onPage = (s: Said): s is Said & { page: number } => s.page !== null;
const firstPage = (d: Doubt | undefined): Shown | null => d?.statements.find(onPage) ?? null;

export function Doubts({ doc, language, active, saved }: { doc: string; language: Language; active: boolean; saved: Doubt[] }) {
  const [text, setText] = useState("");
  const [depth, setDepth] = useState<Depth>("brief");
  const [turns, setTurns] = useState<Doubt[]>(() => [...saved].reverse());
  const [shown, setShown] = useState<Shown | null>(firstPage(saved[saved.length - 1]));
  const { busy, error, run } = useTask<"ask" | "photo">();
  const [checked, setChecked] = useState(true);   // text read from a photo waits for the student's eye
  const picker = useRef<HTMLInputElement>(null);

  const ask = () => run("ask", async () => {
    const asked = text;
    const turn = await api.doubt(doc, asked.trim(), language, depth);
    setTurns((all) => [turn, ...all]);
    setChecked(true);
    setText((now) => (now === asked ? "" : now));   // keep what was typed while waiting
    setShown(firstPage(turn));
  });

  const read = (file: File | undefined) => {
    if (file) void run("photo", async () => {
      const { text: found } = await api.readPhoto(doc, await shrink(file), language);
      setText(found.slice(0, LONGEST)); setChecked(false);
    });
  };

  return (
    <div className={shown ? "panel work open" : "panel work"}>
      <div className="column">
        <form className="compose" onSubmit={(e) => { e.preventDefault(); if (text.trim().length > 1) void ask(); }}>
          <label htmlFor="doubt"><h1>What's confusing you?</h1></label>
          <textarea id="doubt" rows={2} maxLength={LONGEST} value={text} placeholder="Ask anything, in your own words and any Indian language"
                    onPaste={(e) => { const f = [...e.clipboardData.files].find((x) => x.type.startsWith("image/")); if (f) { e.preventDefault(); read(f); } }}
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
          <fieldset className="languages depth">
            <legend className="sr-only">Length of the answer</legend>
            {(["brief", "detailed"] as const).map((d) => (
              <label key={d}><input type="radio" name="depth" checked={depth === d} onChange={() => setDepth(d)} /><span>{d === "brief" ? "Brief" : "Detailed"}</span></label>
            ))}
          </fieldset>
          <div className="actions">
            <button type="submit" className="dark" disabled={!!busy || text.trim().length < 2}>{busy === "ask" ? "Checking your notes…" : "Ask"}</button>
            {active && <Recorder quiet label="Ask aloud" busyLabel="Writing down your doubt…"
                                 send={(audio, signal) => api.transcribe(doc, audio, signal)} onAnswer={(a) => setText(a.transcript.slice(0, LONGEST))} />}
            <button type="button" className="light" disabled={!!busy} onClick={() => picker.current?.click()}>{busy === "photo" ? "Reading your photo…" : "Add a photo"}</button>
            <input ref={picker} type="file" accept="image/*" hidden aria-label="Photo of a question" onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} />
          </div>
          {!checked && text && <p role="status" className="cite">This is what I read in your photo. Correct it if needed, then press Ask. I can't read diagrams.</p>}
          {error && <p role="alert" className="error inline">{error}</p>}
        </form>
        <div aria-live="polite" className="turns">
          {turns.map((t) => <Turn key={t.id} doc={doc} turn={t} shown={shown} onShow={setShown} />)}
        </div>
      </div>
      {shown && <PageView doc={doc} shown={shown} />}
    </div>
  );
}

function Turn({ doc, turn, shown, onShow }: { doc: string; turn: Doubt; shown: Shown | null; onShow: (s: Shown) => void }) {
  const own = `${turn.language}-IN`;
  const [view, setView] = useState({ language: own, texts: turn.statements.map((s) => s.text) });
  const { busy, error, run } = useTask<"translate">();
  const translate = (language: string) => run("translate", async () => {
    setView({ language, texts: (await api.doubtText(doc, turn.id, language)).texts });
  });

  return (
    <article className="turn">
      <h2 lang="und"><Words of={turn.question} /></h2>
      {!turn.found && <p className="cite">Your notes don't cover this, so I answered from general knowledge.</p>}
      {turn.statements.length > 0 && (
        <>
          <ul className="statements" lang={view.language}>
            {turn.statements.map((s, i) => (
              <li key={i}><Words of={view.texts[i]} />{" "}
                {onPage(s) && <button className="chip" lang="en" aria-pressed={s === shown} onClick={() => onShow(s)}>Page {s.page}</button>}
                {turn.found && s.origin === "general" && <span className="aside" lang="en">Not in your notes</span>}
              </li>
            ))}
          </ul>
          {turn.partly && <p className="cite">I left out some points I couldn't confirm, so this may be incomplete.</p>}
          <div className="actions">
            <Listen key={view.language} label="Listen" load={() => api.doubtSpeech(doc, turn.id, view.language)} />
            <label className="select">Read in{" "}
              <select value={view.language} disabled={!!busy} onChange={(e) => void translate(e.target.value)}>
                {LANGUAGES.map(([id, name]) => <option key={id} value={`${id}-IN`} lang={id}>{name}</option>)}
              </select>
            </label>
            {busy && <span className="cite" role="status">Translating…</span>}
          </div>
          {(view.language !== own || !["en", "hi"].includes(turn.language)) && <p className="cite">Translated from the checked answer.</p>}
          {error && <p role="alert" className="error inline">{error}</p>}
        </>
      )}
    </article>
  );
}
