import { useEffect, useState } from "react";
import { api, type Progress } from "./api";
import { mergeProgress } from "./progress";

export function ProgressView({ doc, earlier, onPractise }: { doc: string; earlier: Progress[]; onPractise: (page: number) => void }) {
  const [rows, setRows] = useState<Progress[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    api.report(doc).then((r) => { if (live) setRows(mergeProgress(earlier, r)); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [doc, earlier]);

  if (error) return <div className="panel ready"><p role="alert" className="error inline">{error}</p></div>;
  if (!rows) return <div className="panel ready"><p role="status">Adding up your answers…</p></div>;
  if (!rows.length) return (
    <div className="panel ready">
      <h1>Nothing to show yet</h1>
      <p className="lede">Answer a viva question, take a quiz or sit a mock paper. Your weakest topics will be listed here first.</p>
    </div>
  );
  return (
    <div className="panel work">
      <div className="column">
        <h1>Weakest first</h1>
        <ul className="rows">
          {rows.map((r) => {
            const pct = Math.round(r.score * 100);
            return (
              <li key={r.page}>
                <div><strong>{r.topic}</strong><span className="cite">Page {r.page}, {r.answers} {r.answers === 1 ? "answer" : "answers"}</span></div>
                <div className="bar" aria-hidden="true"><span style={{ width: `${pct}%` }} /></div>
                <span className="pct">{pct}%</span>
                <button className="light small" onClick={() => onPractise(r.page)} aria-label={`Practise ${r.topic}, page ${r.page}`}>Practise</button>
              </li>
            );
          })}
        </ul>
        <p className="cite">From your viva, quiz and mock paper answers on these notes. Kept in this browser until you change or forget your notes.</p>
      </div>
    </div>
  );
}
