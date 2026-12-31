// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";
import { afterEach } from "vitest";
import { nestingWarning } from "./testing/nesting";

// findBy* / waitFor: wait up to 10 s by default (testing-library's 1 s, and later 5 s, failed under load: a step that
// follows a mocked request - a page's query, then a re-render - can take longer on a busy machine; a full Windows run
// at twice its usual time, 22 Dec 2026). Only a failing wait waits that long; the slowest whole test in a normal run
// takes 2.5 s (FreezeHere's number answer), well inside vite.config's testTimeout of 20 s.
configure({ asyncUtilTimeout: 10_000 });

// Web Storage: jsdom's own window.localStorage / sessionStorage. Node 25+ defines global localStorage /
// sessionStorage of its own (undefined, with a warning, unless node runs with --localstorage-file), and that global
// hides jsdom's in the test environment: put jsdom's back (or, if there is none, an in-memory Storage), so the tests
// and the app code under test use one working Storage on any Node version.
function memoryStorage(): Storage {
  const data = new Map<string, string>();
  return {
    get length() { return data.size; },
    clear: () => data.clear(),
    getItem: (k: string) => (data.has(String(k)) ? data.get(String(k))! : null),
    key: (i: number) => Array.from(data.keys())[i] ?? null,
    removeItem: (k: string) => { data.delete(String(k)); },
    setItem: (k: string, v: string) => { data.set(String(k), String(v)); },
  } as Storage;
}
function works(s: unknown): s is Storage {
  try {
    const st = s as Storage;
    st.setItem("__prayoga_test__", "1");
    st.removeItem("__prayoga_test__");
    return typeof st.clear === "function";
  } catch {
    return false;
  }
}
for (const name of ["localStorage", "sessionStorage"] as const) {
  let own: unknown;
  try { own = (globalThis as any)[name]; } catch { own = undefined; }
  if (works(own)) continue;
  let jsdom: unknown;
  try { jsdom = (globalThis as any).jsdom?.window?.[name]; } catch { jsdom = undefined; }
  const storage = works(jsdom) ? jsdom : memoryStorage();
  for (const target of new Set<any>([globalThis, typeof window !== "undefined" ? window : globalThis])) {
    Object.defineProperty(target, name, { value: storage, configurable: true, writable: true });
  }
}

// jsdom lacks these browser APIs that Mantine uses
if (!window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({ matches: false, media: query, onchange: null, addListener() {}, removeListener() {}, addEventListener() {},
       removeEventListener() {}, dispatchEvent: () => false }) as unknown as MediaQueryList;
}
class RO { observe() {} unobserve() {} disconnect() {} }
(globalThis as any).ResizeObserver ??= RO;
Element.prototype.scrollIntoView ??= function () {};

// Canvas: jsdom has no canvas (without the canvas npm package) and prints "Not implemented:
// HTMLCanvasElement.prototype.getContext" with a stack trace whenever something asks for one - Plotly does when it is
// loaded (its WebGL / 2D checks). No context, as a browser without that context type answers: Plotly then goes on
// without it, and the test output stays clean.
if (typeof HTMLCanvasElement !== "undefined") {
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", { value: () => null, configurable: true, writable: true });
}

// Invalid HTML nesting (React: "In HTML, <p> cannot be a descendant of <p>", "<div> cannot be a descendant of <p>")
// fails the test that rendered it: such markup renders differently in the browser (the parser closes the <p>), and the
// warning is easy to miss in a long log. console.error still prints it.
const nesting: string[] = [];
const consoleError = console.error.bind(console);
console.error = (...args: unknown[]) => {
  const found = nestingWarning(args);
  if (found) nesting.push(found);
  consoleError(...args);
};
afterEach(() => {
  if (nesting.length) {
    const found = nesting.splice(0);
    throw new Error(`invalid HTML nesting rendered (React warning):\n${found.join("\n")}`);
  }
});
