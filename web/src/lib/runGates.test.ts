// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Collaboration C5: every button that starts a job in a project is off for a role that may not run jobs (a viewer),
// with the reason as its tooltip (roleNote(useProjectAccess(), "run")). A new one fails here until it is gated - or
// listed below with why it needs no gate. (The server refuses the job in any case: 403 naming the role.)
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const SRC = join(__dirname, "..");
const NOT_GATED: Record<string, string> = {   // "file:mutation" -> why
  "pages/skfitter/DftStep.tsx:read": "started by the DFT step's own form (upload) - a viewer has no upload",
  "pages/negf/ModelStep.tsx:useRun": "no button: follows a model run chosen in the same step",
  "pages/negf/ModelStep.tsx:fromFile": "a FileButton (upload): a viewer has no upload",
  "pages/skfitter/SetupStep.tsx:load": "started from the saved-fit menu next to the gated Run fit",
};

// what starts a job: POST /jobs, or the helpers that do (lib/wannier.ts, lib/properties.ts, the import upload)
const JOB_STARTERS = /post<Job>\("\/jobs"|submitWannier\(|recipeRun\(|recipeResume\(|importWannierRun\(/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? files(p) : p.endsWith(".tsx") && !p.endsWith(".test.tsx") ? [p] : [];
  });
}

function callBody(src: string, open: number): string {     // from "(" to its matching ")"
  let depth = 0;
  for (let j = open; j < src.length; j++) {
    if (src[j] === "(") depth++;
    else if (src[j] === ")" && --depth === 0) return src.slice(open, j);
  }
  return src.slice(open);
}

function openingTag(src: string, start: number): string {
  let depth = 0;
  for (let j = start + 1; j < src.length; j++) {
    const c = src[j];
    if (c === "{") depth++;
    else if (c === "}") depth--;
    else if (c === ">" && depth === 0 && src[j - 1] !== "=") return src.slice(start, j);
  }
  return src.slice(start);
}

it("every job-starting button in a project is gated by the role", () => {
  const missing: string[] = [];
  let gated = 0;
  for (const path of files(join(SRC, "pages"))) {
    const src = readFileSync(path, "utf8");
    const rel = relative(SRC, path).replace(/\\/g, "/");
    for (const m of src.matchAll(/const (\w+) = useMutation\(\{/g)) {
      const body = callBody(src, m.index! + m[0].length - 2);
      if (!JOB_STARTERS.test(body)) continue;
      const v = m[1];
      if (NOT_GATED[`${rel}:${v}`]) continue;
      const next = src.slice(m.index! + 1).search(/\n(export )?function /);
      const scope = next < 0 ? src.length : m.index! + 1 + next;                 // the component the mutation is in
      for (const c of src.slice(0, scope).matchAll(new RegExp(`onClick=\\{\\(\\) => ${v}\\.mutate\\(`, "g"))) {
        if (c.index! < m.index!) continue;
        const tag = openingTag(src, src.lastIndexOf("<Button", c.index!));
        if (/runNote/.test(tag) || /canRun/.test(tag)) gated++;
        else missing.push(`${rel}: ${v}`);
      }
    }
  }
  expect(missing).toEqual([]);
  expect(gated).toBeGreaterThanOrEqual(25);
});
