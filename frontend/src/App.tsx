import { useEffect, useRef, useState } from "react";
import { api, type Doc, type Language, type Progress, type Session } from "./api";
import { Account, useAccount } from "./Account";
import { Chats } from "./PastChats";
import { allChats, chatOf, newChat, removeChat, saveChat, type Chat } from "./chats";
import { clearBrowser, isShared, setShared } from "./disk";
import { Doubts } from "./Doubts";
import { LessonView } from "./LessonView";
import { stopAudio } from "./Listen";
import { earlierProgress, forget, keep, keepNotes, keepProgress, keepRead, kept, onNotesAgain, restore, takeOut } from "./memory";
import { Paper } from "./Paper";
import { PlanView, TodayCard } from "./PlanView";
import { ProgressView } from "./ProgressView";
import { Quiz } from "./Quiz";
import { Revise } from "./Revise";
import { RevisionNotes } from "./RevisionNotes";
import { Languages, readyPages, useTask } from "./shared";
import { Viva } from "./Viva";

const MODES = { viva: "Viva Mode", doubts: "Ask a doubt", lesson: "Video lesson", quiz: "Quiz", paper: "Mock paper", revise: "Revise", progress: "Study plan" };
type Mode = keyof typeof MODES;
const MAX_SCAN_PAGES = 20;
const fresh = (doc: Doc): Session => ({ doc, doubts: [], viva: [], quiz: { questions: [], results: {} }, lesson: null, paper: null });
const NONE: Progress[] = [];
// On a phone the tabs scroll sideways: keep the open one in sight.
const intoView = (tab: HTMLElement | null) => { 
  const bar = tab?.parentElement;
  if (!tab || !bar) return;
  const left = tab.offsetLeft - bar.offsetLeft, hidden = left < bar.scrollLeft || left + tab.offsetWidth > bar.scrollLeft + bar.clientWidth;
  if (hidden) bar.scrollLeft = left - (bar.clientWidth - tab.offsetWidth) / 2;
};
let restoring: Promise<Session | null> | null = null;   // one request, although React runs effects twice in development

export function App() {
  const [doc, setDoc] = useState<Doc | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [language, setLanguage] = useState<Language>(kept()?.language ?? "en");
  const [mode, setMode] = useState<Mode>("viva");
  const [opening, setOpening] = useState(!!kept());   // bringing back the notes from before a refresh
  const [problem, setProblem] = useState("");
  const [news, setNews] = useState("");
  const [changing, setChanging] = useState(false);    // choosing other notes; the old ones stay until then
  const [practise, setPractise] = useState<{ pages: number[] } | null>(null);
  const [request, setRequest] = useState<{ question: string } | null>(null);   // a question from the study plan
  const [, scoredAgain] = useState(0);   // the plan reads new marks from the browser
  const [revising, setRevising] = useState(false);   // the notes would give the answers away
  const [exam, setExam] = useState(false);   // a paper is running: everything else waits
  const { busy, error, run } = useTask<"upload" | "sample" | "link" | "scan">();
  const [chat, setChat] = useState<Chat | null>(null);
  const [chats, setChats] = useState<Chat[]>([]);
  const listChats = () => void allChats().then(setChats);
  useEffect(listChats, []);
  const account = useAccount(() => {
    listChats();
    if (chat) void chatOf(chat.id).then((c) => { if (c) setChat((now) => (now?.id === c.id && now.turns.length !== c.turns.length ? c : now)); });   // it went on elsewhere
  });
  const changed = () => { listChats(); account.syncSoon(); };
  const picking = !opening && !problem && (!doc || changing);
  const ready = !!doc && !!session && !picking && !opening && !problem && doc.pages_with_text > 0;

  useEffect(() => { if (ready) readyPages(); }, [ready]);

  function open(s: Session, m: Mode) {
    setSession(s); setDoc(s.doc); setMode(s.paper?.started && !s.paper.result ? "paper" : m);
    setPractise(null); setRequest(null); setExam(false); setChanging(false); setProblem("");
  }
  /** The open chat, which is also the one that comes back after a refresh. */
  const talk = (c: Chat) => { stopAudio(); setChat(c); keep({ chat: c.id }); };
  async function add(doc: Doc, file: File | null) { await keepNotes(doc, language, file); setNews(""); talk(newChat(doc)); open(fresh(doc), "viva"); account.syncSoon(); }
  const upload = (file: File) => run("upload", async () => add(await api.upload(file), file));
  const sample = () => run("sample", async () => { const file = await sampleNotes(); await add(await api.upload(file), file); });
  const link = (url: string) => run("link", async () => add(await api.link(url), null));
  const scan = () => run("scan", async () => { const d = await api.scan(doc!.id, language); setDoc(d); await keepRead(d.id).catch(() => {}); });
  const go = (m: Mode) => { stopAudio(); setMode(m); keep({ mode: m }); };
  const speak = (l: Language) => { setLanguage(l); keep({ language: l }); };

  async function reopen() {
    setOpening(true); setProblem("");
    restoring ??= restore();
    try {
      const r = await restoring;
      const m = kept()?.mode;
      if (r) {
        const last = kept()?.chat, c = await chatOf(last) ?? newChat(r.doc, last ? [] : r.doubts);
        if (!last && c.turns.length) await saveChat(c).then(listChats);   // asked before chats were kept
        talk(c);
        open(r, m && m in MODES ? m as Mode : "doubts");
      }
    } catch (e) { setProblem((e as Error).message); }
    restoring = null; setOpening(false);
  }
  useEffect(() => { if (kept()) void reopen(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => onNotesAgain((again, restored) => {
    setDoc((d) => (d?.id === again.id ? again : d));   // scanned pages have to be read again
    if (!restored) setNews("The server had restarted, so I added your notes again. Your progress is kept, but viva and quiz questions from before may need a new start.");
  }), []);
  const drop = () => { stopAudio(); setDoc(null); setSession(null); setChat(null); setNews(""); setProblem(""); setChanging(false); void forget().then(changed); };
  async function openChat(c: Chat) {
    const now = await chatOf(c.id) ?? c;   // an answer may have arrived since the list was made
    if (now.doc === doc?.id && ready) { talk(now); go("doubts"); return; }
    if (!takeOut(now.doc)) { setProblem("This browser no longer has the notes of this chat."); return; }
    stopAudio(); setDoc(null); setSession(null); setChanging(false);
    keep({ chat: now.id, mode: "doubts" }); setLanguage(kept()?.language ?? "en");
    await reopen(); setNews("");
  }
  const dropChat = (c: Chat) => void removeChat(c.id).then(() => { changed(); if (c.id === chat?.id && doc) talk(newChat(doc)); });
  const scored = () => { if (doc) void keepProgress(doc.id).then(() => { scoredAgain((n) => n + 1); account.syncSoon(); }); };

  const shared = isShared();
  /** Leave nothing of this student, neither here nor on the server. */
  async function finish() { stopAudio(); await api.leave().catch(() => {}); await clearBrowser(); location.reload(); }

  const practisePages = (pages: number[]) => { setPractise({ pages }); go("viva"); };
  const practisePage = (page: number) => practisePages([page]);

  return (
    <div className={ready ? "app studying" : "app"}>
      <p className="notice"><Sparkles /><span>An independent project for the Sarvam Year-End Hackathon</span><Sparkles /></p>
      <header>
        <span className="brand">Sarvam Tutor</span>
        <div className="session">
          {doc && !picking && !opening && <>
            {doc.url ? <a className="file" title={doc.name} href={doc.url} target="_blank" rel="noreferrer">{doc.name}</a> : <span className="file" title={doc.name}>{doc.name}</span>}
            <button className="light small" onClick={() => { stopAudio(); setChanging(true); }} disabled={!!busy || exam}>Change notes</button>
          </>}
          {shared && <button className="light small" onClick={() => void finish()} disabled={exam}>Finish and clear</button>}
          <Account account={account} disabled={exam} />
        </div>
      </header>
      <main>
        {!ready && (
          <div className="hero">
            <h1>{opening || problem ? "Welcome back" : doc && !picking ? "These notes are scanned" : "Practise your viva, out loud"}</h1>
            <p className="lede">{opening || problem ? "Your notes and progress are saved." : doc && !picking ? "I need to read the pages before we can start." : "An examiner for your own notes. It asks, you answer in Hindi, English or a mix, and then your page is marked: green for what you said, red for what you left out."}</p>
          </div>
        )}
        {error && <p role="alert" className="error">{error}</p>}
        <div className="stage">
          <div className="frame">
            {opening && <div className="panel ready"><p role="status">Bringing back your notes…</p></div>}
            {!opening && problem && (
              <div className="panel ready">
                <p role="alert" className="error inline">{problem}</p>
                <button className="dark" onClick={() => void reopen()}>Try again</button>
                <button className="quiet" onClick={drop}>Forget these notes, chats and progress</button>
              </div>
            )}
            {picking && <Drop busy={busy} onFile={upload} onSample={sample} onLink={link} shared={shared} onShared={(on) => { if (on) { setShared(true); location.reload(); } else void finish(); }} where={shared ? "Nothing is kept on this computer. Press Finish and clear, or close this tab, when you are done." : account.person ? "Your notes and chats are saved in your account. Nobody else can see them." : account.client ? "You can study without signing in. Your notes and chats are then saved only in this browser, and nobody else who opens this site sees them." : "No login needed. Your notes and chats are saved in this browser, so other people who open this site see only their own."} />}
            {picking && doc && (
              <div className="next">
                <span>{doc.name} stays saved, with its chats and progress.</span>
                <button className="light" onClick={() => void reopen()} disabled={!!busy}>Back to {doc.name}</button>
                <button className="quiet" onClick={drop} disabled={!!busy}>Forget these notes, chats and progress</button>
              </div>
            )}
            {picking && chats.length > 0 && (
              <section className="panel earlier" aria-label="Past chats">
                <h2>Pick up where you left off</h2>
                <Chats chats={chats.slice(0, 6)} onOpen={(c) => { if (!busy) void openChat(c); }} onRemove={dropChat} />
              </section>
            )}
            {doc && !picking && !opening && !problem && !ready && (
              <div className="panel ready">
                <h2>What language are the notes in?</h2>
                <Languages value={language} onChange={speak} />
                <ScanButton doc={doc} busy={busy === "scan"} onScan={scan} />
              </div>
            )}
            {doc && session && chat && ready && (
              <>
                <div className="bar-top">
                  <nav className="modes" aria-label="Ways to study">
                    {(Object.keys(MODES) as Mode[]).map((m) => (
                      <button key={m} ref={m === mode ? intoView : undefined} aria-current={m === mode ? "page" : undefined} disabled={exam && m !== mode} onClick={() => go(m)}>{MODES[m]}</button>
                    ))}
                  </nav>
                  <Languages value={language} onChange={speak} disabled={exam} />
                </div>
                {doc.scanned_pages > 0 && (
                  <div className="next scan">
                    <span>{doc.scanned_pages} of {doc.pages} pages are scanned, so I can't use them yet.</span>
                    <ScanButton doc={doc} busy={busy === "scan"} onScan={scan} />
                  </div>
                )}
                {news && <p className="next" role="status">{news} <button className="quiet" onClick={() => setNews("")}>OK</button></p>}
                {doc.note && <p className="next">{doc.note}</p>}
                {/* Modes stay mounted, so switching between them keeps the conversation. */}
                <div className="mode" hidden={mode !== "doubts"}><Doubts key={chat.id} calls={account.calls} doc={doc.id} language={language} active={mode === "doubts"} chat={chat} chats={chats} onSaved={changed} request={request} card={<TodayCard doc={doc.id} onViva={() => go("viva")} onPlan={() => go("progress")} />} onNew={() => talk(newChat(doc))} onOpen={(c) => void openChat(c)} onRemove={dropChat} /></div>
                <div className="mode" hidden={mode !== "lesson"}><LessonView key={doc.id} doc={doc.id} language={language} active={mode === "lesson"} saved={session.lesson} onPractise={practisePage} /></div>
                <div className="mode" hidden={mode !== "viva"}><Viva key={doc.id} doc={doc.id} language={language} active={mode === "viva"} practise={practise} saved={session.viva} onScored={scored} onLearn={() => go("doubts")} onExplain={(question) => { go("doubts"); setRequest({ question }); }} onPlan={() => go("progress")} /></div>
                <div className="mode" hidden={mode !== "quiz"}><Quiz key={doc.id} doc={doc.id} count={doc.pages} language={language} saved={session.quiz} onScored={scored} /></div>
                <div className="mode" hidden={mode !== "paper"}><Paper key={doc.id} doc={doc.id} count={doc.pages} language={language} active={mode === "paper"} saved={session.paper} onRunning={setExam} onScored={scored} onPractise={practisePage} /></div>
                <div className="mode" hidden={mode !== "revise"}>
                  {mode === "revise" && <Revise key={doc.id} doc={doc.id} name={doc.name} onBusy={setRevising} />}
                  <div className="mode" hidden={revising}><RevisionNotes key={doc.id} doc={doc.id} name={doc.name} count={doc.pages} language={language} /></div>
                </div>
                {mode === "progress" && <PlanView key={doc.id} doc={doc.id} onGo={go} onViva={practisePages} onChanged={account.syncSoon} onExplain={(question) => { go("doubts"); setRequest({ question }); }} />}
                {mode === "progress" && <ProgressView doc={doc.id} earlier={earlierProgress(doc.id) ?? NONE} onPractise={practisePage} />}
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}

function ScanButton({ doc, busy, onScan }: { doc: Doc; busy: boolean; onScan: () => void }) {
  const n = Math.min(doc.scanned_pages, MAX_SCAN_PAGES);
  const what = doc.scanned_pages > n ? `the next ${n} pages` : n === 1 ? "the scanned page" : `the ${n} scanned pages`;
  return <button className="dark" onClick={onScan} disabled={busy}>{busy ? "Reading the scan. This can take a minute…" : `Read ${what}`}</button>;
}

/** Notes that come with the app, so that anyone can try it without a PDF of their own. */
async function sampleNotes(): Promise<File> {
  const reply = await fetch("/sample-notes.pdf").catch(() => null);
  if (!reply?.ok) throw new Error("The sample notes did not load. Check your connection, then try again.");
  return new File([await reply.blob()], "Machine learning notes (sample).pdf", { type: "application/pdf" });
}

function Drop({ busy, onFile, onSample, onLink, where, shared, onShared }: { where: string; shared: boolean; onShared: (on: boolean) => void; busy: string | null; onFile: (f: File) => void; onSample: () => void; onLink: (url: string) => void }) {
  const [url, setUrl] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const pick = (files: FileList | null) => { const f = files?.[0]; if (f && !busy) onFile(f); };
  return (
    <div className={over ? "panel drop over" : "panel drop"}
         onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
         onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files); }}>
      <svg viewBox="0 0 48 48" aria-hidden="true">
        <path d="M13 5h15l10 10v24a4 4 0 0 1-4 4H13a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4Z" /><path d="M28 5v10h10M23.5 35V23m-5 5 5-5 5 5" />
      </svg>
      <h2>Drop your lecture PDF here</h2>
      <p>Typed or scanned notes</p>
      <div className="pick">
        <button className="dark" disabled={!!busy} onClick={() => input.current?.click()}>{busy === "upload" ? "Reading your PDF…" : "Choose a PDF"}</button>
        <button className="light" disabled={!!busy} onClick={onSample}>{busy === "sample" ? "Opening the sample…" : "Try sample notes"}</button>
      </div>
      <input ref={input} type="file" accept="application/pdf,.pdf" hidden aria-label="Lecture PDF"
             onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
      <form className="link" onSubmit={(e) => { e.preventDefault(); if (url.trim() && !busy) onLink(url); }}>
        <label htmlFor="link">Or paste a link to a website, research paper or GitHub repo</label>
        <div>
          <input id="link" type="text" inputMode="url" autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={2000}
                 placeholder="https://arxiv.org/abs/1706.03762" value={url} onChange={(e) => setUrl(e.target.value)} />
          <button type="submit" className="light" disabled={!!busy || !url.trim()}>{busy === "link" ? "Reading the page…" : "Add link"}</button>
        </div>
      </form>
      <p className="private">{where}</p>
      <label className="shared"><input type="checkbox" checked={shared} disabled={!!busy} onChange={(e) => onShared(e.target.checked)} /> This is a shared computer. Don't keep anything here.</label>
    </div>
  );
}

function Sparkles() {
  return (
    <svg className="sparkles" viewBox="0 0 60 14" aria-hidden="true">
      {[[8, 3], [27, 4.5], [50, 6.5]].map(([x, r]) => (
        <path key={x} opacity={r / 7} d={`M${x} ${7 - r}Q${x} 7 ${x + r} 7Q${x} 7 ${x} ${7 + r}Q${x} 7 ${x - r} 7Q${x} 7 ${x} ${7 - r}Z`} />
      ))}
    </svg>
  );
}
