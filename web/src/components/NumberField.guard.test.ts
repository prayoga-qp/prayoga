// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Guard (21 Dec 2026): every number a person types goes through NumberField. Fails on Mantine's NumberInput, a raw
// <input type="number">, or the old controlled-number pattern (a text field parsed on every keystroke and written back
// as a number: "1e-12" became "0.12") anywhere in web/src outside NumberField itself.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const SRC = join(__dirname, "..");
const OWN = join("components", "NumberField.tsx");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return n === "node_modules" ? [] : sources(p);
    return /\.(tsx|ts)$/.test(n) && !/\.test\.(tsx|ts)$/.test(n) ? [p] : [];
  });
}

const RULES: [RegExp, string][] = [
  [/\bNumberInput\b/, "Mantine's NumberInput: use NumberField (components/NumberField)"],
  [/<input\b[^>]*type=\{?["']number["']/s, "a raw <input type=\"number\">: use NumberField"],
  [/(?:\bnum|Number|parseFloat|parseInt)\(\s*e\.(?:currentTarget|target)\.value/, "a text field parsed on each keystroke " +
    "(the controlled-number pattern): use NumberField"],
];

describe("number fields", () => {
  it("every numeric input is a NumberField", () => {
    const found: string[] = [];
    for (const p of sources(SRC)) {
      const rel = relative(SRC, p);
      if (rel === OWN) continue;
      const text = readFileSync(p, "utf-8");
      for (const [re, why] of RULES) {
        const m = re.exec(text);
        if (m) found.push(`${rel}:${text.slice(0, m.index).split("\n").length}: ${why}`);
      }
    }
    expect(found).toEqual([]);
  });

  it("the rules catch the patterns they are for", () => {
    const hit = (t: string) => RULES.some(([re]) => re.test(t));
    expect(hit('import { NumberInput } from "@mantine/core";')).toBe(true);
    expect(hit('<input type="number" value={x} />')).toBe(true);
    expect(hit("onChange={(e) => set(num(e.currentTarget.value) ?? e.currentTarget.value)}")).toBe(true);
    expect(hit("onChange={(e) => setN(Number(e.target.value))}")).toBe(true);
    expect(hit('<NumberField label="x" value={v} onChange={setV} />')).toBe(false);
  });
});
