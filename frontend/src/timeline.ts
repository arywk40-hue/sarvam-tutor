/** When each scene and each caption of a lesson is on screen. Pure, so it can be tested. */
export const GAP = 0.7;        // seconds of quiet after each scene
const CAPTION = 84;            // characters that fit in two lines

export interface Timed { start: number; length: number }

export function timeline(lengths: number[]): { scenes: Timed[]; total: number } {
  let at = 0;
  const scenes = lengths.map((length) => { const s = { start: at, length }; at += length + GAP; return s; });
  return { scenes, total: at };
}

export function sceneAt(scenes: Timed[], t: number): number {
  let i = 0;
  while (i + 1 < scenes.length && t >= scenes[i + 1]!.start) i++;
  return i;
}

/** Reading time for a scene that has no sound. */
export const silentLength = (text: string) => Math.max(3, [...text].length / 14);

/** Split at spaces into short captions of about the same length. */
export function captions(text: string): string[] {
  const words = text.trim().split(/\s+/);
  const target = text.length / Math.ceil(text.length / CAPTION);
  const out: string[] = [];
  for (const w of words) {
    const last = out[out.length - 1];
    if (last !== undefined && last.length + w.length / 2 <= target && last.length + w.length < CAPTION) out[out.length - 1] = `${last} ${w}`;
    else out.push(w);
  }
  return out;
}

/** The caption at `t` seconds into a scene. Longer captions stay longer. */
export function captionAt(parts: string[], length: number, t: number): string {
  const all = parts.reduce((n, p) => n + p.length, 0);
  let left = (t / length) * all;
  for (const p of parts) { left -= p.length; if (left < 0) return p; }
  return parts[parts.length - 1] ?? "";
}
