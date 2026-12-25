import type { ConversationAgent } from "@sarvam/voice-agents-sdk/browser";
import { useEffect, useRef, useState } from "react";
import { api, type Language } from "./api";
import { addLine, callError, soFar, SPOKEN, type Line } from "./captions";
import { mic, stopAudio } from "./Listen";
import { clock, micError } from "./recording";

export const CALL_SECONDS = 175;   // Sarvam bills each minute that starts: end just before the fourth
const WARN_SECONDS = 20;
const CONNECT_SECONDS = 20;
const CUT_OFF = "The call was cut off. Check your connection, then call again.";
type Phase = "connecting" | "listening" | "speaking" | "ended";
const SAYS = { connecting: "Connecting to your tutor", listening: "I'm listening", speaking: "Your tutor is speaking", ended: "Call ended" };

/** After a drop the connection may need a few seconds to come back. */
async function patient<T>(ask: () => Promise<T>): Promise<T> {
  for (let left = 3; ; left--) {
    await new Promise((r) => setTimeout(r, 2000));
    try { return await ask(); } catch (e) { if (!left) throw e; }
  }
}

/** One spoken conversation about the notes, through a Sarvam voice agent. It starts as soon as it is shown. */
export function Call({ doc, language, about, onClose }: { doc: string; language: Language; about: string; onClose: () => void }) {
  const [call, setCall] = useState<{ n: number; before: Line[]; used: number }>({ n: 0, before: [], used: 0 });
  return <OneCall key={call.n} {...call} doc={doc} language={language} about={about} onClose={onClose} onAgain={(before, used = 0) => setCall({ n: call.n + 1, before, used })} />;
}

/** `used` is above 0 when this call takes over from one that dropped: it has only the time that one had left. */
function OneCall({ doc, language, about, before, used, onClose, onAgain }: { doc: string; language: Language; about: string; before: Line[]; used: number; onClose: () => void; onAgain: (said: Line[], used?: number) => void }) {
  const [phase, setPhase] = useState<Phase>("connecting");
  const [lines, setLines] = useState(before);
  const [seconds, setSeconds] = useState(used);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState("");
  const meter = useRef<HTMLSpanElement>(null), words = useRef<HTMLDivElement>(null);
  const agent = useRef<ConversationAgent | null>(null);
  const end = useRef(() => {});
  const said = useRef(lines);
  said.current = lines;

  useEffect(() => {
    let over = false, timer = 0, connected = false, spent = used, held: MediaStream | null = null;
    const release = () => { held?.getTracks().forEach((t) => t.stop()); held = null; };
    const finish = (message = "") => {
      if (over) return;
      over = true; clearInterval(timer); release(); mic.open = false;
      void agent.current?.stop().catch(() => {});
      setPhase("ended"); setError(message);
    };
    end.current = finish;
    // A short break in the connection ends the call. Call back once without asking, and carry on where it stopped.
    const dropped = () => {
      if (over) return;
      const again = connected && !used && spent > 0 && spent < CALL_SECONDS - WARN_SECONDS;
      finish(again ? "" : CUT_OFF);
      if (again) onAgain(said.current, spent);
    };
    const answered = () => {
      connected = true; release();
      const began = performance.now();
      timer = window.setInterval(() => {
        spent = used + (performance.now() - began) / 1000;
        setSeconds(spent);
        if (spent >= CALL_SECONDS) finish();
      }, 250);
    };

    async function start() {
      stopAudio(); mic.open = true;
      const sdk = import("@sarvam/voice-agents-sdk/browser");
      sdk.catch(() => {});
      // Ask for the microphone before the call exists, so that a refusal costs nothing. It stays on until the tutor answers,
      // because Safari lets a page make sound by itself only while the page is listening.
      if (!navigator.mediaDevices?.getUserMedia) return finish("This browser can't make calls here. Open the app on localhost or an https address.");
      try { held = await navigator.mediaDevices.getUserMedia({ audio: true }); }
      catch (e) { return finish(micError(e)); }
      if (over) return release();
      try {
        const [{ BrowserAudioInterface, ConversationAgent, InteractionType }, { notes }] = await Promise.all([sdk, used ? patient(() => api.callNotes(doc, about)) : api.callNotes(doc, about)]);
        if (over) return;
        const live = new ConversationAgent({
          apiKey: "",   // our server adds it
          baseUrl: `${location.origin}/api/documents/${doc}/call/`,
          config: {
            org_id: "-", workspace_id: "-", app_id: "-", user_identifier_type: "custom", user_identifier: "student",
            interaction_type: InteractionType.CALL, input_sample_rate: 16000, output_sample_rate: 22050,
            agent_variables: { notes: notes + soFar(before) }, initial_language_name: SPOKEN[language] as never,
          },
          audioInterface: new BrowserAudioInterface(16000),
          audioLevelCallback: (l) => { meter.current?.style.setProperty("--level", String(Math.min(1, l.rms * 6))); },
          stateCallback: (state) => {
            if (over) return;
            if (state === "listening" || state === "speaking") { if (!connected) answered(); setPhase(state); }
            if (state === "error") dropped();
          },
          transcriptCallback: async (t) => { if (!over) setLines((all) => addLine(all, t.role === "user" ? "you" : "tutor", t.content)); },
          endCallback: async () => finish(),
        });
        agent.current = live;
        await live.start();
        if (over) return void live.stop().catch(() => {});   // the student left while the address was on its way
        setTimeout(() => { if (!connected) finish("Your tutor did not pick up. Try again in a minute."); }, CONNECT_SECONDS * 1000);
        await live.waitForDisconnect();
        dropped();
      } catch (e) { finish(callError(e)); }
    }
    // React runs an effect twice while developing. Waiting a moment keeps the first run from opening a call.
    const soon = window.setTimeout(() => void start(), 0);
    return () => { clearTimeout(soon); finish(); };
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { words.current?.scrollTo({ top: words.current.scrollHeight }); }, [lines]);
  const mute = () => { if (muted) agent.current?.unmute(); else agent.current?.mute(); setMuted(!muted); };
  const talking = phase === "listening" || phase === "speaking", left = CALL_SECONDS - seconds;

  return (
    <section className="call" aria-label="Call with the tutor">
      <div className="call-top">
        {phase === "connecting" ? <p className="thinking" role="status"><i /><i /><i /><span>{used ? "The call dropped. Calling your tutor back" : SAYS.connecting}</span></p>
          : <p className="live" role="status">{talking && <span ref={meter} className="meter" aria-hidden="true" />}{muted && phase === "listening" ? "You are muted" : SAYS[phase]}</p>}
        {seconds > 0 && <span role="timer" className="clock">{talking && left < WARN_SECONDS ? `Ends in ${Math.max(0, Math.ceil(left))} s` : `${clock(seconds)} of 3:00`}</span>}
      </div>
      {lines.length > 0 && (
        <div className="words" ref={words} role="log" aria-label="What was said">
          {lines.map((l, i) => <p key={i} className={l.who} lang="und"><b>{l.who === "you" ? "You" : "Tutor"}</b>{l.text}</p>)}
        </div>
      )}
      {error && <p role="alert" className="error inline">{error}</p>}
      <div className="call-buttons">
        {phase === "ended" ? <><button className="dark" onClick={() => onAgain(lines)}>Call again</button><button className="quiet" onClick={onClose}>Back to typing</button></>
          : <>{talking && <button className="light" aria-pressed={muted} onClick={mute}>{muted ? "Unmute" : "Mute"}</button>}
              <button className="dark" onClick={() => { end.current(); if (!lines.length) onClose(); }}>{phase === "connecting" ? "Cancel" : "End call"}</button></>}
        {phase !== "ended" && !lines.length && <span className="cite">Talk as you would to a teacher. You can interrupt. This app does not save the call, but Sarvam, who runs it, may keep a record.</span>}
      </div>
    </section>
  );
}
