// The recording flow and microphone messages are adapted from the earlier project's VoiceInput.tsx (see REUSED.md).
import { useEffect, useRef, useState } from "react";
import type { Answer } from "./api";
import { mic, stopAudio } from "./Listen";
import { clock, MAX_SECONDS, micError, pickType } from "./recording";

type Phase = "idle" | "requesting" | "recording" | "sending" | "failed";
const SILENCE = 0.0008;   // a working microphone picks up more than this in a quiet room
const NO_SOUND = "I can't hear anything. Check that the right microphone is chosen and not muted.";
interface Session { stop: () => void; discard: () => void }

/** Record one spoken answer or doubt, up to MAX_SECONDS, and send it. A failed upload keeps the recording for another try. */
export function Recorder({ label, busyLabel = "Writing down your answer…", quiet = false, cut = false, send, onAnswer, onBusy }: {
  label: string; busyLabel?: string; quiet?: boolean; send: (audio: Blob, signal: AbortSignal) => Promise<Answer>; onAnswer: (a: Answer) => void;
  cut?: boolean; onBusy?: (busy: boolean) => void;   // for a timed paper: stop now, and say when a recording is under way
}) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState("");
  const [silent, setSilent] = useState(false);
  const meter = useRef<HTMLSpanElement>(null);
  const session = useRef<Session | null>(null);
  const kept = useRef<Blob | null>(null);
  const upload = useRef<AbortController | null>(null);
  const alive = useRef(true);

  // Leaving the question releases the microphone and drops an upload in flight.
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; session.current?.discard(); upload.current?.abort(); };
  }, []);

  const working = phase === "recording" || phase === "sending";
  useEffect(() => { onBusy?.(working); return () => onBusy?.(false); }, [working]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (cut) session.current?.stop(); }, [cut]);

  // Sound from the app must not end up in the recording.
  const listening = phase === "requesting" || phase === "recording";
  useEffect(() => { if (listening) { mic.open = true; return () => { mic.open = false; }; } }, [listening]);

  function fail(message: string) { setError(message); setPhase("idle"); }

  async function submit(audio: Blob) {
    kept.current = audio;
    setError(""); setPhase("sending");
    const ac = new AbortController();
    upload.current = ac;
    try {
      const answer = await send(audio, ac.signal);
      if (!alive.current) return;
      kept.current = null; setPhase("idle"); onAnswer(answer);
    } catch (e) {
      if (alive.current) { setError((e as Error).message); setPhase("failed"); }
    }
  }

  async function start() {
    setError(""); kept.current = null; stopAudio();
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      return fail("This browser can't record here. Open the app on localhost or an https address.");
    }
    setPhase("requesting");
    const audio = new AudioContext();   // made during the click: Safari starts it paused otherwise, and the meter stays still
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (e) { void audio.close(); if (alive.current) fail(micError(e)); return; }
    const release = () => stream.getTracks().forEach((t) => t.stop());
    if (!alive.current) { void audio.close(); return release(); }

    const mimeType = pickType((t) => MediaRecorder.isTypeSupported(t));
    let rec: MediaRecorder;
    try { rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined); }
    catch (e) { release(); void audio.close(); return fail(micError(e)); }

    // The bar follows the voice, so a silent microphone is obvious before the answer is sent.
    void audio.resume();
    const analyser = audio.createAnalyser();
    audio.createMediaStreamSource(stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    const began = performance.now();
    let peak = 0, listened = false;
    const timer = window.setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      const loud = Math.sqrt(samples.reduce((sum, v) => sum + v * v, 0) / samples.length);
      peak = Math.max(peak, loud); listened ||= audio.state === "running";
      meter.current?.style.setProperty("--level", String(Math.min(1, loud * 6)));
      const t = (performance.now() - began) / 1000;
      setSeconds(t); setSilent(listened && t > 2.5 && peak < SILENCE);
      if (t >= MAX_SECONDS && rec.state !== "inactive") rec.stop();   // Saaras rejects clips over 30 seconds
    }, 80);

    const chunks: Blob[] = [];
    let discarded = false;
    const stop = () => { if (rec.state !== "inactive") rec.stop(); };
    rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    rec.onerror = () => { discarded = true; stop(); if (alive.current) fail("Recording stopped because of a microphone error."); };
    rec.onstop = () => {
      clearInterval(timer); release(); void audio.close(); session.current = null;
      if (discarded || !alive.current) return;
      const clip = new Blob(chunks, { type: rec.mimeType || mimeType || "audio/webm" });
      if (clip.size) void submit(clip); else fail("Nothing was recorded. Try again.");
    };
    stream.getAudioTracks().forEach((t) => { t.onended = stop; });   // microphone unplugged
    session.current = { stop, discard: () => { discarded = true; stop(); } };
    setSeconds(0); setSilent(false); setPhase("recording");
    rec.start();
  }

  return (
    <div className="recorder">
      {(phase === "idle" || phase === "requesting") && (
        <button className={quiet ? "light" : "dark"} onClick={() => void start()} disabled={phase === "requesting"}>
          {phase === "requesting" ? "Waiting for the microphone…" : label}
        </button>
      )}
      {phase === "recording" && (
        <>
          <button className="dark live" onClick={() => session.current?.stop()}><span ref={meter} className="meter" aria-hidden="true" />I'm done</button>
          <span role="timer" className="clock">{clock(seconds)}, up to {clock(MAX_SECONDS)}</span>
          <button className="quiet" onClick={() => { session.current?.discard(); setPhase("idle"); }}>Cancel</button>
          {silent && <span role="status" className="unheard">{NO_SOUND}</span>}
        </>
      )}
      {phase === "sending" && <button className="dark" disabled>{busyLabel}</button>}
      {phase === "failed" && (
        <>
          <button className="dark" onClick={() => void start()}>Record again</button>
          <button className="quiet" onClick={() => kept.current && void submit(kept.current)}>Send the same recording</button>
        </>
      )}
      {error && <p role="alert" className="error inline">{error}</p>}
    </div>
  );
}
