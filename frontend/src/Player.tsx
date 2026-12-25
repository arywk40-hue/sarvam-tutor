import { useEffect, useRef, useState } from "react";
import { api, type Lesson } from "./api";
import { claimAudio } from "./Listen";
import { openPdf } from "./pdf";
import { clock } from "./recording";
import { draw, TALL, WIDE, type PageImage } from "./stage";
import { sceneAt, silentLength, timeline } from "./timeline";
import { Words } from "./Words";

interface Ready { pages: Map<number, PageImage>; sounds: (AudioBuffer | null)[]; timed: ReturnType<typeof timeline> }
const PAGE_PIXELS = 1800;
const VIDEO_TYPES = ["video/mp4;codecs=avc1.42E01F,mp4a.40.2", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm"];
const videoType = () => (typeof MediaRecorder === "undefined" ? undefined : VIDEO_TYPES.find((t) => MediaRecorder.isTypeSupported(t)));

/** Plays a lesson on a canvas, with Bulbul's narration, and can save it as a video file. */
export default function Player({ doc, lesson }: { doc: string; lesson: Lesson }) {
  const [layout] = useState(() => (window.innerWidth < 640 ? TALL : WIDE));
  const canvas = useRef<HTMLCanvasElement>(null);
  const audio = useRef<AudioContext | null>(null);
  const [ready, setReady] = useState<Ready | null>(null);
  const [state, setState] = useState<"idle" | "playing" | "saving">("idle");
  const [at, setAt] = useState(0);
  const [error, setError] = useState("");
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const run = useRef<{ end: (finished: boolean) => void } | null>(null);

  useEffect(() => {
    let live = true;
    const ctx = new AudioContext();
    audio.current = ctx;
    const loading = openPdf(doc);
    const page = async (n: number): Promise<[number, PageImage]> => {
      const pg = await (await (await loading).promise).getPage(n);
      const { width: w, height: h } = pg.getViewport({ scale: 1 });
      const viewport = pg.getViewport({ scale: PAGE_PIXELS / Math.max(w, h) });
      const image = document.createElement("canvas");
      image.width = viewport.width; image.height = viewport.height;
      await pg.render({ canvas: image, viewport }).promise;
      return [n, { image, w, h }];
    };
    const sound = async (_: unknown, i: number) => {
      try { return await ctx.decodeAudioData(await (await api.sceneSpeech(doc, lesson.id, i)).arrayBuffer()); }
      catch (e) { if (live) setError(`This lesson has no sound for now, only captions. ${e instanceof DOMException ? "" : (e as Error).message}`); return null; }
    };
    const numbers = [...new Set(lesson.scenes.map((s) => s.page))];
    Promise.all([Promise.all(numbers.map(page)).catch(() => []), Promise.all(lesson.scenes.map(sound)), document.fonts.ready]).then(([pages, sounds]) => {
      if (live) setReady({ pages: new Map(pages), sounds, timed: timeline(lesson.scenes.map((s, i) => sounds[i]?.duration ?? silentLength(s.text))) });
    });
    return () => { live = false; run.current?.end(false); loading.then((l) => l.destroy(), () => {}); void ctx.close(); };
  }, [doc, lesson]);

  const paint = (t: number, resting = false) => {
    const c = canvas.current?.getContext("2d");
    if (c && ready) draw(c, layout, lesson.scenes, ready.timed.scenes, ready.pages, lesson.topic, t, still || resting);
  };
  useEffect(() => { if (state === "idle") paint(at, true); });

  /** Plays from `from` until the end, or until something stops it. */
  async function play(from: number, output: AudioNode, onEnd: (finished: boolean) => void) {
    const ctx = audio.current!, { timed, sounds } = ready!;
    run.current?.end(false);
    let frame = 0, over = false, t = from;
    let nodes: AudioBufferSourceNode[] = [];
    const me = { stop: () => end(false) };
    const end = (finished: boolean) => {
      if (over) return;
      over = true; cancelAnimationFrame(frame); clearInterval(late); nodes.forEach((n) => n.stop()); nodes = []; release(); run.current = null;
      setAt(finished ? 0 : t); setState("idle"); onEnd(finished);
    };
    const release = claimAudio(me);
    run.current = { end };
    await ctx.resume();
    if (over) return;
    const began = ctx.currentTime + .08 - from;
    sounds.forEach((buffer, i) => {
      const { start, length } = timed.scenes[i]!;
      if (!buffer || from >= start + length) return;
      const n = ctx.createBufferSource();
      n.buffer = buffer; n.connect(output);
      n.start(began + Math.max(start, from), Math.max(0, from - start));
      nodes.push(n);
    });
    let shown = -1;
    const step = () => {
      if (over) return;
      t = Math.max(from, ctx.currentTime - began);
      if (t >= timed.total) return end(true);
      paint(t);
      if (Math.floor(t * 4) !== shown) { shown = Math.floor(t * 4); setAt(t); }
    };
    const loop = () => { step(); if (!over) frame = requestAnimationFrame(loop); };
    const late = window.setInterval(step, 500);   // a hidden tab gets no animation frames, but must still end
    loop();
  }

  const toggle = () => {
    if (state !== "idle") return run.current?.end(false);
    setState("playing");
    void play(at, audio.current!.destination, () => {});
  };
  const seek = (t: number) => {
    const again = state === "playing";
    run.current?.end(false);
    setAt(t);
    if (again) { setState("playing"); void play(t, audio.current!.destination, () => {}); }
  };
  function save() {
    const type = videoType(), stage = canvas.current!;
    if (!type || !stage.captureStream) return setError("This browser can't save videos. Chrome, Edge and Safari can.");
    const speakers = audio.current!.createMediaStreamDestination();   // recorded, not heard
    const rec = new MediaRecorder(new MediaStream([...stage.captureStream(30).getVideoTracks(), ...speakers.stream.getAudioTracks()]), { mimeType: type, videoBitsPerSecond: 4_000_000 });
    const parts: Blob[] = [];
    let whole = false;
    rec.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
    rec.onstop = () => {
      rec.stream.getTracks().forEach((x) => x.stop());
      if (!whole) return;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(parts, { type }));
      a.download = `${lesson.topic.replace(/[\\/:*?"<>|]+/g, " ").trim().slice(0, 60) || "Lesson"}.${type.includes("mp4") ? "mp4" : "webm"}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
    };
    run.current?.end(false);
    setError(""); paint(0); rec.start(1000); setState("saving");
    void play(0, speakers, (finished) => { whole = finished; if (rec.state !== "inactive") rec.stop(); });
  }

  const total = ready?.timed.total ?? 0;
  const now = ready ? sceneAt(ready.timed.scenes, at) : 0;
  return (
    <div className="player">
      <canvas ref={canvas} width={layout.width} height={layout.height} role="img" aria-label={`Lesson about ${lesson.topic}. The words are below.`}
              onClick={() => ready && state !== "saving" && toggle()} />
      {!ready ? <p role="status" className="cite">Recording the narration…</p> : (
        <div className="controls">
          <button className="dark small" onClick={toggle}>{state === "playing" ? "Pause" : state === "saving" ? "Stop saving" : at > 0 ? "Continue" : "Play"}</button>
          <input type="range" min={0} max={total} step={.1} value={at} disabled={state === "saving"} aria-label="Position in the lesson"
                 aria-valuetext={`${clock(at)} of ${clock(total)}`} onChange={(e) => seek(Number(e.target.value))} />
          <span className="clock">{clock(at)} / {clock(total)}</span>
          {state !== "saving" && <button className="light small" onClick={save}>Save video</button>}
        </div>
      )}
      {state === "saving" && <p role="status" className="cite">Saving takes as long as the lesson. Keep this tab open.</p>}
      {error && <p role="alert" className="error inline">{error}</p>}
      <ol className="script" lang={lesson.language}>
        {lesson.scenes.map((s, i) => (
          <li key={i} aria-current={i === now ? "step" : undefined}>
            <button disabled={!ready || state === "saving"} onClick={() => seek(ready!.timed.scenes[i]!.start)}><strong>{s.title}</strong><span className="cite" lang="en">Page {s.page}</span></button>
            <p><Words of={s.text} /></p>
          </li>
        ))}
      </ol>
    </div>
  );
}
