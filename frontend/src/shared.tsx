import { lazy, Suspense, useState } from "react";
import { type Language, type Range, type Status } from "./api";
import type { Mark } from "./bbox";

const loadPdfView = () => import("./PdfView");   // PDF.js is large, so it loads after the notes are open
const PdfView = lazy(loadPdfView);
/** Fetch it before it is needed: a new version of the app on the server takes the old files away. */
export const readyPages = () => void loadPdfView().catch(() => {});

export const STATUS: Record<Status, string> = { covered: "You said this", partial: "Close", missed: "Missed", unclear: "Couldn't judge" };

export interface Shown { page: number; boxes: number[][]; marks?: Mark[] }

const KEY: Status[] = ["covered", "partial", "missed", "unclear"];
export function PageView({ doc, shown }: { doc: string; shown: Shown }) {
  return (
    <div className="page">
      <p className="cite">Page {shown.page} of your notes</p>
      {shown.marks && <ul className="key">{KEY.filter((s) => shown.marks!.some((m) => m.status === s)).map((s) => <li key={s} className={s}>{STATUS[s]}</li>)}</ul>}
      <Suspense fallback={<div className="sheet" />}><PdfView doc={doc} page={shown.page} boxes={shown.boxes} marks={shown.marks} /></Suspense>
    </div>
  );
}

/** Which pages to ask about. Typing is free; the range is put right when the field is left. */
export function Pages({ label = "Ask about", count, value, onChange, disabled }: { label?: string; count: number; value: Range; onChange: (r: Range) => void; disabled: boolean }) {
  if (count < 2) return null;
  const field = (name: "first" | "last", label: string) => (
    <input type="number" inputMode="numeric" aria-label={label} min={1} max={count} key={`${name}${value[name]}`} defaultValue={value[name]} disabled={disabled}
           onBlur={(e) => {
             const n = Math.min(count, Math.max(1, Math.round(Number(e.target.value)) || value[name]));
             e.target.value = String(n);
             onChange(name === "first" ? { first: n, last: Math.max(n, value.last) } : { first: Math.min(n, value.first), last: n });
           }} />
  );
  return <p className="pages">{label} pages {field("first", "First page")} to {field("last", "Last page")} of {count}</p>;
}

/** One request at a time, with its name for button labels and its error for the student. */
export function useTask<K extends string>() {
  const [busy, setBusy] = useState<K | null>(null);
  const [error, setError] = useState("");
  async function run(kind: K, work: () => Promise<void>) {
    if (busy) return;
    setBusy(kind); setError("");
    try { await work(); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  }
  return { busy, error, run };
}

export const LANGUAGES: [Language, string][] = [["en", "English"], ["hi", "हिन्दी"], ["bn", "বাংলা"], ["gu", "ગુજરાતી"], ["kn", "ಕನ್ನಡ"],
  ["ml", "മലയാളം"], ["mr", "मराठी"], ["od", "ଓଡ଼ିଆ"], ["pa", "ਪੰਜਾਬੀ"], ["ta", "தமிழ்"], ["te", "తెలుగు"]];

export function Languages({ value, onChange, disabled, label = "Study language" }: { label?: string; value: Language; onChange: (l: Language) => void; disabled?: boolean }) {
  return (
    <select className="language" aria-label={label} lang={value} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as Language)}>
      {LANGUAGES.map(([id, name]) => <option key={id} value={id} lang={id}>{name}</option>)}
    </select>
  );
}
