import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// Node >= 25 trae un `localStorage` global propio (sin archivo = inutilizable) que tapa el de jsdom.
const dom = (globalThis as unknown as { jsdom?: { window: Window } }).jsdom;
for (const name of ["localStorage", "sessionStorage"] as const) {
  if (dom && !(globalThis as Record<string, unknown>)[name]) {
    Object.defineProperty(globalThis, name, { value: dom.window[name], configurable: true });
  }
}

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  localStorage.clear();
});
