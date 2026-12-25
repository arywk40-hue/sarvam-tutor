import type { ReactNode } from "react";
import { createPortal } from "react-dom";

/** A sheet that exists only on paper. It sits beside the app, so printing it hides the whole app. */
export function Sheet({ kind, children }: { kind: string; children: ReactNode }) {
  return createPortal(<section className="booklet" data-kind={kind} aria-hidden="true">{children}</section>, document.body);
}

export function printSheet(kind: string) {
  document.body.dataset.print = kind;
  window.addEventListener("afterprint", () => { delete document.body.dataset.print; }, { once: true });
  window.print();
}
