// Adapted from the earlier project's frontend/src/PdfView.tsx (see REUSED.md).
import type { RenderTask } from "pdfjs-dist";
import { useEffect, useRef, useState } from "react";
import { bboxToRect, fitScale, uniqueBoxes } from "./bbox";
import { openPdf } from "./pdf";

/** One PDF page with the cited passages highlighted. */
export default function PdfView({ doc, page, boxes }: { doc: string; page: number; boxes: number[][] }) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [view, setView] = useState<{ scale: number; w: number; h: number } | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let task: RenderTask | null = null;
    const loading = openPdf(doc);
    setError(false); setView(null);
    (async () => {
      try {
        const pg = await (await (await loading).promise).getPage(page);
        const c = canvas.current;
        if (cancelled || !c || !wrap.current) return;
        const scale = fitScale(pg.getViewport({ scale: 1 }).width, wrap.current.clientWidth);
        const viewport = pg.getViewport({ scale });
        const ratio = window.devicePixelRatio || 1;
        c.width = Math.floor(viewport.width * ratio);
        c.height = Math.floor(viewport.height * ratio);
        task = pg.render({ canvas: c, viewport, transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0] });
        setView({ scale, w: viewport.width, h: viewport.height });  // before drawing ends: detailed figures take a while
        await task.promise;
      } catch (e) {
        if (!cancelled && (e as Error).name !== "RenderingCancelledException") setError(true);
      }
    })();
    return () => { cancelled = true; task?.cancel(); loading.then((l) => l.destroy(), () => {}); };
  }, [doc, page]);

  // Percentages keep the highlights in place when the window is resized.
  const pct = (part: number, whole: number) => `${(part / whole) * 100}%`;
  return (
    <div ref={wrap} className="sheet">
      {error && <p role="alert" className="error">This page could not be shown.</p>}
      <canvas ref={canvas} role="img" aria-label={`Page ${page} of your notes`} />
      {view && uniqueBoxes(boxes).map((b) => {
        const r = bboxToRect(b, view.scale);
        return <div key={b.join()} className="mark" style={{
          left: pct(r.left, view.w), top: pct(r.top, view.h), width: pct(r.width, view.w), height: pct(r.height, view.h),
        }} />;
      })}
    </div>
  );
}
