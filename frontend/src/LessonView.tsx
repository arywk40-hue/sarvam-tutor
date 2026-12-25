import { lazy, Suspense, useEffect, useState } from "react";
import { api, type Language, type Lesson } from "./api";
import { LectureClip } from "./LectureClip";
import { useTask } from "./shared";

const Player = lazy(() => import("./Player"));

export function LessonView({ doc, language, active, saved, onPractise }: { doc: string; language: Language; active: boolean; saved: Lesson | null; onPractise: (page: number) => void }) {
  const [topic, setTopic] = useState(saved?.topic ?? "");
  const [ideas, setIdeas] = useState<string[]>([]);
  const [lesson, setLesson] = useState<Lesson | null>(saved);
  const { busy, error, run } = useTask<"write">();

  useEffect(() => {   // ideas are optional, so an error here is not shown
    if (!active || ideas.length) return;
    let live = true;
    api.topics(doc).then((t) => { if (live) setIdeas(t); }, () => {});
    return () => { live = false; };
  }, [active, doc]);  // eslint-disable-line react-hooks/exhaustive-deps

  const make = (about: string) => run("write", async () => { setTopic(about); setLesson(await api.lesson(doc, about, language)); });

  return (
    <div className="panel work">
      <div className="column lesson">
        <form className="compose" onSubmit={(e) => { e.preventDefault(); if (topic.trim().length > 1) void make(topic.trim()); }}>
          <label htmlFor="topic"><h1>What should I explain?</h1></label>
          <div className="topic">
            <input id="topic" type="text" maxLength={200} autoComplete="off" value={topic} placeholder="A topic from your notes" onChange={(e) => setTopic(e.target.value)} />
            <button type="submit" className="dark" disabled={!!busy || topic.trim().length < 2}>{busy ? "Making your lesson…" : "Make a video"}</button>
          </div>
          {ideas.length > 0 && !lesson && (
            <div className="ideas" role="group" aria-label="Topics in your notes">
              {ideas.map((t) => <button key={t} type="button" className="chip" lang="und" disabled={!!busy} onClick={() => void make(t)}>{t}</button>)}
            </div>
          )}
          {!lesson && <p className="cite">A narrated lesson of about a minute, made only from your notes.</p>}
          {error && <p role="alert" className="error inline">{error}</p>}
        </form>
        {lesson && !lesson.found && <p role="status">Your notes don't cover this, so I won't make it up. Try a topic from the PDF.</p>}
        {lesson?.found && (
          <>
            <Suspense fallback={<p role="status" className="cite">Opening the player…</p>}><Player key={lesson.id} doc={doc} lesson={lesson} /></Suspense>
            <button className="light" onClick={() => onPractise(lesson.scenes[0]!.page)}>Test me on this</button>
          </>
        )}
        <LectureClip language={language} active={active} />
      </div>
    </div>
  );
}
