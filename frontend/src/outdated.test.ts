import { expect, test } from "vitest";
import { shouldReload } from "./outdated";

const store = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }; };
const NOW = 1_800_000_000_000;

test("a missing part of the app reloads the page once, not for ever", () => {
  const s = store(), e = new TypeError("Failed to fetch dynamically imported module: https://x/assets/PdfView-1.js");
  expect(shouldReload(e, NOW, s)).toBe(true);
  expect(shouldReload(e, NOW + 5_000, s)).toBe(false);
  expect(shouldReload(e, NOW + 61_000, s)).toBe(true);
  expect(shouldReload(new TypeError("Importing a module script failed."), NOW, store())).toBe(true);
});

test("other errors, and a browser without storage, do not reload", () => {
  expect(shouldReload(new Error("x is undefined"), NOW, store())).toBe(false);
  const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => {} };
  expect(shouldReload(new TypeError("error loading dynamically imported module"), NOW, blocked)).toBe(false);
});
