import { useEffect, useRef, useState } from "react";
import { api, type Doc, type Language, type Progress, type Session } from "./api";
import { Doubts } from "./Doubts";
import { LessonView } from "./LessonView";
import { stopAudio } from "./Listen";
import { earlierProgress, forget, keep, keepNotes, keepProgress, kept, onNotesAgain, restore } from "./memory";
import { Paper } from "./Paper";
import { ProgressView } from "./ProgressView";
import { Quiz } from "./Quiz";
import { Revise } from "./Revise";
import { RevisionNotes } from "./RevisionNotes";
import { Languages, useTask } from "./shared";
import { Viva } from "./Viva";

const MODES = { doubts: "Ask a doubt", lesson: "Video lesson", viva: "Viva Mode", quiz: "Quiz", paper: "Mock paper", revise: "Revise", progress: "Progress" };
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
  const [mode, setMode] = useState<Mode>("doubts");
  const [opening, setOpening] = useState(!!kept());   // bringing back the notes from before a refresh
  const [problem, setProblem] = useState("");
  const [news, setNews] = useState("");
  const [changing, setChanging] = useState(false);    // choosing other notes; the old ones stay until then
  const [practise, setPractise] = useState<{ page: number } | null>(null);
  const [revising, setRevising] = useState(false);   // the notes would give the answers away
  const [exam, setExam] = useState(false);   // a paper is running: everything else waits
  const { busy, error, run } = useTask<"upload" | "link" | "scan">();
  const picking = !opening && !problem && (!doc || changing);
  const ready = !!doc && !!session && !picking && !opening && !problem && doc.pages_with_text > 0;

  function open(s: Session, m: Mode) {
    setSession(s); setDoc(s.doc); setMode(s.paper?.started && !s.paper.result ? "paper" : m);
    setPractise(null); setExam(false); setChanging(false); setProblem("");
  }
  async function add(doc: Doc, file: File | null) { await keepNotes(doc, language, file); setNews(""); open(fresh(doc), "doubts"); }
  const upload = (file: File) => run("upload", async () => add(await api.upload(file), file));
  const link = (url: string) => run("link", async () => add(await api.link(url), null));
  const scan = () => run("scan", async () => { setDoc(await api.scan(doc!.id, language)); });
  const go = (m: Mode) => { stopAudio(); setMode(m); keep({ mode: m }); };
  const speak = (l: Language) => { setLanguage(l); keep({ language: l }); };

  async function reopen() {
    setOpening(true); setProblem("");
    restoring ??= restore();
    try {
      const r = await restoring;
      const m = kept()?.mode;
      if (r) open(r, m && m in MODES ? m as Mode : "doubts");
    } catch (e) { setProblem((e as Error).message); }
    restoring = null; setOpening(false);
  }
  useEffect(() => { if (kept()) void reopen(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => onNotesAgain((again) => {
    setDoc((d) => (d?.id === again.id ? again : d));   // scanned pages have to be read again
    setNews("The server had restarted, so I added your notes again. Your progress is kept, but questions from before may need a new start.");
  }), []);
  const drop = () => { stopAudio(); setDoc(null); setSession(null); setNews(""); setProblem(""); setChanging(false); void forget(); };
  const scored = () => { if (doc) keepProgress(doc.id); };

  const practisePage = (page: number) => { setPractise({ page }); go("viva"); };

  return (
    <div className={ready ? "app studying" : "app"}>
      <p className="notice"><Sparkles /><span>An independent project for the Sarvam Year-End Hackathon</span><Sparkles /></p>
      <header>
        <span className="brand">Sarvam Tutor</span>
        {doc && !picking && !opening && (
          <div className="session">
            {doc.url ? <a className="file" title={doc.name} href={doc.url} target="_blank" rel="noreferrer">{doc.name}</a> : <span className="file" title={doc.name}>{doc.name}</span>}
            <button className="light small" onClick={() => { stopAudio(); setChanging(true); }} disabled={!!busy || exam}>Change notes</button>
          </div>
        )}
      </header>
      <main>
        {!ready && (
          <div className="hero">
            <h1>{opening || problem ? "Welcome back" : doc && !picking ? "These notes are scanned" : "Learn from your notes, out loud"}</h1>
            <p className="lede">{opening || problem ? "Your notes and progress are saved in this browser." : doc && !picking ? "I need to read the pages before we can start." : "Add a PDF, a website, a research paper or a GitHub repo. Ask doubts, watch a lesson, face a viva and take quizzes in 11 Indian languages, and see the page behind every answer."}</p>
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
                <button className="quiet" onClick={drop}>Forget these notes and my progress</button>
              </div>
            )}
            {picking && <Drop busy={busy} onFile={upload} onLink={link} />}
            {picking && doc && (
              <div className="next">
                <span>New notes replace {doc.name}, with its progress and revision questions.</span>
                <button className="light" onClick={() => void reopen()} disabled={!!busy}>Back to {doc.name}</button>
                <button className="quiet" onClick={drop} disabled={!!busy}>Forget these notes and my progress</button>
              </div>
            )}
            {doc && !picking && !opening && !problem && !ready && (
              <div className="panel ready">
                <h2>What language are the notes in?</h2>
                <Languages value={language} onChange={speak} />
                <ScanButton doc={doc} busy={busy === "scan"} onScan={scan} />
              </div>
            )}
            {doc && session && ready && (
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
                <div className="mode" hidden={mode !== "doubts"}><Doubts key={doc.id} doc={doc.id} language={language} active={mode === "doubts"} saved={session.doubts} /></div>
                <div className="mode" hidden={mode !== "lesson"}><LessonView key={doc.id} doc={doc.id} language={language} active={mode === "lesson"} saved={session.lesson} onPractise={practisePage} /></div>
                <div className="mode" hidden={mode !== "viva"}><Viva key={doc.id} doc={doc.id} language={language} active={mode === "viva"} practise={practise} saved={session.viva} onScored={scored} /></div>
                <div className="mode" hidden={mode !== "quiz"}><Quiz key={doc.id} doc={doc.id} count={doc.pages} language={language} saved={session.quiz} onScored={scored} /></div>
                <div className="mode" hidden={mode !== "paper"}><Paper key={doc.id} doc={doc.id} count={doc.pages} language={language} active={mode === "paper"} saved={session.paper} onRunning={setExam} onScored={scored} onPractise={practisePage} /></div>
                <div className="mode" hidden={mode !== "revise"}>
                  {mode === "revise" && <Revise key={doc.id} doc={doc.id} name={doc.name} onBusy={setRevising} />}
                  <div className="mode" hidden={revising}><RevisionNotes key={doc.id} doc={doc.id} name={doc.name} count={doc.pages} language={language} /></div>
                </div>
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

function Drop({ busy, onFile, onLink }: { busy: string | null; onFile: (f: File) => void; onLink: (url: string) => void }) {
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
      <button className="dark" disabled={!!busy} onClick={() => input.current?.click()}>{busy === "upload" ? "Reading your PDF…" : "Choose a PDF"}</button>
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
