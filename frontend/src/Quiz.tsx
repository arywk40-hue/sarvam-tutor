import { useState } from "react";
import { api, type Language, type QuizQuestion, type QuizResult, type Session } from "./api";
import { fromQuiz } from "./cards";
import { toRevise } from "./memory";
import { PageView, Pages, useTask } from "./shared";
import { Words } from "./Words";

export function Quiz({ doc, count, language, saved, onScored }: { doc: string; count: number; language: Language; saved: Session["quiz"]; onScored: () => void }) {
  const [quiz, setQuiz] = useState<QuizQuestion[]>(saved.questions);
  const [results, setResults] = useState<Record<string, QuizResult>>(saved.results);
  const [at, setAt] = useState(() => { const open = saved.questions.findIndex((q) => !saved.results[q.id]); return open < 0 ? saved.questions.length : open; });
  const { busy, error, run } = useTask<"write" | "answer">();
  const [pages, setPages] = useState({ first: 1, last: count });
  const q = quiz[at];
  const result = q && results[q.id];

  const start = () => run("write", async () => { const next = await api.quiz(doc, language, pages); setQuiz(next); setResults({}); setAt(0); });
  const choose = (i: number) => run("answer", async () => {
    const r = await api.quizAnswer(doc, q.id, i);
    setResults((all) => ({ ...all, [q.id]: r }));
    toRevise(doc, [fromQuiz(q, r)]);
    onScored();
  });

  const problem = error && <p role="alert" className="error inline">{error}</p>;
  if (!q) {
    const right = Object.values(results).filter((r) => r.choice === r.answer).length;
    const done = quiz.length > 0;
    return (
      <div className="panel ready">
        <h1>{done ? `You got ${right} of ${quiz.length}` : "Take a quick quiz"}</h1>
        <p className="lede">{done ? right === quiz.length ? "All correct. They come back in Revise, so you don't forget them." : "The ones you missed are waiting in Revise." : "Up to five questions from different pages. A second Sarvam model checks each answer key before you see it."}</p>
        <Pages count={count} value={pages} onChange={setPages} disabled={!!busy} />
        <button className="dark" onClick={() => void start()} disabled={!!busy}>{busy ? "Writing and checking…" : done ? "Take another quiz" : "Start the quiz"}</button>
        {problem}
      </div>
    );
  }
  const look = (i: number) => (!result ? "" : i === result.answer ? "right" : i === result.choice ? "wrong" : "");
  return (
    <>
      <div className={result ? "panel work open" : "panel work"}>
        <div className="column ask" key={q.id}>
          <p className="cite">Question {at + 1} of {quiz.length}: {q.topic}</p>
          <h1 className="question" lang={q.language}><Words of={q.question} /></h1>
          <ol className="options" lang={q.language}>
            {q.options.map((o, i) => (
              <li key={o}><button className={look(i)} disabled={!!result || !!busy} onClick={() => void choose(i)}>
                <span className="num" lang="en">{"ABCD"[i]}</span>
                <span><Words of={o} />{look(i) && <span className="mark-word" lang="en">{look(i) === "right" ? "Correct answer" : "Your answer"}</span>}</span>
              </button></li>
            ))}
          </ol>
          {result && (
            <div className="result" role="status">
              <h2>{result.choice === result.answer ? "Correct" : "Not quite"}</h2>
              <p lang={q.language}><Words of={result.explanation} /></p>
            </div>
          )}
          {problem}
        </div>
        {result && <PageView doc={doc} shown={result} />}
      </div>
      <div className="next">
        {result && <button className="dark" onClick={() => setAt(at + 1)}>{at + 1 < quiz.length ? "Next question" : "See my score"}</button>}
        {at + 1 < quiz.length && <button className="quiet" onClick={() => { setQuiz([]); setResults({}); }} disabled={!!busy}>Stop this quiz</button>}
      </div>
    </>
  );
}
