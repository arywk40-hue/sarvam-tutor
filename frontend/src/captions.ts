import type { Language } from "./api";

/** What Sarvam's voice agents call each language of the app. */
export const SPOKEN: Record<Language, string> = { en: "English", hi: "Hindi", bn: "Bengali", gu: "Gujarati", kn: "Kannada", ml: "Malayalam", mr: "Marathi", od: "Odia", pa: "Punjabi", ta: "Tamil", te: "Telugu" };

export interface Line { who: "you" | "tutor"; text: string; pieces?: string[] }

const plain = (text: string) => text.toLocaleLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, " ").trim();

/** The agent sends what was said in pieces. Pieces by the same speaker belong together, but while someone goes on speaking,
 *  the agent sends the whole sentence again: then the longer one replaces the shorter. */
export function addLine(lines: Line[], who: Line["who"], text: string): Line[] {
  const said = text.trim(), last = lines[lines.length - 1];
  if (!said) return lines;
  if (last?.who !== who) return [...lines, { who, text: said }];
  const piece = last.pieces?.[last.pieces.length - 1] ?? last.text, before = last.pieces?.slice(0, -1) ?? [];
  const pieces = plain(said).startsWith(plain(piece)) ? [...before, said] : [...before, piece, said];
  return [...lines.slice(0, -1), { who, text: pieces.join(" "), pieces }];
}

/** What the tutor should remember when the student calls again. */
export const soFar = (lines: Line[]) => (lines.length ? `\n\nThis call goes on from an earlier one. So far:\n${lines.map((l) => `${l.who === "you" ? "Student" : "Tutor"}: ${l.text}`).join("\n").slice(-2000)}` : "");

/** Sarvam's SDK wraps our server's reply in its own words. The student needs only ours. */
export function callError(e: unknown): string {
  const said = String((e as Error)?.message ?? "");
  const ours = /"message":\s*("(?:[^"\\]|\\.)*")/.exec(said);
  if (ours) return JSON.parse(ours[1]) as string;
  return (e as Error)?.name === "ApiError" || (e as { code?: string })?.code ? said : "The call could not start. Try again, or type your question.";
}
