// The legacy build also shows pages in browsers that are a year or two old.
import * as pdfjs from "pdfjs-dist/legacy/build/pdf.mjs";
import workerUrl from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import { api } from "./api";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

let last: { doc: string; file: Promise<Blob> } | null = null;   // turning pages does not download the PDF again

export async function openPdf(doc: string) {
  if (last?.doc !== doc) last = { doc, file: api.file(doc) };
  const mine = last;
  try { return pdfjs.getDocument({ data: await (await mine.file).arrayBuffer() }); }
  catch (e) { if (last === mine) last = null; throw e; }
}
