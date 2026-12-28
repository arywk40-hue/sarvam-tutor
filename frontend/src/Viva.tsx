import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, type Answer, type Grade, type Language, type Question, type Session, type Source, type Status } from "./api";
import { fromViva } from "./cards";
import { Listen } from "./Listen";
import { toRevise } from "./memory";
import { Recorder } from "./Recorder";
import { ANSWER_SECONDS } from "./recording";
import { mains, result, ROUND, rounds } from "./round";
import { PageView, STATUS, useTask } from "./shared";
import { TypeAnswer } from "./TypeAnswer";
import { Words } from "./Words";

interface Asked { q: Question; source: Source | null; answer: Answer | null; grade: Grade | null; followed: boolean }

/** `practise` asks about certain pages. It comes from the progress report and the study plan. */
export function Viva({ doc, language, active, practise, saved, onScored, onLearn, onExplain, onPlan }: {
  doc: string; language: Language; active: boolean; practise: { pages: number[] } | null; saved: Session["viva"]; onScored: () => void; onLearn: () => void; onExplain: (question: string) => void; onPlan: () => void;
}) {
  const [asked, setAsked] = useState<Asked[]>(() => saved.map((a) => ({ ...a, source: null })));
  const [at, setAt] = useState(Math.max(0, saved.length - 1));
  const [ended, setEnded] = useState(false);   // showing the result of the viva that the open question belongs to
  const [within, setWithin] = useState<number[] | undefined>();   // the pages of this viva; all of them when not set
  const { busy, error, run } = useTask<"ask" | "follow" | "grade" | "source">();
  const current = asked[at];
  const id = current?.q.id;

  const change = (qid: string, part: Partial<Asked>) => setAsked((all) => all.map((a) => (a.q.id === qid ? { ...a, ...part } : a)));
  function add(q: Question) {
    setAsked((all) => [...all, { q, source: null, answer: null, grade: null, followed: false }]);
    setAt(asked.length); setEnded(false);
  }
  const ask = (pages?: number[]) => run("ask", async () => { setWithin(pages); add(await api.ask(doc, language, pages)); });
  const grade = (qid: string) => run("grade", async () => {
    const g = await api.grade(doc, qid);
    const q = asked.find((a) => a.q.id === qid)?.q;
    change(qid, { grade: g });
    if (q) toRevise(doc, fromViva(q, g));
    onScored();
  });
  const reveal = () => run("source", async () => { change(id, { source: await api.source(doc, id) }); });
  const followUp = () => run("follow", async () => { const q = await api.followUp(doc, id); change(id, { followed: true }); add(q); });

  const handled = useRef(practise);
  useEffect(() => {
    if (practise && practise !== handled.current) { handled.current = practise; void ask(practise.pages); }
  });

  const problem = error && <p role="alert" className="error inline">{error}</p>;
  if (!current) {
    return (
      <div className="panel ready">
        <h1>Ready for your viva?</h1>
        <p className="lede">Three questions from your notes. Answer aloud or type, in Hindi, English or a mix. Then your own page is marked: green for what you said, red for what you left out.</p>
        <button className="dark" onClick={() => void ask()} disabled={!!busy}>{busy ? "Reading your notes…" : "Start the viva"}</button>
        {!busy && <div className="actions"><button className="quiet" onClick={onLearn}>Ask a doubt first</button><button className="quiet" onClick={onPlan}>Plan my days</button></div>}
        {problem}
      </div>
    );
  }
  const all = rounds(asked);
  const round = all.find((r) => r.includes(current)) ?? [];
  const last = round === all[all.length - 1];
  if (ended) {
    return <Ending of={round} busy={!!busy} problem={problem} onPractise={(page) => void ask([page])} onAgain={() => void ask()} onBack={() => setEnded(false)} />;
  }
  const full = mains(round) === ROUND;
  const number = mains(round.slice(0, round.indexOf(current) + 1));
  const points = current.grade?.points ?? current.source?.points;
  return (
    <>
      <nav className="tabs" aria-label="Questions so far">
        {asked.map((a, i) => (
          <button key={a.q.id} aria-current={i === at ? "true" : undefined} onClick={() => setAt(i)}>
            <span className="num">{String(i + 1).padStart(2, "0")}</span>{a.q.follow_up ? `Follow-up: ${a.q.topic}` : a.q.topic}
          </button>
        ))}
      </nav>
      <div className={points ? "panel work open" : "panel work"}>
        <div className="column ask" key={id}>
          <p className="cite">{current.q.follow_up ? "Follow-up" : `Question ${number} of ${ROUND}`}, from page {current.q.page} of your notes</p>
          <h1 lang={current.q.language} className="question"><Words of={current.q.question} /></h1>
          <Listen label="Hear the question" load={() => api.questionSpeech(doc, id)} />
          {current.answer && (
            <figure className="said">
              <figcaption>Your answer</figcaption>
              <blockquote lang={current.answer.language ?? "und"}>{current.answer.transcript}</blockquote>
            </figure>
          )}
          {current.grade && (
            <div className="result" role="status">
              <h2>{current.grade.score === null ? "Not marked" : `${Math.round(current.grade.score * 100)}% of the answer`}</h2>
              <p lang={current.q.language}>{current.grade.feedback}</p>
              <div className="actions">
                <Listen key={current.answer?.transcript} label="Hear the feedback" load={() => api.feedbackSpeech(doc, id)} />
                {current.grade.score !== null && current.grade.score < 1 && (
                  <button className={current.grade.score === 0 ? "dark" : "light"}
                          onClick={() => onExplain(`Explain ${current.q.topic} on page ${current.q.page} simply from the basics`)}>
                    Explain this to me
                  </button>
                )}
              </div>
            </div>
          )}
          {active && <Recorder limit={ANSWER_SECONDS} label={current.answer ? "Answer again" : "Answer aloud"} quiet={!!current.grade}
                               send={(audio, signal) => api.answer(doc, id, audio, signal)}
                               onAnswer={(answer) => { change(id, { answer, grade: null }); void grade(id); }} />}
          {active && !busy && <TypeAnswer key={`${id}${current.answer?.transcript}`} send={async (text) => { change(id, { answer: await api.typed(doc, id, text), grade: null }); }} onAnswer={() => void grade(id)} />}
          {busy === "grade" && <p role="status" className="cite">Checking your answer against page {current.q.page}…</p>}
          {current.answer && !current.grade && !busy && <button className="light" onClick={() => void grade(id)}>Check this answer</button>}
          {problem}
          {!points && <button className="quiet" onClick={() => void reveal()} disabled={!!busy}>Show the answer</button>}
          {points && (
            <div className="points">
              <h2>A complete answer says</h2>
              <ul lang={current.q.language}>
                {points.map((p, i) => (
                  <li key={i}>
                    {"status" in p && <span className={`badge ${p.status as Status}`} lang="en">{i + 1}. {STATUS[p.status as Status]}</span>}
                    <Words of={p.point} /><q lang="und"><Words of={p.quote} /></q>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {points && <PageView doc={doc} shown={{ page: current.q.page, boxes: points.flatMap((p) => p.boxes),
          marks: current.grade?.points.map((p, i) => ({ n: i + 1, status: p.status, boxes: p.boxes, left: p.left })) }} />}
      </div>
      <div className="next">
        {current.grade && !current.q.follow_up && !current.followed && (
          <button className={current.grade.score === 0 ? "light" : "dark"} onClick={() => void followUp()} disabled={!!busy}>{busy === "follow" ? "Thinking of one…" : "Ask me a follow-up"}</button>
        )}
        {full || !last
          ? <button className={current.grade && (current.q.follow_up || current.followed) ? "dark" : "light"} onClick={() => setEnded(true)} disabled={!!busy}>See my result</button>
          : <button className="light" onClick={() => void ask(within)} disabled={!!busy}>{busy === "ask" ? "Finding another…" : "Next question"}</button>}
      </div>
    </>
  );
}

/** The end of one viva: the score, what was left out, and what to practise. */
function Ending({ of, busy, problem, onPractise, onAgain, onBack }: {
  of: Asked[]; busy: boolean; problem: ReactNode; onPractise: (page: number) => void; onAgain: () => void; onBack: () => void;
}) {
  const r = result(of);
  const open = r.rows.filter((x) => !x.answered).length;
  const top = useRef<HTMLHeadingElement>(null);
  useEffect(() => { top.current?.focus({ preventScroll: true }); top.current?.scrollIntoView({ block: "center" }); }, []);
  return (
    <div className="panel work">
      <div className="column">
        <h1 ref={top} tabIndex={-1}>{r.score === null ? "No answers to mark yet" : r.score === 0 ? "Not there yet" : `You explained ${Math.round(r.score * 100)}% of it`}</h1>
        <p className="lede">{r.score === null ? "Go back and answer at least one question to get a result."
          : r.missed.length ? "Say these points next time, and you have a complete answer."
          : "Every point was there."}{r.score !== null && open > 0 && (open === 1 ? " One question was not answered, so it does not count." : ` ${open} questions were not answered, so they do not count.`)}</p>
        {r.missed.length > 0 && (
          <ul className="leftout" lang={of[0].q.language}>
            {r.missed.map((m, i) => <li key={i}><Words of={m.point} /> <span className="cite" lang="en">Page {m.page}</span></li>)}
          </ul>
        )}
        <ul className="rows">
          {r.rows.map((x) => {
            const pct = x.score === null ? null : Math.round(x.score * 100);
            return (
              <li key={x.id}>
                <div><strong>{x.topic}</strong><span className="cite">Page {x.page}</span></div>
                <div className="bar" aria-hidden="true"><span style={{ width: `${pct ?? 0}%` }} /></div>
                <span className="pct">{pct === null ? "–" : `${pct}%`}</span>
              </li>
            );
          })}
        </ul>
        <div className="actions">
          {r.weakest !== null && <button className="dark" disabled={busy} onClick={() => onPractise(r.weakest!)}>{busy ? "Writing a question…" : `Practise page ${r.weakest}`}</button>}
          <button className={r.weakest === null && r.score !== null ? "dark" : "light"} disabled={busy} onClick={onAgain}>Another three questions</button>
          <button className="quiet" onClick={onBack} disabled={busy}>Back to my answers</button>
        </div>
        {problem}
      </div>
    </div>
  );
}
