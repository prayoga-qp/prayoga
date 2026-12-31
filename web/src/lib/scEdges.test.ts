// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { describe, expect, it } from "vitest";
import { edgesCsv, guessPanel, overlayFigure, parseEdges } from "./scEdges";

const JSON_SET = JSON.stringify({ panels: {
  Bz: { X: [0, 0.5, 1], upper: [0.6, 0.5, null], lower: [-0.6, -0.5, -0.1], bias_offset_mV: 0.08, x_label: "B_z (T)" },
  XY: { X: [0, 90], upper: [0.2, 0.1], lower: [-0.2, -0.1] },
  CB: { X: [2.07, 2.08], upper: [0.5, 0.3], lower: [-0.5, -0.3] } } });

describe("measured edges (SC5)", () => {
  it("reads JSON panels, a panel list and a single panel", () => {
    const s = parseEdges(JSON_SET);
    expect(s.panels.map((p) => p.name)).toEqual(["Bz", "XY", "CB"]);
    expect(s.panels[0]).toMatchObject({ X: [0, 0.5, 1], upper: [0.6, 0.5, null], bias_offset_mV: 0.08, x_label: "B_z (T)" });
    expect(parseEdges(JSON.stringify({ panels: [{ name: "a", X: [1], upper: [0.1] }] })).panels[0].lower).toEqual([null]);
    expect(parseEdges(JSON.stringify({ X: [1, 2], lower: [-0.1, -0.2] })).panels[0].upper).toEqual([null, null]);
    expect(() => parseEdges(JSON.stringify({ panels: { a: { X: [1] } } }))).toThrow(/upper and\/or lower/);
  });

  it("reads CSV with panels, gaps, and two-column points", () => {
    const s = parseEdges("panel,X,upper,lower\nBz,0,0.6,-0.6\nBz,1,,-0.1\nXY,0,0.2,-0.2\n");
    expect(s.panels).toHaveLength(2);
    expect(s.panels[0]).toMatchObject({ name: "Bz", X: [0, 1], upper: [0.6, null], lower: [-0.6, -0.1] });
    const t = parseEdges("# edges\nB (T),V (mV)\n0,0.5\n0,-0.5\n1,0.2\n");
    expect(t.panels[0]).toMatchObject({ X: [0, 0, 1], upper: [0.5, null, 0.2], lower: [null, -0.5, null] });
    expect(() => parseEdges("a,b,c\n1,2,3")).toThrow(/columns/);
    expect(() => parseEdges("")).toThrow(/empty/);
  });

  it("round-trips through its CSV", () => {
    const s = parseEdges(JSON_SET);
    const back = parseEdges(edgesCsv(s));
    expect(back.panels.map((p) => [p.name, p.X, p.upper, p.lower])).toEqual(s.panels.map((p) => [p.name, p.X, p.upper, p.lower]));
  });

  it("guesses the panel of a map and overlays the edges", () => {
    const s = parseEdges(JSON_SET);
    expect(guessPanel({ variable: "B", label: "|B| (T) along z" }, s)).toBe(0);
    expect(guessPanel({ variable: "angle", label: "θ (°) in the XY plane, |B| = 0.9 T" }, s)).toBe(1);
    expect(guessPanel({ mode: "gate", Vg: [0, 1] }, s)).toBe(2);
    const r = { mode: "field", variable: "B", label: "|B| (T) along z", X: [0, 1], V: [-1, 0, 1], G: [[1, 0, 1], [1, 1, 1]], G_T: [[1, 0, 1], [1, 1, 1]], temperature_K: 0.1 };
    const f = overlayFigure(r, s.panels[0], { xShift: 0, xScale: 1, offset: 0.08 }) as any;
    expect(f.data[0].z).toEqual([[1, 1], [0, 1], [1, 1]]);                     // bias up, sweep across
    expect(f.data[1].x).toEqual([0, 0.5]);
    expect(f.data[1].y[0]).toBeCloseTo(0.52);
    expect(f.data[2].y).toHaveLength(3);
    const g = overlayFigure({ mode: "gate", Vg: [-5, 5], V: [-1, 1], G: [[0, 0], [1, 1]] }, s.panels[2], { xShift: 2.075, xScale: 1000, offset: 0 }) as any;
    expect(g.data[1].x[0]).toBeCloseTo(-5);
    expect(g.layout.xaxis.title.text).toContain("V_g");
    expect((overlayFigure(r, null, { xShift: 0, xScale: 1, offset: 0 }) as any).data).toHaveLength(1);
  });
});
