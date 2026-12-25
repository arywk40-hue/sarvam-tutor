import type { Scene } from "./api";
import { captionAt, captions, sceneAt, type Timed } from "./timeline";

/** Draws one frame of a lesson: the title, the page zooming to its passage, and the caption. */
export interface PageImage { image: HTMLCanvasElement; w: number; h: number }   // size in PDF points
type Rect = { x: number; y: number; w: number; h: number };
export interface Layout { width: number; height: number; title: Rect; page: Rect; caption: Rect; titleSize: number; captionSize: number }

export const WIDE: Layout = { width: 1280, height: 720, titleSize: 64, captionSize: 34,
  title: { x: 64, y: 96, w: 480, h: 400 }, page: { x: 600, y: 48, w: 632, h: 500 }, caption: { x: 64, y: 580, w: 1152, h: 110 } };
export const TALL: Layout = { width: 720, height: 1080, titleSize: 58, captionSize: 38,
  title: { x: 48, y: 56, w: 624, h: 190 }, page: { x: 36, y: 262, w: 648, h: 610 }, caption: { x: 36, y: 896, w: 648, h: 160 } };

const DISPLAY = getComputedStyle(document.documentElement).getPropertyValue("--display") || "serif";
const UI = getComputedStyle(document.documentElement).getPropertyValue("--ui") || "sans-serif";
const ease = (t: number) => { const x = Math.min(1, Math.max(0, t)); return x * x * (3 - 2 * x); };

function lines(c: CanvasRenderingContext2D, text: string, width: number): string[] {
  const out: string[] = [];
  for (const w of text.split(/\s+/)) {
    const last = out[out.length - 1];
    if (last !== undefined && c.measureText(`${last} ${w}`).width <= width) out[out.length - 1] = `${last} ${w}`; else out.push(w);
  }
  return out;
}

/** The largest size at which the text fits its box. */
function fit(c: CanvasRenderingContext2D, text: string, box: Rect, size: number, font: (px: number) => string, leading: number) {
  for (let px = size; ; px -= 3) {
    c.font = font(px);
    const l = lines(c, text, box.w);
    if (px <= 20 || (l.length * px * leading <= box.h && l.every((x) => c.measureText(x).width <= box.w))) return { l, px };
  }
}

/** The part of the page to show: all of it at first, then the passage with some room around it. */
function view(page: PageImage, boxes: number[][], box: Rect, zoom: number): Rect {
  const shape = box.w / box.h;
  const whole = page.w / page.h > shape ? { w: page.w, h: page.w / shape } : { w: page.h * shape, h: page.h };
  const far = { x: (page.w - whole.w) / 2, y: (page.h - whole.h) / 2, ...whole };
  if (!boxes.length) return far;
  const x0 = Math.min(...boxes.map((b) => b[0]!)), y0 = Math.min(...boxes.map((b) => b[1]!));
  const x1 = Math.max(...boxes.map((b) => b[2]!)), y1 = Math.max(...boxes.map((b) => b[3]!));
  const w = Math.min(whole.w, Math.max(page.w * .55, (x1 - x0) * 1.12, (y1 - y0) * 1.3 * shape));
  const h = w / shape;
  const hold = (v: number, size: number, all: number) => (size >= all ? (all - size) / 2 : Math.min(all - size, Math.max(0, v)));
  const near = { x: hold((x0 + x1 - w) / 2, w, page.w), y: hold((y0 + y1 - h) / 2, h, page.h), w, h };
  const mix = (a: number, b: number) => a + (b - a) * zoom;
  return { x: mix(far.x, near.x), y: mix(far.y, near.y), w: mix(far.w, near.w), h: mix(far.h, near.h) };
}

export function draw(c: CanvasRenderingContext2D, o: Layout, scenes: Scene[], timed: Timed[], pages: Map<number, PageImage>, topic: string, t: number, still: boolean) {
  const i = sceneAt(timed, t), s = scenes[i]!, at = t - timed[i]!.start, length = timed[i]!.length;
  const back = c.createLinearGradient(0, 0, o.width, o.height);
  back.addColorStop(0, "#ffffff"); back.addColorStop(1, "#c5ecdc");
  c.fillStyle = back; c.fillRect(0, 0, o.width, o.height);
  c.textBaseline = "alphabetic"; c.textAlign = "left";

  const arrive = still ? 1 : ease(at / .5);
  c.fillStyle = "#0a7355"; c.font = `550 25px ${UI}`;
  c.fillText(topic, o.title.x, o.title.y, o.title.w);
  c.globalAlpha = arrive; c.fillStyle = "#1f1f1f";
  const title = fit(c, s.title, { ...o.title, h: o.title.h - 60 }, o.titleSize, (px) => `400 ${px}px ${DISPLAY}`, 1.2);
  title.l.forEach((x, k) => c.fillText(x, o.title.x, o.title.y + 36 + title.px * (.95 + k * 1.2) + (1 - arrive) * 14));
  c.globalAlpha = 1;

  const page = pages.get(s.page), p = o.page;
  c.save();
  c.beginPath(); c.roundRect(p.x, p.y, p.w, p.h, 20);
  c.shadowColor = "#10382d33"; c.shadowBlur = 28; c.shadowOffsetY = 8; c.fillStyle = "#fff"; c.fill();
  c.shadowColor = "transparent"; c.clip();
  if (page) {
    const v = view(page, s.boxes, p, still ? 1 : ease((at - .7) / 1.5)), k = p.w / v.w;
    const x = p.x - v.x * k, y = p.y - v.y * k;
    c.drawImage(page.image, x, y, page.w * k, page.h * k);
    c.globalCompositeOperation = "multiply"; c.globalAlpha = still ? .55 : .55 * ease((at - 1.4) / .6); c.fillStyle = "#ffdf5a";
    for (const [x0, y0, x1, y1] of s.boxes as [number, number, number, number][]) c.fillRect(x + x0 * k - 5, y + y0 * k - 4, (x1 - x0) * k + 10, (y1 - y0) * k + 8);
  }
  c.restore();
  c.font = `550 23px ${UI}`;
  const tag = `Page ${s.page}`, wide = c.measureText(tag).width + 30;
  c.fillStyle = "#0a7355"; c.beginPath(); c.roundRect(p.x + p.w - wide - 16, p.y + p.h - 56, wide, 40, 20); c.fill();
  c.fillStyle = "#fff"; c.fillText(tag, p.x + p.w - wide - 1, p.y + p.h - 28);

  const q = o.caption;
  c.fillStyle = "#10382d"; c.beginPath(); c.roundRect(q.x, q.y, q.w, q.h, 20); c.fill();
  c.fillStyle = "#fff"; c.textAlign = "center";
  const words = fit(c, captionAt(captions(s.text), length, at), { x: 0, y: 0, w: q.w - 56, h: q.h - 16 }, o.captionSize, (px) => `500 ${px}px ${UI}`, 1.3);
  const top = q.y + (q.h - words.l.length * words.px * 1.3) / 2;
  words.l.forEach((x, k) => c.fillText(x, q.x + q.w / 2, top + words.px * (1.02 + k * 1.3)));
  c.textAlign = "left";
}
