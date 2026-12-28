import { useState } from "react";
import { api, ApiError, type Language, type Summary } from "./api";
import { Listen } from "./Listen";
import { keepSummary, summaryOf } from "./memory";
import { printSheet, Sheet } from "./print";
import { PageView, Pages, useTask, type Shown } from "./shared";
import { Words } from "./Words";

// The browser keeps the text, but the server makes the sound and may have forgotten these notes.
const lostSound = (e: unknown): never => {
  throw e instanceof ApiError && e.code === "not_found" ? new Error("The server has restarted since, so these notes can only be read. Write new notes to listen.") : e;
};

/** One page to read before the exam. It is kept in this browser, so it survives a refresh and a server restart. */
export function RevisionNotes({ doc, name, count, language }: { doc: string; name: string; count: number; language: Language }) {
  const [notes, setNotes] = useState<Summary | null>(() => summaryOf(doc));
  const [pages, setPages] = useState(notes ? { first: notes.first, last: notes.last } : { first: 1, last: count });
  const [shown, setShown] = useState<Shown | null>(null);
  const { busy, error, run } = useTask<"write">();
  const make = () => run("write", async () => { const n = await api.summary(doc, language, pages); keepSummary(doc, n); setNotes(n); setShown(null); });

  const maker = (
    <>
      <Pages label="Summarise" count={count} value={pages} onChange={setPages} disabled={!!busy} />
      <button className={notes ? "light" : "dark"} onClick={() => void make()} disabled={!!busy}>{busy ? "Writing and checking…" : notes ? "Write new notes" : "Write my notes"}</button>
      {busy && <p role="status" className="cite">This takes up to a minute.</p>}
      {error && <p role="alert" className="error inline">{error}</p>}
    </>
  );
  if (!notes) return (
    <div className="panel ready">
      <h2>One-page revision notes</h2>
      <p className="lede">The main points of your pages, short enough for the evening before the exam. Each one is checked against its page.</p>
      {maker}
    </div>
  );
  return (
    <>
      <div className={shown ? "panel work open" : "panel work"}>
        <article className="column">
          <div>
            <h2>One-page revision notes</h2>
            <p className="cite">{notes.first === notes.last ? `Page ${notes.first}` : `Pages ${notes.first} to ${notes.last}`}.
              {notes.pages_read < notes.pages_asked && ` Written from ${notes.pages_read} of ${notes.pages_asked} pages with enough text. Choose fewer pages to cover them all.`}</p>
          </div>
          {notes.sections.map((s, i) => (
            <section key={`${notes.id}${i}`} className="gist">
              <h3 lang={notes.language}>{s.title}</h3>
              <ul className="statements" lang={notes.language}>
                {s.points.map((p, k) => (
                  <li key={k}><Words of={p.text} />{" "}
                    <button className="chip" lang="en" aria-pressed={p === shown} onClick={() => setShown(p)}>Page {p.page}</button></li>
                ))}
              </ul>
              <Listen label="Listen" load={() => api.summarySpeech(doc, notes.id, i).catch(lostSound)} />
            </section>
          ))}
          {!["en", "hi"].includes(notes.language) && <p className="cite">Translated from the checked notes.</p>}
        </article>
        {shown && <PageView doc={doc} shown={shown} />}
      </div>
      <div className="next">
        <button className="dark" onClick={() => printSheet("notes")}>Print my notes</button>
        {maker}
      </div>
      <Sheet kind="notes">
        <h1>Revision notes</h1>
        <p>{name}</p>
        {notes.sections.map((s, i) => (
          <div key={i} lang={notes.language}><h2>{s.title}</h2><ul>{s.points.map((p, k) => <li key={k}><Words of={p.text} /> <span lang="en">(page {p.page})</span></li>)}</ul></div>
        ))}
      </Sheet>
    </>
  );
}
