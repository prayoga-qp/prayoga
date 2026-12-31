// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { fitClosing, fitLine, gapEdges, gFromSlope, MU_B_MEV, parseMeasurement } from "./scCompare";

describe("compare with measurement", () => {
  it("reads a matrix (our sc_map.csv), three columns, or a curve", () => {
    const m = parseMeasurement("X,G(V=-0.5 mV),G(V=0 mV),G(V=0.5 mV)\n0,1,0,2\n1,1,0.5,3\n");
    expect(m).toEqual({ kind: "map", X: [0, 1], V: [-0.5, 0, 0.5], G: [[1, 0, 2], [1, 0.5, 3]] });
    const t = parseMeasurement("# B V G\nB_T\tV_mV\tG\n1\t0.5\t3\n0\t0.5\t2\n0\t0\t0\n1\t0\t0.5\n");
    expect(t).toEqual({ kind: "map", X: [0, 1], V: [0, 0.5], G: [[0, 2], [0.5, 3]] });
    expect(parseMeasurement("V,G\n-1,0.2\n1,0.3")).toEqual({ kind: "curve", V: [-1, 1], G: [0.2, 0.3] });
    expect(() => parseMeasurement("only one row")).toThrow();
  });

  it("finds the gap edges and fits a critical field and a Zeeman slope", () => {
    const V = Array.from({ length: 201 }, (_, k) => -1 + k * 0.01);
    const X = [0, 0.2, 0.4, 0.6, 0.8, 1.0];
    const E0 = 0.6, Xc = 1.3;
    const edge = (x: number) => E0 * Math.sqrt(1 - (x / Xc) ** 2);
    const G = X.map((x) => V.map((v) => Math.exp(-(((Math.abs(v) - edge(x)) / 0.02) ** 2))));
    const e = gapEdges(V, G);
    e.forEach((v, i) => expect(Math.abs(v - edge(X[i]))).toBeLessThanOrEqual(0.0051));
    const f = fitClosing(X, e)!;
    expect(f.E0).toBeCloseTo(E0, 2);
    expect(Math.abs(f.Xc - Xc)).toBeLessThan(0.03);
    const l = fitLine([0, 1, 2], [0.6, 0.6 - 2 * MU_B_MEV / 2, 0.6 - 2 * MU_B_MEV])!;
    expect(gFromSlope(l.b)).toBeCloseTo(2, 6);
  });
});
