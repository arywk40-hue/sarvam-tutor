// Adapted from the earlier project's frontend/src/VoiceInput.tsx (see REUSED.md).

export const MAX_SECONDS = 28;      // a doubt goes to Sarvam in one piece, and the limit there is 30
export const ANSWER_SECONDS = 90;   // the server cuts a longer answer at the pauses

// Best first. Chrome and Firefox record WebM, Safari records MP4. Saaras accepts all of them.
const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
export const pickType = (supported: (type: string) => boolean) => TYPES.find(supported);

export const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function micError(e: unknown): string {
  switch ((e as DOMException)?.name) {
    case "NotAllowedError": case "SecurityError":
      return "The microphone is blocked. Allow it for this site in your browser, then try again.";
    case "NotFoundError": case "OverconstrainedError": return "No microphone was found.";
    case "NotReadableError": case "AbortError": return "The microphone is busy. Close other apps that use it, then try again.";
    default: return "Recording could not start. Try again.";
  }
}
