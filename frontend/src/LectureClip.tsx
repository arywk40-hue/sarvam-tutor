import { useEffect, useRef, useState } from "react";
import { api, ApiError, type Clip, type Language } from "./api";
import { read, write } from "./disk";
import { stopAudio } from "./Listen";
import { clock } from "./recording";
import { LANGUAGES, Languages, useTask } from "./shared";

const KEPT = "sarvam-tutor-clip";   // a finished clip can be opened for about a day, also after a refresh
const LONGEST = 30, LARGEST = 100 * 1024 * 1024, EVERY = 5000;
interface Kept { id: string; language: Language; video: boolean; at: number }

const nameOf = (l: Language) => LANGUAGES.find(([id]) => id === l)![1];
const recent = () => { const k = read<Kept>(KEPT); return k && Date.now() - k.at < 23 * 3600_000 ? k : null; };

/** Half a minute of a class recording, said again in the student's language. */
export function LectureClip({ language: study, active }: { language: Language; active: boolean }) {
  const [file, setFile] = useState<{ url: string; data: File } | null>(null);
  const [at, setAt] = useState(0);
  const [language, setLanguage] = useState<Language>(study === "en" ? "hi" : study);
  const [kept, setKept] = useState(recent);
  const [clip, setClip] = useState<Clip | null>(null);
  const [media, setMedia] = useState("");
  const [trouble, setTrouble] = useState("");
  const { busy, error, run } = useTask<"send">();
  const picker = useRef<HTMLInputElement>(null);
  const player = useRef<HTMLVideoElement>(null);

  useEffect(() => () => { if (file) URL.revokeObjectURL(file.url); }, [file]);
  useEffect(() => () => { if (media) URL.revokeObjectURL(media); }, [media]);
  useEffect(() => { if (!active) for (const v of document.querySelectorAll<HTMLVideoElement>(".recording video")) v.pause(); }, [active]);

  useEffect(() => {   // follow the job until its files are there
    if (!kept || !active || trouble || media) return;
    let timer = 0, live = true, misses = 0;
    const look = async () => {
      try {
        const now = await api.clip(kept.id);
        if (!live) return;
        misses = 0; setClip(now);
        if (now.state === "failed") return forget("Sarvam could not translate this clip. Choose a part where one person speaks clearly.");
        if (now.state === "ready") {
          const film = await api.clipMedia(kept.id);
          if (live) setMedia(URL.createObjectURL(film));
          return;
        }
      } catch (e) {
        if (!live) return;
        if (e instanceof ApiError && e.code === "clip_gone") return forget(e.message);
        if (++misses > 5) return setTrouble((e as Error).message);
      }
      timer = window.setTimeout(look, EVERY);
    };
    void look();
    return () => { live = false; clearTimeout(timer); };
  }, [kept, active, trouble]);  // eslint-disable-line react-hooks/exhaustive-deps

  function forget(why = "") { write(KEPT, null); setKept(null); setClip(null); setMedia(""); setTrouble(why); }
  function choose(f: File | undefined) {
    if (!f) return;
    if (f.size > LARGEST) return setTrouble("This file is larger than 100 MB. Choose a shorter recording.");
    forget(); setAt(0); setFile({ url: URL.createObjectURL(f), data: f });
  }
  const send = () => run("send", async () => {
    if (!file) return;
    player.current?.pause(); setTrouble("");
    const { id, video } = await api.newClip(file.data, Math.max(0, player.current?.currentTime ?? 0), language);
    const next = { id, language, video, at: Date.now() };
    write(KEPT, next); setClip(null); setKept(next);
  });

  return (
    <section className="recording" aria-labelledby="recording">
      <h2 id="recording">Lost in a class recording?</h2>
      <p className="cite">Open it, pause where you got lost, and hear the next {LONGEST} seconds in your language.</p>
      <input ref={picker} type="file" accept="video/*,audio/*,.mkv" hidden aria-label="Class recording" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />

      {file && !kept && (
        <>
          <video ref={player} src={file.url} controls playsInline preload="metadata" onPlay={stopAudio} aria-label="Your recording"
                 onTimeUpdate={(e) => setAt(e.currentTarget.currentTime)} />
          <div className="topic">
            <Languages label="Language to hear it in" value={language} onChange={setLanguage} disabled={!!busy} />
            <button className="dark" disabled={!!busy} onClick={() => void send()}>{busy ? "Sending your clip…" : `Translate from ${clock(Math.floor(at))}`}</button>
            <button className="quiet" disabled={!!busy} onClick={() => picker.current?.click()}>Other recording</button>
          </div>
          <p className="cite">Use only recordings you are allowed to share. The voice you hear is Sarvam's, not your teacher's.</p>
        </>
      )}
      {!file && !kept && <button className="light" onClick={() => picker.current?.click()}>Open a recording</button>}

      {kept && !media && !trouble && (
        <div className="working" role="status">
          <p>Translating into <span lang={kept.language}>{nameOf(kept.language)}</span>. This takes a minute or two, and you can use the other tabs meanwhile.</p>
          <div className="bar"><span style={{ width: `${Math.max(4, clip?.progress ?? 0)}%` }} /></div>
        </div>
      )}
      {kept && media && (
        <>
          <video src={media} controls playsInline onPlay={stopAudio} aria-label={`Your clip in ${nameOf(kept.language)}`}>
            {clip?.subtitles && <track default kind="subtitles" srcLang={kept.language} label={nameOf(kept.language)} src={api.clipSubtitles(kept.id)} />}
          </video>
          <div className="topic"><button className="light" onClick={() => forget()}>{file ? "Translate another part" : "Open a recording"}</button></div>
        </>
      )}
      {(error || trouble) && (
        <p role="alert" className="error inline">{error || trouble} {kept && trouble && <button className="quiet" onClick={() => setTrouble("")}>Check again</button>}</p>
      )}
    </section>
  );
}
