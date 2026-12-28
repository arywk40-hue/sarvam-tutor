import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type Language, type PaperCover, type PaperResult, type PaperSheet, type PaperRow, type Scheme, type Session } from "./api";
import { fromPaper } from "./cards";
import { draftOf, keepDraft, toRevise } from "./memory";
import { Recorder } from "./Recorder";
import { ANSWER_SECONDS, clock } from "./recording";
import { PageView, Pages, STATUS, useTask, type Shown } from "./shared";
import { Words } from "./Words";

const LENGTHS = {
  short: ["Short paper", "5 multiple choice, 3 written", "Up to 20 marks, 15 minutes"],
  full: ["Full paper", "10 multiple choice, 6 written", "Up to 40 marks, 30 minutes"],
  entrance: ["Entrance style", "15 multiple choice, 1 mark off if wrong", "Up to 60 marks, 15 minutes"],
};
type Length = keyof typeof LENGTHS;
const OWN: Scheme = { mcqs: 10, written: 2, minutes: 20, mcq_marks: 4, penalty: 1, written_marks: 5 };
const marks = (n: number) => `${n} ${n === 1 ? "mark" : "marks"}`;
const sum = (all: number[]) => Math.round(all.reduce((a, b) => a + b, 0) * 100) / 100;   // 3 × 0.66 must not show as 1.9800000000000002

/** A timed exam. `onRunning` locks the rest of the app until the paper is handed in. */
export function Paper({ doc, count, language, active, saved, onRunning, onScored, onPractise }: {
  doc: string; count: number; language: Language; active: boolean; saved: Session["paper"]; onRunning: (on: boolean) => void; onScored: () => void; onPractise: (page: number) => void;
}) {
  const [pages, setPages] = useState({ first: 1, last: count });
  const [length, setLength] = useState<Length | "own">("short");
  const [own, setOwn] = useState(OWN);
  const [typed, setTyped] = useState(own);   // the numbers as they are typed, for the total on the card
  const [cover, setCover] = useState<PaperCover | null>(saved?.cover ?? null);
  const [sheet, setSheet] = useState<{ paper: PaperSheet; ends: number } | null>(null);
  const [result, setResult] = useState<PaperResult | null>(saved?.result ?? null);
  const [times, setTimes] = useState<Record<string, number>>(() => (saved && draftOf(saved.cover.id)?.times) || {});
  const [running, setRunning] = useState(!!saved?.started && !saved.result);   // the clock runs on the server, also while the page was closed
  const [unsent, setUnsent] = useState(0);   // tries that could not reach the server. A count, so that each failure starts the next try
  const { busy, error, run } = useTask<"write" | "start" | "mark">();

  // The server restarted and lost the paper: never lock the student in.
  const gone = (e: unknown) => { if (e instanceof ApiError && e.code === "not_found") { setSheet(null); setCover(null); setRunning(false); onRunning(false); } };
  const write = () => run("write", async () => { setResult(null); setCover(await api.paper(doc, language, length === "own" ? own : length, pages)); });
  const start = () => run("start", async () => {
    const paper = await api.startPaper(doc, cover!.id).catch((e) => { gone(e); throw e; });
    setSheet({ paper, ends: Date.now() + paper.seconds_left * 1000 });
    setRunning(true); onRunning(true);
  });
  useEffect(() => { if (running && !sheet) void start(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const handIn = (choices: Record<string, number>, texts: Record<string, string>, spent: Record<string, number>) => run("mark", async () => {
    try { const r = await api.handIn(doc, cover!.id, choices, texts); setResult(r); toRevise(doc, fromPaper(r)); }
    catch (e) { gone(e); setUnsent((n) => (e instanceof ApiError && e.code === "offline" ? n + 1 : 0)); throw e; }
    setUnsent(0); setTimes(spent); setSheet(null); setRunning(false); onRunning(false); onScored();
  });
  const again = () => run("write", async () => { setCover(await api.paperAgain(doc, cover!.id)); setResult(null); });

  const problem = error && <p role="alert" className="error inline">{error}</p>;
  if (sheet && cover) return <Sheet doc={doc} cover={cover} sheet={sheet.paper} ends={sheet.ends} active={active} marking={busy === "mark"} unsent={unsent} problem={problem} onHandIn={handIn} />;
  if (result) return <Result doc={doc} result={result} times={times} busy={!!busy} problem={problem} onPractise={onPractise} onAgain={() => void again()} onNew={() => { setResult(null); setCover(null); }} />;
  if (cover && running) return (
    <div className="panel ready">
      <h1>Your paper is still running</h1>
      <p className="lede">Your answers are saved in this browser.</p>
      <button className="dark" onClick={() => void start()} disabled={!!busy}>{busy ? "Opening it…" : "Go back to it"}</button>
      {problem}
    </div>
  );
  if (cover) return (
    <div className="panel ready">
      <h1>Your paper is ready</h1>
      <p className="lede">{marks(cover.marks)} in {Math.round(cover.seconds / 60)} {cover.seconds === 60 ? "minute" : "minutes"}. {[cover.mcqs > 0 && `${cover.mcqs} multiple choice`, cover.written > 0 && `${cover.written} in your own words`].filter(Boolean).join(", ")}.
        {cover.penalty > 0 && ` ${marks(cover.mcq_marks)} for a right choice, ${cover.penalty} off for a wrong one, nothing for a blank.`} The clock can't be paused.</p>
      <button className="dark" onClick={() => void start()} disabled={!!busy}>{busy ? "Starting…" : "Start the clock"}</button>
      <button className="quiet" onClick={() => setCover(null)} disabled={!!busy}>Not now</button>
      {problem}
    </div>
  );
  return (
    <div className="panel ready">
      <h1>Sit a mock paper</h1>
      <p className="lede">A timed exam written from your notes. When time runs out it hands itself in, and you get marks with the page behind each one.</p>
      <fieldset className="lengths">
        <legend className="sr-only">Length of the paper</legend>
        {(Object.keys(LENGTHS) as Length[]).map((l) => (
          <label key={l}><input type="radio" name="length" checked={length === l} disabled={!!busy} onChange={() => setLength(l)} /><strong>{LENGTHS[l][0]}</strong><span>{LENGTHS[l][1]}</span><span>{LENGTHS[l][2]}</span></label>
        ))}
        <label><input type="radio" name="length" checked={length === "own"} disabled={!!busy} onChange={() => setLength("own")} /><strong>Your own</strong><span>You set everything</span><span>Up to {marks(sum([typed.mcqs * typed.mcq_marks, typed.written * typed.written_marks]))}, {typed.minutes} {typed.minutes === 1 ? "minute" : "minutes"}</span></label>
      </fieldset>
      {length === "own" && <OwnScheme value={own} onChange={(s) => { setOwn(s); setTyped(s); }} onType={setTyped} disabled={!!busy} />}
      <Pages count={count} value={pages} onChange={setPages} disabled={!!busy} />
      <button className="dark" onClick={() => void write()} disabled={!!busy}>{busy ? "Writing and checking your paper…" : "Write my paper"}</button>
      {busy && <p role="status" className="cite">This takes up to a minute.</p>}
      {problem}
    </div>
  );
}

/** Each number is put right when its field is left, so a paper that can't be marked is never asked for. */
function OwnScheme({ value, onChange, onType, disabled }: { value: Scheme; onChange: (s: Scheme) => void; onType: (s: Scheme) => void; disabled: boolean }) {
  const field = (name: keyof Scheme, label: string, min: number, max: number, step = 1) => (
    <label key={name}>{label}
      <input type="number" inputMode={step === 1 ? "numeric" : "decimal"} min={min} max={max} step={step} key={value[name]} defaultValue={value[name]} disabled={disabled}
             onChange={(e) => { const n = e.target.valueAsNumber; if (n >= min && n <= max) onType({ ...value, [name]: n }); }}
             onBlur={(e) => {
               const typed = e.target.value.trim() === "" ? value[name] : Number(e.target.value);
               const n = Math.min(max, Math.max(min, step === 1 ? Math.round(typed) : Math.round(typed * 100) / 100));
               e.target.value = String(n);
               const next = { ...value, [name]: n };
               if (!next.mcqs && !next.written) next[name === "mcqs" ? "written" : "mcqs"] = 1;
               next.penalty = Math.min(next.penalty, next.mcq_marks);
               onChange(next);
             }} />
    </label>
  );
  return (
    <fieldset className="scheme">
      <legend className="sr-only">Your own paper</legend>
      {field("minutes", "Minutes", 1, 180)}
      {field("mcqs", "Multiple choice questions", 0, 15)}
      {field("mcq_marks", "Marks for a right choice", .25, 20, .01)}
      {field("penalty", "Marks off for a wrong choice", 0, 20, .01)}
      {field("written", "Written questions", 0, 6)}
      {field("written_marks", "Marks for each written answer", .5, 20, .5)}
    </fieldset>
  );
}

type State = "answered" | "review" | "seen" | "new";
const STATES: Record<State, string> = { answered: "Answered", review: "Marked for review", seen: "Not answered", new: "Not seen yet" };

function Sheet({ doc, cover, sheet, ends, active, marking, unsent, problem, onHandIn }: {
  doc: string; cover: PaperCover; sheet: PaperSheet; ends: number; active: boolean; marking: boolean; unsent: number; problem: ReactNode;
  onHandIn: (choices: Record<string, number>, texts: Record<string, string>, times: Record<string, number>) => void;
}) {
  const [draft] = useState(() => draftOf(cover.id));
  const [at, setAt] = useState(draft?.at ?? 0);
  const [choices, setChoices] = useState<Record<string, number>>(draft?.choices ?? {});
  const [texts, setTexts] = useState<Record<string, string>>(draft?.texts ?? {});
  const [seen, setSeen] = useState<Record<string, boolean>>(draft?.seen ?? {});
  const [review, setReview] = useState<Record<string, boolean>>(draft?.review ?? {});
  const [asking, setAsking] = useState(false);
  const [recording, setRecording] = useState(false);
  const left = useSecondsLeft(ends);
  const offline = useOffline();
  const all = [...sheet.mcqs, ...sheet.written];
  const q = all[at];
  const mcq = sheet.mcqs[at];
  const has = (id: string) => id in choices || !!texts[id]?.trim();
  const answered = all.filter((x) => has(x.id)).length;
  const over = left <= 0;
  const locked = marking || over;

  // Time spent on each question, for the report.
  const times = useRef<Record<string, number>>(draft?.times ?? {});
  const since = useRef(Date.now());
  const count = () => { const now = Date.now(); times.current[q.id] = (times.current[q.id] ?? 0) + (now - since.current) / 1000; since.current = now; };
  const store = () => keepDraft({ id: cover.id, at, choices, texts, seen, review, times: times.current });
  useEffect(store, [at, choices, texts, seen, review]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const leave = () => { count(); store(); };
    window.addEventListener("pagehide", leave);
    return () => window.removeEventListener("pagehide", leave);
  });
  const question = useRef<HTMLHeadingElement>(null);
  const go = (n: number) => { count(); setSeen((s) => ({ ...s, [q.id]: true })); setAsking(false); setAt(n); requestAnimationFrame(() => question.current?.focus()); };

  const send = () => { sent.current = true; count(); store(); onHandIn(choices, texts, times.current); };
  // Free hosts put a quiet server to sleep after 15 minutes, and a paper would be lost with it.
  useEffect(() => { const t = window.setInterval(() => { api.awake().catch(() => {}); }, 240_000); return () => clearInterval(t); }, []);
  // Time up hands in once; a failure then waits for the button. A spoken answer in progress gets a few seconds to arrive.
  const sent = useRef(false);
  const [waited, setWaited] = useState(false);
  useEffect(() => { if (over) { const t = window.setTimeout(() => setWaited(true), 9000); return () => clearTimeout(t); } }, [over]);
  useEffect(() => {
    if (!over && !marking) sent.current = false;   // handing in early failed: time up must still hand in
    if (over && (!recording || waited) && !sent.current) send();
  });
  // No connection when time ran out: the answers are locked and saved, so keep trying until they arrive.
  useEffect(() => { if (over && unsent && !marking) { const t = window.setTimeout(send, 5000); return () => clearTimeout(t); } }, [over, unsent, marking]);  // eslint-disable-line react-hooks/exhaustive-deps

  const state = (id: string): State => (review[id] ? "review" : has(id) ? "answered" : seen[id] ? "seen" : "new");
  const section = (title: string, from: number, items: { id: string }[]) => items.length > 0 && (
    <section>
      <h2>{title}</h2>
      <ol>
        {items.map((x, i) => (
          <li key={x.id}><button className={`cell ${state(x.id)}`} aria-current={from + i === at ? "true" : undefined} disabled={locked || recording}
                                 aria-label={`Question ${from + i + 1}, ${STATES[state(x.id)].toLowerCase()}${review[x.id] && has(x.id) ? ", answered" : ""}`} onClick={() => go(from + i)}>{from + i + 1}</button></li>
        ))}
      </ol>
    </section>
  );

  return (
    <div className="panel">
      <div className="exam-bar">
        <span role="timer" aria-label="Time left" className={left <= 60 ? "time low" : "time"}>{clock(left)}</span>
        <span className="cite">{answered} of {all.length} answered</span>
        <button className="dark small" onClick={() => (asking || over ? send() : (setAsking(true)))} disabled={marking || recording}>
          {marking ? "Marking your paper…" : asking && !over ? "Yes, hand in" : "Hand in"}</button>
        {asking && !locked && <span role="status" className="ask-again">{answered < all.length ? `${all.length - answered} not answered. ` : ""}Hand in now?
          <button className="quiet" onClick={() => setAsking(false)}>Keep working</button></span>}
        {over && <span role="status" className="ask-again">Time is up.{unsent > 0 && " Your answers are saved. I'll hand them in as soon as the connection is back."}</span>}
        {offline && !over && <span role="status" className="ask-again">You're offline. Keep going: your answers are saved here, and the clock is still running.</span>}
        <span className="sr-only" aria-live="polite">{over ? "" : left <= 60 ? "One minute left" : left <= 300 ? "Five minutes left" : ""}</span>
        {!(over && unsent > 0) && problem}
      </div>
      <div className="exam">
        <div className="exam-q" key={q.id}>
          <p className="cite">Question {at + 1} of {all.length}. {mcq ? `${marks(cover.mcq_marks)}${cover.penalty ? `, ${cover.penalty} off for a wrong answer` : ""}` : marks(cover.written_marks)}</p>
          <h1 id="exam-question" ref={question} tabIndex={-1} className="question" lang={cover.language}><Words of={q.question} /></h1>
          {mcq ? (
            <div className="options pick" lang={cover.language} role="radiogroup" aria-labelledby="exam-question">
              {mcq.options.map((o, i) => (
                <label key={o}><input type="radio" name={q.id} disabled={locked} checked={choices[q.id] === i} onChange={() => setChoices((c) => ({ ...c, [q.id]: i }))} />
                  <span className="num" lang="en">{"ABCD"[i]}</span><span><Words of={o} /></span></label>
              ))}
            </div>
          ) : (
            <>
              <textarea aria-labelledby="exam-question" rows={6} maxLength={3000} value={texts[q.id] ?? ""} disabled={locked} placeholder="Type or speak, in any language"
                        onChange={(e) => { const v = e.target.value; setTexts((t) => ({ ...t, [q.id]: v })); }} />
              {active && !marking && (!over || recording) && (
                <Recorder limit={ANSWER_SECONDS} quiet cut={over} label="Speak this answer" onBusy={setRecording} send={(audio, signal) => api.transcribe(doc, audio, signal)}
                          onAnswer={(a) => setTexts((t) => ({ ...t, [q.id]: `${t[q.id] ?? ""} ${a.transcript}`.trim().slice(0, 3000) }))} />
              )}
            </>
          )}
          <div className="actions">
            {at > 0 && <button className="light" disabled={locked || recording} onClick={() => go(at - 1)}>Previous</button>}
            {at + 1 < all.length && <button className="dark" disabled={locked || recording} onClick={() => go(at + 1)}>Next</button>}
            <label className="flag"><input type="checkbox" disabled={locked} checked={!!review[q.id]} onChange={(e) => { const on = e.target.checked; setReview((r) => ({ ...r, [q.id]: on })); }} /> Mark for review</label>
            {mcq && q.id in choices && <button className="quiet" disabled={locked} onClick={() => setChoices(({ [q.id]: _, ...rest }) => rest)}>Clear answer</button>}
          </div>
        </div>
        <nav className="palette" aria-label="All questions">
          {section(sheet.written.length && sheet.mcqs.length ? "Section A" : "Questions", 0, sheet.mcqs)}
          {section(sheet.mcqs.length ? "Section B" : "Questions", sheet.mcqs.length, sheet.written)}
          <ul className="key">{(Object.keys(STATES) as State[]).map((k) => <li key={k}><span className={`cell ${k}`} aria-hidden="true" />{STATES[k]}</li>)}</ul>
          <p className="cite">Answers marked for review still count.</p>
        </nav>
      </div>
    </div>
  );
}

/** Uses the wall clock, so a sleeping laptop does not stop the exam. */
function useSecondsLeft(ends: number) {
  const [left, setLeft] = useState(() => Math.max(0, (ends - Date.now()) / 1000));
  useEffect(() => {
    const t = window.setInterval(() => setLeft(Math.max(0, (ends - Date.now()) / 1000)), 250);
    return () => clearInterval(t);
  }, [ends]);
  return Math.ceil(left);
}

function useOffline() {
  const [offline, setOffline] = useState(!navigator.onLine);
  useEffect(() => {
    const look = () => setOffline(!navigator.onLine);
    window.addEventListener("online", look); window.addEventListener("offline", look);
    return () => { window.removeEventListener("online", look); window.removeEventListener("offline", look); };
  }, []);
  return offline;
}

type Kind = "right" | "partly" | "wrong" | "skipped" | "unjudged";
const kind = (q: PaperRow): Kind => (!q.out_of ? "unjudged" : !q.answered ? "skipped" : q.marks >= q.out_of ? "right" : q.marks > 0 ? "partly" : "wrong");
const SHOW = { all: "All", mistakes: "Mistakes", skipped: "Skipped" };
type Show = keyof typeof SHOW;

function Result({ doc, result, times, busy, problem, onPractise, onAgain, onNew }: {
  doc: string; result: PaperResult; times: Record<string, number>; busy: boolean; problem: ReactNode;
  onPractise: (page: number) => void; onAgain: () => void; onNew: () => void;
}) {
  const [shown, setShown] = useState<(Shown & { id: string }) | null>(null);
  const [show, setShow] = useState<Show>("all");
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const rows = result.questions.map((q, i) => ({ q, n: i + 1, kind: kind(q) }));
  const picked = rows.filter((r) => show === "all" || (show === "skipped" ? r.kind === "skipped" : r.kind === "wrong" || r.kind === "partly"));
  const sections = (["mcq", "written"] as const).map((k) => ({ k, rows: rows.filter((r) => r.q.kind === k) })).filter((s) => s.rows.length);
  const lost = sum(rows.map((r) => Math.max(0, -r.q.marks)));
  return (
    <>
      <div className={shown ? "panel work open" : "panel work"}>
        <div className="column">
          <h1 tabIndex={-1} ref={heading}>You got {result.marks} of {result.out_of}</h1>
          <p className="cite">Finished in {clock(result.seconds_used)}.
            {lost > 0 && ` Wrong answers cost you ${marks(lost)}.`}
            {result.late && " It arrived after time was up, with your answers as they were when the clock ended."}{rows.some((r) => r.kind === "unjudged") && " Questions I couldn't judge are left out of the total."}</p>
          <div className="scores">
            <table>
              <thead><tr><th scope="col">Section</th><th scope="col">Marks</th><th scope="col">Right</th><th scope="col">Partly</th><th scope="col">Wrong</th><th scope="col">Skipped</th><th scope="col">Time</th></tr></thead>
              <tbody>
                {sections.map((s) => {
                  const c = (k: Kind) => s.rows.filter((r) => r.kind === k).length;
                  return (
                    <tr key={s.k}><th scope="row">{s.k === "mcq" ? "Multiple choice" : "Written"}</th>
                      <td>{sum(s.rows.map((r) => r.q.marks))} of {sum(s.rows.map((r) => r.q.out_of))}</td>
                      <td>{c("right")}</td><td>{s.k === "mcq" ? "–" : c("partly")}</td><td>{c("wrong")}</td><td>{c("skipped")}</td>
                      <td>{clock(s.rows.reduce((a, r) => a + (times[r.q.id] ?? 0), 0))}</td></tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {result.weak.length > 0 && (
            <div className="revise">
              <h2>Revise these first</h2>
              <ul className="rows">
                {result.weak.slice(0, 5).map((w) => (
                  <li key={w.page}><div><strong>{w.topic}</strong><span className="cite">Page {w.page}</span></div>
                    <button className="light small" onClick={() => onPractise(w.page)} aria-label={`Practise ${w.topic}, page ${w.page}`}>Practise</button></li>
                ))}
              </ul>
            </div>
          )}
          <h2>Answers</h2>
          <fieldset className="languages depth">
            <legend className="sr-only">Which questions to show</legend>
            {(Object.keys(SHOW) as Show[]).map((s) => <label key={s}><input type="radio" name="show" checked={show === s} onChange={() => setShow(s)} /><span>{SHOW[s]}</span></label>)}
          </fieldset>
          {!picked.length && <p>None in this paper.</p>}
          <ol className="marked">
            {picked.map(({ q, n }) => (
              <li key={q.id}>
                <h3 lang={result.language}><span className="num" lang="en">{n}</span><Words of={q.question} /></h3>
                <p><strong>{q.out_of ? `${q.marks} of ${q.out_of}` : "Not marked"}</strong>{" "}
                  <button className="chip" aria-pressed={shown?.id === q.id} onClick={() => setShown({ id: q.id, page: q.page, boxes: q.boxes })}>Page {q.page}</button>{" "}
                  <span className="cite">{clock(times[q.id] ?? 0)} spent</span></p>
                <Marked q={q} language={result.language} />
              </li>
            ))}
          </ol>
        </div>
        {shown && <PageView doc={doc} shown={shown} />}
      </div>
      <div className="next">
        <button className="dark" onClick={onNew} disabled={busy}>New paper</button>
        <button className="light" onClick={onAgain} disabled={busy}>Sit this paper again</button>
        {problem}
      </div>
    </>
  );
}

function Marked({ q, language }: { q: PaperRow; language: Language }) {
  if (q.kind === "mcq") return (
    <>
      <p><span className="cite">Your answer:</span> <span lang={language}><Words of={q.choice === null ? "None" : q.options[q.choice]!} /></span></p>
      {q.choice !== q.answer && <p><span className="cite">Correct answer:</span> <span lang={language}><Words of={q.options[q.answer]!} /></span></p>}
      <p lang={language}><Words of={q.explanation} /></p>
    </>
  );
  return (
    <>
      <p><span className="cite">Your answer:</span> <span lang="und">{q.text || "None"}</span></p>
      <ul className="expected" lang={language}>
        {q.points.map((p, i) => <li key={i}><span className={`badge ${p.status}`} lang="en">{STATUS[p.status]}</span><Words of={p.point} /></li>)}
      </ul>
    </>
  );
}
