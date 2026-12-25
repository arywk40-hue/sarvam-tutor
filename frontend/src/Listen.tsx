import { useEffect, useRef, useState } from "react";

let playing: { stop: () => void } | null = null;   // one clip at a time in the whole app
export const stopAudio = () => playing?.stop();
/** Stops whatever plays now. The returned function says that this sound has ended. */
export function claimAudio(me: { stop: () => void }) {
  stopAudio();
  playing = me;
  return () => { if (playing === me) playing = null; };
}

/** True while the microphone is on: a clip played now would be recorded as the student's answer. */
export const mic = { open: false };
const SILENCE = "data:audio/wav;base64,UklGRnQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YVAAAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgA==";

/** Plays speech made by Bulbul. It starts on a click, because browsers block sound that starts by itself. */
export function Listen({ label, load }: { label: string; load: () => Promise<Blob> }) {
  const [state, setState] = useState<"idle" | "loading" | "playing">("idle");
  const [error, setError] = useState("");
  const player = useRef<HTMLAudioElement | null>(null);
  const clip = useRef<Blob | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; halt(); }; }, []);

  function halt() {
    if (player.current) { player.current.pause(); URL.revokeObjectURL(player.current.src); player.current = null; }
    if (playing === me.current) playing = null;
    if (alive.current) setState("idle");
  }
  const me = useRef({ stop: halt });

  async function toggle() {
    if (state === "playing") return halt();
    if (mic.open) return setError("Finish your recording first.");
    stopAudio();
    setState("loading"); setError("");
    // Safari only plays a sound that a click started. The real clip can come seconds later, so the click starts a silent one.
    const audio = new Audio(SILENCE);
    audio.play().catch(() => {});
    try {
      clip.current ??= await load();
      if (!alive.current) return;
      if (mic.open) return setState("idle");
      stopAudio();
      audio.src = URL.createObjectURL(clip.current);
      player.current = audio;
      playing = me.current;
      audio.onended = () => { if (audio.ended) halt(); };
      await audio.play();
      if (player.current === audio) setState("playing");
    } catch (e) {
      const name = (e as Error).name;
      if (!alive.current || name === "AbortError") return;   // another sound took over
      halt();
      setError(name === "NotAllowedError" ? "Your browser blocked the sound. Press the button again." : (e as Error).message);
    }
  }
  return (
    <>
      <button className="light" onClick={() => void toggle()} disabled={state === "loading"}>
        {state === "loading" ? "Getting the audio…" : state === "playing" ? "Stop" : label}
      </button>
      {error && <p role="alert" className="error inline">{error}</p>}
    </>
  );
}
