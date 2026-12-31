// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { describe, expect, it } from "vitest";
import { tagged, type ReferenceSection } from "./references";

const ref = (number: number, tags: string[]) => ({ number, key: `k${number}`, citation: "", url: "", tags });
const sections: ReferenceSection[] = [
  { key: "skfitter", program: "SKFitter", references: [ref(1, ["skfitter-fit"]), ref(2, ["skfitter-berry", "skfitter-fit"])] },
  { key: "wannier", program: "Wannier functions", references: [] },
];

describe("tagged", () => {
  it("returns the program's papers with the tag, in their numbered order", () => {
    expect(tagged(sections, "skfitter", "skfitter-fit").map((r) => r.number)).toEqual([1, 2]);
    expect(tagged(sections, "skfitter", "skfitter-berry").map((r) => r.number)).toEqual([2]);
  });
  it("is empty for another program's tag, no papers or while loading", () => {
    expect(tagged(sections, "wannier", "skfitter-fit")).toEqual([]);
    expect(tagged(sections, "wannier", "wannier-method")).toEqual([]);
    expect(tagged(undefined, "skfitter", "skfitter-fit")).toEqual([]);
  });
});
