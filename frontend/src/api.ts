import type { Topic } from "./plan";

export type Language = "en" | "hi" | "bn" | "gu" | "kn" | "ml" | "mr" | "od" | "pa" | "ta" | "te";
export interface Doc { id: string; name: string; pages: number; pages_with_text: number; scanned_pages: number; url: string; note: string }
/** Someone who signed in. */
export interface Person { id: string; name: string }
export interface ReadPage { number: number; blocks: { text: string; bbox: number[] }[] }
export interface Range { first: number; last: number }
export interface Cited { page: number; quote: string; boxes: number[][] }
export interface Question { id: string; page: number; topic: string; question: string; language: Language; follow_up: boolean }
export interface Point extends Cited { point: string; left?: number | null }
export interface Source { page: number; points: Point[] }
export interface Clip { state: "working" | "ready" | "failed"; progress: number; subtitles: boolean }
export interface Answer { transcript: string; language: string | null }
export type Status = "covered" | "partial" | "missed" | "unclear";
export interface Grade { page: number; score: number | null; feedback: string; points: (Point & { status: Status })[] }
export type Depth = "brief" | "detailed";
export interface Doubt { id: string; question: string; language: Language; mode: Depth; found: boolean; partly: boolean; statements: Said[] }
/** page: one passage states it. notes: the notes as a whole do. general: background from outside the notes. chat: small talk. */
export interface Said { text: string; origin: "page" | "notes" | "general" | "chat"; page: number | null; quote: string; boxes: number[][];
  heading: string; style: "text" | "bullet" | "step"; formula: string;
  formula_added?: boolean }   // the words are on the page, the formula is not
export interface QuizQuestion { id: string; topic: string; question: string; options: string[]; language: Language }
export interface QuizResult extends Cited { choice: number; answer: number; explanation: string }
export interface Progress { page: number; topic: string; answers: number; score: number }

export interface Scene { title: string; text: string; page: number; quote: string; boxes: number[][] }
export interface Lesson { id: string; topic: string; language: Language; found: boolean; scenes: Scene[] }
export interface Summary { id: string; language: Language; first: number; last: number; pages_read: number; pages_asked: number; sections: { title: string; points: (Cited & { text: string })[] }[] }
/** A paper the student designed. */
export interface Scheme { mcqs: number; written: number; minutes: number; mcq_marks: number; penalty: number; written_marks: number }
export interface PaperCover { id: string; language: Language; mcqs: number; written: number; marks: number; seconds: number; mcq_marks: number; penalty: number; written_marks: number }
export interface PaperSheet { seconds_left: number; mcqs: { id: string; question: string; options: string[] }[]; written: { id: string; question: string }[] }
interface Row { id: string; page: number; topic: string; question: string; marks: number; out_of: number; answered: boolean; boxes: number[][] }
export type PaperRow = Row & ({ kind: "mcq"; options: string[]; choice: number | null; answer: number; explanation: string }
  | { kind: "written"; text: string; points: (Point & { status: Status })[] });
export interface PaperResult { language: Language; marks: number; out_of: number; seconds_used: number; late: boolean; questions: PaperRow[]; weak: { page: number; topic: string }[] }

/** The student's work on one document, as the server remembers it. */
export interface Session {
  doc: Doc; doubts: Doubt[]; lesson: Lesson | null;
  viva: { q: Question; followed: boolean; answer: Answer | null; grade: Grade | null }[];
  quiz: { questions: QuizQuestion[]; results: Record<string, QuizResult> };
  paper: { cover: PaperCover; started: boolean; result: PaperResult | null } | null;
}

export class ApiError extends Error {
  constructor(public code: string, message: string) { super(message); }
}

/** Turn any failed response into a message for the student, including replies that are not our JSON. */
export async function readError(r: Response): Promise<ApiError> {
  const body = await r.json().catch(() => null) as { error?: { code: string; message: string } } | null;
  if (body?.error) return new ApiError(body.error.code, body.error.message);
  if (r.status >= 502 && r.status <= 504) return new ApiError("server", "The app is restarting. Wait a minute, then try again.");
  return new ApiError("unknown", "Something went wrong on my side. Try again, or add your notes again.");
}

/** Set by memory.ts: adds notes back that the server has lost. False when this browser has no copy. */
export const lost = { recover: async (_doc: string) => false, answer: async (_doc: string, _id: string) => false, worked: (_doc: string) => {} };
/** A viva, quiz, lesson or paper changed on the server. */
const WORK = /^\/documents\/([0-9a-f]{32})\/(?:questions|quiz|papers|lessons|summaries)\b/;

async function request(path: string, init?: RequestInit): Promise<Response> {
  const reply = await recovering(path, init), work = init?.method === "POST" && WORK.exec(path);
  if (work) lost.worked(work[1]);
  return reply;
}
async function recovering(path: string, init?: RequestInit): Promise<Response> {
  try { return await once(path, init); }
  catch (e) {
    const [, doc, id] = /^\/documents\/([0-9a-f]{32})(?:\/doubts\/([0-9a-f]{32})\/)?/.exec(path) ?? [];
    if (!doc || init?.method === "DELETE" || !(e instanceof ApiError)) throw e;
    if (e.code === "notes_gone" ? !(await lost.recover(doc)) : e.code !== "not_found" || !id) throw e;
    if (id && !(await lost.answer(doc, id)) && e.code === "not_found") throw e;
    return once(path, init);
  }
}

/** Waits in milliseconds. The host answers 502 or 503 for up to a minute while it starts the app or puts a new version live. */
export const waits = [1500, 3000, 5000, 8000, 12000, 15000];

async function once(path: string, init?: RequestInit): Promise<Response> {
  for (let n = 0; ; n++) {
    let r: Response;
    try { r = await fetch(`/api${path}`, init); }
    catch { throw new ApiError("offline", "The server could not be reached. Check your connection and try again."); }
    if (r.ok) return r;
    const e = await readError(r);   // an error of our own has a code. Without one, the host answered and the app never saw the request.
    if (e.code !== "server" || ![502, 503].includes(r.status) || n >= waits.length || init?.signal?.aborted) throw e;
    await new Promise((done) => setTimeout(done, waits[n]));
  }
}
const call = async <T>(path: string, init?: RequestInit) => (await request(path, init)).json() as Promise<T>;
const post = <T>(path: string, body: object = {}, signal?: AbortSignal) => call<T>(path, {
  signal,
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});
const send = <T>(path: string, field: string, file: Blob, name: string, signal?: AbortSignal, oldId?: string) => {
  const body = new FormData();
  body.append(field, file, name);
  if (oldId) body.append("old_id", oldId);
  return call<T>(path, { method: "POST", body, signal });
};
const clip = async (path: string) => (await request(path)).blob();

const byKey = (key: string, at?: number) => `/saved/${encodeURIComponent(key)}${at === undefined ? "" : `?at=${at}`}`;

export const api = {
  me: () => call<{ client_id: string; calls: boolean; person: Person | null }>("/me"),
  signIn: (credential: string) => post<Person>("/sign-in", { credential }),
  signOut: async () => { await request("/sign-out", { method: "POST" }); },
  deleteMe: async () => { await request("/me", { method: "DELETE" }); },
  saved: () => call<Record<string, { at: number; gone: boolean }>>("/saved"),
  takeSaved: (key: string) => clip(byKey(key)),
  putSaved: async (key: string, at: number, body: Blob) => { await request(byKey(key, at), { method: "PUT", headers: { "Content-Type": "application/octet-stream" }, body }); },
  deleteSaved: async (key: string, at: number) => { await request(byKey(key, at), { method: "DELETE" }); },

  upload: (file: File, oldId?: string) => send<Doc>("/documents", "file", file, file.name, undefined, oldId),
  link: (url: string, oldId?: string) => post<Doc>("/documents/link", { url, old_id: oldId }),
  awake: () => call<unknown>("/health"),
  scan: (doc: string, language: Language) => post<Doc>(`/documents/${doc}/scan`, { language }),
  session: (doc: string) => call<Session>(`/documents/${doc}/session`),
  read: (doc: string) => call<{ pages: ReadPage[] }>(`/documents/${doc}/read`),
  putRead: (doc: string, pages: ReadPage[]) => post<Doc>(`/documents/${doc}/read`, { pages }),
  work: (doc: string) => clip(`/documents/${doc}/work`),
  putWork: (doc: string, work: ArrayBuffer) => call<{ restored: boolean }>(`/documents/${doc}/work`, { method: "PUT", headers: { "Content-Type": "application/octet-stream" }, body: work }),
  leave: async () => { await request("/leave", { method: "POST" }); },
  remove: async (doc: string) => { await request(`/documents/${doc}`, { method: "DELETE" }); },
  file: (doc: string) => clip(`/documents/${doc}/file`),

  transcribe: (doc: string, audio: Blob, signal: AbortSignal) => send<Answer>(`/documents/${doc}/transcribe`, "audio", audio, "doubt", signal),
  dictate: (doc: string, audio: Blob, signal: AbortSignal) => send<Answer>(`/documents/${doc}/dictate`, "audio", audio, "doubt", signal),
  callNotes: (doc: string, about: string) => post<{ notes: string }>(`/documents/${doc}/call`, { about }),
  readPhoto: (doc: string, photo: Blob, language: Language) => {
    const body = new FormData();
    body.append("file", photo, "question.jpg"); body.append("language", language);
    return call<{ text: string }>(`/documents/${doc}/read-photo`, { method: "POST", body });
  },
  doubt: (doc: string, question: string, language: Language, mode: Depth, earlier: { question: string; answer: string }[]) => post<Doubt>(`/documents/${doc}/doubts`, { question, language, mode, earlier }),
  putDoubt: async (doc: string, { id, ...doubt }: Doubt) => { await request(`/documents/${doc}/doubts/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(doubt) }); },
  doubtText: (doc: string, id: string, language: string) => call<{ texts: string[]; headings: string[] }>(`/documents/${doc}/doubts/${id}/text?language=${language}`),
  doubtSpeech: (doc: string, id: string, language: string) => clip(`/documents/${doc}/doubts/${id}/speech?language=${language}`),

  ask: (doc: string, language: Language, pages?: number[]) => post<Question>(`/documents/${doc}/questions`, { language, pages }),
  questionSpeech: (doc: string, id: string) => clip(`/documents/${doc}/questions/${id}/speech`),
  answer: (doc: string, id: string, audio: Blob, signal: AbortSignal) => send<Answer>(`/documents/${doc}/questions/${id}/answer`, "audio", audio, "answer", signal),
  typed: (doc: string, id: string, text: string) => post<Answer>(`/documents/${doc}/questions/${id}/typed`, { text }),
  grade: (doc: string, id: string) => post<Grade>(`/documents/${doc}/questions/${id}/grade`),
  feedbackSpeech: (doc: string, id: string) => clip(`/documents/${doc}/questions/${id}/feedback/speech`),
  followUp: (doc: string, id: string) => post<Question>(`/documents/${doc}/questions/${id}/follow-up`),
  source: (doc: string, id: string) => call<Source>(`/documents/${doc}/questions/${id}/source`),

  studyPages: (doc: string) => call<Topic[]>(`/documents/${doc}/study-pages`),
  topics: (doc: string) => call<string[]>(`/documents/${doc}/topics`),
  lesson: (doc: string, topic: string, language: Language) => post<Lesson>(`/documents/${doc}/lessons`, { topic, language }),
  sceneSpeech: (doc: string, id: string, n: number) => clip(`/documents/${doc}/lessons/${id}/scenes/${n}/speech`),
  newClip: (recording: File, start: number, language: Language) => {
    const body = new FormData();
    body.append("start", start.toFixed(2)); body.append("language", language); body.append("file", recording, "recording");
    return call<{ id: string; video: boolean }>("/clips", { method: "POST", body });
  },
  clip: (id: string) => call<Clip>(`/clips/${id}`),
  clipMedia: (id: string) => clip(`/clips/${id}/media`),
  clipSubtitles: (id: string) => `/api/clips/${id}/subtitles`,
  summary: (doc: string, language: Language, pages: Range) => post<Summary>(`/documents/${doc}/summaries`, { language, ...pages }),
  summarySpeech: (doc: string, id: string, n: number) => clip(`/documents/${doc}/summaries/${id}/sections/${n}/speech`),
  quiz: (doc: string, language: Language, pages: Range) => post<QuizQuestion[]>(`/documents/${doc}/quiz`, { language, ...pages }),
  quizAnswer: (doc: string, id: string, choice: number) => post<QuizResult>(`/documents/${doc}/quiz/${id}/answer`, { choice }),
  paper: (doc: string, language: Language, paper: string | Scheme, pages: Range) => post<PaperCover>(`/documents/${doc}/papers`, { language, ...(typeof paper === "string" ? { length: paper } : { scheme: paper }), ...pages }),
  startPaper: (doc: string, id: string) => post<PaperSheet>(`/documents/${doc}/papers/${id}/start`),
  paperAgain: (doc: string, id: string) => post<PaperCover>(`/documents/${doc}/papers/${id}/again`),
  handIn: (doc: string, id: string, choices: Record<string, number>, texts: Record<string, string>) => post<PaperResult>(`/documents/${doc}/papers/${id}/hand-in`, { choices, texts }, AbortSignal.timeout(180_000)),   // a dead connection can hang for ever; sending twice is safe
  report: (doc: string) => call<Progress[]>(`/documents/${doc}/report`),
};
