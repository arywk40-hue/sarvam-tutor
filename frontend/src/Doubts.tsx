import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { api, type Depth, type Doubt, type Language } from "./api";
import { Chats } from "./PastChats";
import { joinTurns, saveTurn, talkOf, type Chat } from "./chats";
import { Call } from "./Call";
import { Listen } from "./Listen";
import { shrink } from "./photo";
import { Recorder } from "./Recorder";
import { blocks, copyText, type Block } from "./markup";
import { LANGUAGES, PageView, useTask, type Shown } from "./shared";
import { Words } from "./Words";

const loadAnswer = () => import("./Answer");   // KaTeX is large, so it loads after the page does
const Answer = lazy(loadAnswer);
const LONGEST = 1000;
const STARTERS = ["What is my professor trying to teach here?", "Explain everything from the basics", "Which questions can come in the exam?", "Kuch samajh nahi aaya, simple mein batao"];
const FOLLOW_UPS = ["Explain it more simply", "Give me an example", "Go deeper"];
const wide = () => window.matchMedia("(min-width: 62rem)").matches;
const cited = (d: Doubt | undefined): Shown | null => {
  const s = d?.statements.find((x) => x.page !== null);
  return s ? { page: s.page!, boxes: s.boxes } : null;
};

export function Doubts({ doc, calls, language, active, chat, chats, onSaved, onNew, onOpen, onRemove, card, request }: {
  card: ReactNode; request: { question: string } | null; doc: string; calls: boolean; language: Language; active: boolean; chat: Chat; chats: Chat[]; onSaved: () => void; onNew: () => void; onOpen: (c: Chat) => void; onRemove: (c: Chat) => void;
}) {
  const saved = chat.turns;
  const [listed, setListed] = useState(false);
  const [calling, setCalling] = useState(false);
  useEffect(() => { if (!active) setCalling(false); }, [active]);   // coming back must not start another call
  const [text, setText] = useState("");
  const [depth, setDepth] = useState<Depth>("brief");
  const [turns, setTurns] = useState<Doubt[]>(saved);
  useEffect(() => { setTurns((now) => { const all = joinTurns(chat.turns, now); return all.length === now.length ? now : all; }); }, [chat]);   // from another device
  const [waiting, setWaiting] = useState<string | null>(null);   // the question that is being answered, or that failed
  const [shown, setShown] = useState<Shown | null>(() => (wide() ? cited(saved[saved.length - 1]) : null));
  const closed = useRef(false);   // a student who closed the page does not want it back with every answer
  const asking = useTask<"ask">(), photo = useTask<"photo">();
  const [checked, setChecked] = useState(true);   // text read from a photo waits for the student's eye
  const picker = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const thread = useRef<HTMLDivElement>(null);

  // The newest question goes to the top of the chat, so its answer is read from the start.
  const [drawn, setDrawn] = useState(false);
  useEffect(() => { loadAnswer().then(() => setDrawn(true), () => {}); }, []);
  const count = turns.length + (waiting ? 1 : 0);
  useLayoutEffect(() => {
    const t = thread.current, last = t?.lastElementChild as HTMLElement | null;
    if (active && t && last && count) t.scrollTo({ top: last.offsetTop - 20, behavior: "instant" });
  }, [count, active, drawn]);
  useEffect(() => {   // the box grows with the question
    const b = box.current;
    if (b && active) { b.style.height = "auto"; b.style.height = `${Math.min(b.scrollHeight, 180)}px`; }
  }, [text, active]);

  const ask = (question: string) => {
    const q = question.trim();
    if (q.length < 2 || asking.busy) return;
    if (question === text) setText("");
    setChecked(true); setWaiting(q);
    void asking.run("ask", async () => {
      const turn = await api.doubt(doc, q, language, depth, talkOf(turns));
      void saveTurn(chat, turn).then(onSaved);
      setTurns((all) => [...all, turn]);
      setWaiting(null);
      const at = cited(turn);
      if (at && wide() && !closed.current) setShown(at);
    });
  };
  const handled = useRef<typeof request>(null);
  useEffect(() => { if (request && request !== handled.current) { handled.current = request; ask(request.question); } });   // from the study plan
  const read = (file: File | undefined) => {
    if (file) void photo.run("photo", async () => {
      const { text: found } = await api.readPhoto(doc, await shrink(file), language);
      setText(found.slice(0, LONGEST)); setChecked(false); box.current?.focus();
    });
  };
  const show = (s: Shown) => { closed.current = false; setShown(s); };
  const busy = !!asking.busy;

  return (
    <div className={shown ? "panel chat open" : "panel chat"}>
      <section className="talk" aria-label="Chat about your notes">
        <div className="chat-top">
          {chats.length > 0 && <button className="tool" aria-expanded={listed} onClick={() => setListed(!listed)}>Past chats</button>}
          {count > 0 && <button className="tool" onClick={onNew}>New chat</button>}
        </div>
        <div className="thread" ref={thread} role="log" aria-live="polite">
          {!count && (
            <div className="hello">
              <h1>What's confusing you?</h1>
              <p>Ask in your own words. I'll explain it from your notes and show you the page.</p>
              <div className="starters">{STARTERS.map((s) => <button key={s} onClick={() => ask(s)}>{s}</button>)}</div>
              {card}
            </div>
          )}
          {turns.map((t, i) => (
            <Turn key={t.id} doc={doc} turn={t} shown={shown} onShow={show}
                  followUps={i === turns.length - 1 && !waiting && !t.statements.some((s) => s.origin === "chat") ? ask : undefined} />
          ))}
          {waiting && (
            <article className="turn">
              <h2 className="asked" lang="und">{waiting}</h2>
              {busy ? <p className="thinking" role="status"><i /><i /><i /><span>Reading your notes</span></p>
                : asking.error && (
                  <div className="failed" role="alert">
                    <p>{asking.error}</p>
                    <button className="light small" onClick={() => ask(waiting)}>Try again</button>
                    <button className="quiet" onClick={() => { setText(waiting); setWaiting(null); box.current?.focus(); }}>Change the question</button>
                  </div>
                )}
            </article>
          )}
        </div>
        {calling && active ? <Call doc={doc} language={language} about={turns[turns.length - 1]?.question ?? ""} onClose={() => setCalling(false)} /> : <form className="composer" onSubmit={(e) => { e.preventDefault(); ask(text); }}>
          {!checked && text && <p role="status" className="cite">This is what I read in your photo. Correct it if needed, then send it. I can't read diagrams.</p>}
          {photo.error && <p role="alert" className="error inline">{photo.error}</p>}
          <label htmlFor="doubt" className="sr-only">Your question</label>
          <textarea id="doubt" ref={box} rows={1} spellCheck={false} maxLength={LONGEST} value={text} placeholder="Ask anything about your notes"
                    onPaste={(e) => { const f = [...e.clipboardData.files].find((x) => x.type.startsWith("image/")); if (f) { e.preventDefault(); read(f); } }}
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); ask(text); } }} />
          <div className="tools">
            <button type="button" className="tool" disabled={!!photo.busy} onClick={() => picker.current?.click()}>{photo.busy ? "Reading your photo…" : "Photo"}</button>
            <input ref={picker} type="file" accept="image/*" hidden aria-label="Photo of a question" onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} />
            {active && <Recorder quiet label="Speak" busyLabel="Writing it down…" send={(audio, signal) => api.dictate(doc, audio, signal)}
                                 onAnswer={(a) => { setText(a.transcript.slice(0, LONGEST)); box.current?.focus(); }} />}
            <button type="button" className="tool" aria-pressed={depth === "detailed"} onClick={() => setDepth(depth === "brief" ? "detailed" : "brief")}>Detailed answer</button>
            {calls && <button type="button" className="tool" disabled={busy} onClick={() => setCalling(true)}>Call the tutor</button>}
            <button type="submit" className="send" aria-label="Ask" disabled={busy || text.trim().length < 2}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6" /></svg>
            </button>
          </div>
        </form>}
      </section>
      {listed && (
        <div className="drawer" role="dialog" aria-label="Past chats" onKeyDown={(e) => { if (e.key === "Escape") setListed(false); }}>
          <div className="drawer-top"><h2>Past chats</h2><button className="quiet" autoFocus onClick={() => setListed(false)}>Close</button></div>
          <Chats chats={chats} open={chat.id} onOpen={(c) => { setListed(false); if (c.id !== chat.id) onOpen(c); }} onRemove={onRemove} />
        </div>
      )}
      {shown && (
        <aside className="source" aria-label="Page from your notes">
          <button className="quiet" onClick={() => { closed.current = true; setShown(null); }}>Close</button>
          <PageView doc={doc} shown={shown} />
        </aside>
      )}
    </div>
  );
}

function Turn({ doc, turn, shown, onShow, followUps }: {
  doc: string; turn: Doubt; shown: Shown | null; onShow: (s: Shown) => void; followUps?: (question: string) => void;
}) {
  const own = `${turn.language}-IN`;
  const [view, setView] = useState({ language: own, texts: turn.statements.map((s) => s.text), headings: turn.statements.map((s) => s.heading ?? "") });
  const { busy, error, run } = useTask<"translate">();
  const [copied, setCopied] = useState(false);
  const all = blocks(turn.statements, view.texts, view.headings);
  const outside = turn.found && all.some((b) => b.from.origin === "general");
  const translate = (language: string) => run("translate", async () => {
    const { texts, headings } = await api.doubtText(doc, turn.id, language);
    setView({ language, texts, headings });
  });
  const copy = () => navigator.clipboard?.writeText(copyText(all)).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1600); }, () => {});
  const label = (b: Block) => {
    const page = b.from.page;
    if (page !== null) {
      const here = shown?.page === page && shown.boxes[0]?.join() === b.boxes[0]?.join();
      return <button className="chip" lang="en" aria-pressed={here} onClick={() => onShow({ page, boxes: b.boxes })}>Page {page}</button>;
    }
    return outside && b.from.origin === "general" && <span className="aside" lang="en">Not in your notes</span>;
  };

  return (
    <article className="turn">
      <h2 className="asked" lang="und"><Words of={turn.question} /></h2>
      <div className="answer">
        {!turn.found && <p className="cite">Your notes don't cover this, so I answered from general knowledge.</p>}
        <div className="prose" lang={view.language}><Suspense fallback={null}><Answer of={all} label={label} /></Suspense></div>
        {turn.partly && <p className="cite">I left out some points I couldn't confirm, so this may be incomplete.</p>}
        <div className="under">
          <Listen key={view.language} label="Listen" load={() => api.doubtSpeech(doc, turn.id, view.language)} />
          <button className="light" onClick={() => void copy()}>{copied ? "Copied" : "Copy"}</button>
          <label className="read-in">Read in <select value={view.language} disabled={!!busy} onChange={(e) => void translate(e.target.value)}>
            {LANGUAGES.map(([id, name]) => <option key={id} value={`${id}-IN`} lang={id}>{name}</option>)}
          </select></label>
          {busy && <span className="cite" role="status">Translating…</span>}
        </div>
        {(view.language !== own || !["en", "hi"].includes(turn.language)) && <p className="cite">Translated from the checked answer.</p>}
        {error && <p role="alert" className="error inline">{error}</p>}
        {followUps && <div className="starters after">{FOLLOW_UPS.map((f) => <button key={f} onClick={() => followUps(f)}>{f}</button>)}</div>}
      </div>
    </article>
  );
}
