// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { bandsFigure, changedInputs, chosenEngine, curveFigure, engineChoices, defaultInputs, describeProperties, formProblems, linesFigure, mapFigure, parsePath, pathText,
  type CalcDesc } from "./properties";
import { groupViews } from "../pages/properties/PropertyResultView";

const AHC: CalcDesc = {
  id: "geometric.ahc", family: "geometric", title: "Anomalous Hall conductivity", version: 1, help: "", formula: "", requires: {},
  engines: ["native"], inputs: {
    mesh: { kind: "mesh", label: "k-mesh", default: [40, 40, 40] },
    energies: { kind: "energy_grid", label: "Fermi energies", default: { min: -2, max: 2, n: 200 } },
    smearing: { kind: "number", label: "kT", default: 0.02, unit: "eV", min: 0 },
    refine: { kind: "bool", label: "refine", default: true, advanced: true },
  },
};

describe("Properties form", () => {
  it("fills defaults and sends only what changed", () => {
    const v = defaultInputs(AHC);
    expect(v).toEqual({ mesh: [40, 40, 40], energies: { min: -2, max: 2, n: 200 }, smearing: 0.02, refine: true });
    expect(changedInputs(AHC, v)).toEqual({});
    expect(changedInputs(AHC, { ...v, mesh: [60, 60, 1], refine: false })).toEqual({ mesh: [60, 60, 1], refine: false });
    expect(formProblems(AHC, { ...v, smearing: -1, energies: { min: 1, max: 0, n: 5 } })).toHaveLength(2);
  });
  it("reads a k-path with fractions and jumps", () => {
    expect(parsePath("")).toBe("auto");
    const p = parsePath("Γ 0 0 0; M 1/2 0 0 | K 1/3 1/3 0; Γ 0 0 0");
    expect(p).toEqual({ points: [["Γ", [0, 0, 0]], ["M", [0.5, 0, 0]], null, ["K", [1 / 3, 1 / 3, 0]], ["Γ", [0, 0, 0]]] });
    expect(pathText(p)).toBe("Γ 0 0 0; M 0.5 0 0 | K 0.333333 0.333333 0; Γ 0 0 0");
    expect(() => parsePath("Γ 0 0")).toThrow(/three fractional/);
  });
  it("describes a run", () => {
    expect(describeProperties({ calculations: [{ calculator: "geometric.berry_curvature", inputs: { nk: 40 } },
      { calculator: "geometric.ahc", inputs: { mesh: [40, 40, 1] }, engine: "wannierberri" }] }))
      .toBe("berry curvature 40×40, ahc 40×40×1 (WannierBerri)");
  });
  it("lists the engines a calculator has and the server can use", () => {
    const calc = { ...AHC, engines: ["native", "wannierberri"] };
    const reg = { families: [], calculators: [], limits: {},
      engines: { native: { ok: true, title: "Native" }, wannierberri: { ok: false, title: "WannierBerri", message: "Properties needs WannierBerri." } } };
    expect(engineChoices(calc, reg).map((c) => [c.value, c.disabled, c.reason])).toEqual([["native", false, ""],
      ["wannierberri", true, "Properties needs WannierBerri."]]);
    expect(chosenEngine(calc, reg, "wannierberri")).toBe("native");
    reg.engines.wannierberri = { ok: true, title: "WannierBerri", version: "1.8.0" } as any;
    expect(engineChoices(calc, reg)[1].label).toBe("WannierBerri 1.8.0");
    expect(chosenEngine(calc, reg, "wannierberri")).toBe("wannierberri");
    expect(chosenEngine(AHC, reg, "wannierberri")).toBe("native");              // a calculator without it
    expect(engineChoices(calc, undefined)[1].disabled).toBe(true);              // registry not loaded yet
  });
  it("sends a postw90-only calculator to postw90, usable or not", () => {
    const kubo = { ...AHC, id: "optical.kubo", family: "optical", engines: ["postw90"] };
    const reg = { families: [], calculators: [], limits: {},
      engines: { native: { ok: true, title: "Native" }, postw90: { ok: false, title: "postw90.x", message: "no QE worker" } } };
    expect(chosenEngine(kubo, reg)).toBe("postw90");                         // the check then says why it cannot run
    reg.engines.postw90 = { ok: true, title: "postw90.x" } as any;
    expect(chosenEngine(kubo, reg, "native")).toBe("postw90");
  });
});

describe("Properties figures", () => {
  it("draws Fermi lines with one colour per band and the outlines", () => {
    const f = linesFigure({ type: "lines", title: "Fermi lines", x_label: "kx", y_label: "ky", equal_aspect: true,
      lines: [{ name: "band 3", x: [0, 1], y: [0, 1] }, { name: "band 3 (2)", x: [1, 2], y: [1, 0] }, { name: "band 4", x: [0], y: [2] }],
      outline: [[0, 0], [1, 0]], cell: [[0, 0], [0, 1]] });
    const d = f.data as any[];
    expect(d).toHaveLength(5);
    expect(d[0].line.color).toBe(d[1].line.color);
    expect(d[1].showlegend).toBe(false);
    expect(d[2].line.color).not.toBe(d[0].line.color);
    expect((f.layout.yaxis as any).scaleanchor).toBe("x");
  });
  it("draws totals solid and many bands hidden", () => {
    const series = [{ name: "selected", values: [1, 2] }, { name: "occupied", values: [0, 1] },
      ...Array.from({ length: 10 }, (_, i) => ({ name: `band ${i}`, values: [0, i] }))];
    const f = curveFigure({ type: "curve", title: "Ω", x: { label: "k", values: [0, 1] }, series, y_label: "Å²",
      ticks: [[0, "Γ"], [1, "K"]], bands_from: 2 });
    expect((f.data[0] as any).visible).toBe(true);
    expect((f.data[5] as any).visible).toBe("legendonly");
    expect((f.layout.xaxis as any).ticktext).toEqual(["Γ", "K"]);
  });
  it("draws fat bands, spin colours and comparisons", () => {
    const v = { type: "bands" as const, title: "Band structure", x: [0, 1], energies: [[-1, 1], [-0.5, 0.5]], ticks: [[0, "Γ"], [1, "K"]] as [number, string][],
      y_label: "E", weights: { pz: [[1, 0], [0.5, 0.01]] }, spin_z: [[1, -1], [1, -1]] };
    expect(((bandsFigure([v]).data[0]) as any).y).toEqual([-1, -0.5, null, 1, 0.5, null]);
    const fat = bandsFigure([v], { group: "pz" }).data[1] as any;
    expect(fat.x).toHaveLength(2) ;                              // weights below 0.02 are left out
    expect((bandsFigure([v], { spin: true }).data[1] as any).marker.color).toEqual([1, -1, 1, -1]);
    const both = bandsFigure([{ ...v, overlay: true }, { ...v, title: "other", overlay: true }]);
    expect(both.data).toHaveLength(2);
    expect(groupViews([{ ...v, overlay: true }, { ...v, overlay: true }, { type: "table", title: "RMS", headers: [], rows: [] }]).map((g) => g.views.length)).toEqual([2, 1]);
  });
  it("maps with a symmetric colour scale robust to spikes", () => {
    const values = Array.from({ length: 100 }, (_, i) => (i === 50 ? 1000 : (i % 10) - 5));
    const f = mapFigure({ type: "map", title: "Ω", kx: values.map(() => 0), ky: values.map(() => 0), values, label: "Å²", symmetric: true,
      outline: [[0, 0], [1, 0], [0, 1], [0, 0]] });
    expect((f.data[0] as any).marker.cmax).toBeLessThan(10);
    expect((f.data[0] as any).marker.cmin).toBe(-(f.data[0] as any).marker.cmax);
    expect(f.data).toHaveLength(2);
  });
});

describe("formulas", () => {
  it("reads the calculators' LaTeX", async () => {
    const { prettyFormula } = await import("./properties");
    expect(prettyFormula(String.raw`\sigma_{\alpha\beta} = -\frac{e^2}{\hbar}\frac{1}{V N_k}\sum_{\mathbf k}\sum_n f_n\,\Omega_{n,\alpha\beta}`))
      .toBe("σ_(αβ) = - e²/ħ 1/(V Nₖ) ΣₖΣₙ fₙ Ω_(n,αβ)");
    expect(prettyFormula(String.raw`C = \frac{1}{2\pi}\sum_{\square} F_\square,\quad F_\square = \arg\prod_{\partial\square} U_\mu`))
      .toBe("C = 1/2π Σ□ F□,   F□ = argΠ_(∂□) U_μ");
    expect(prettyFormula(String.raw`E_g = \min_{\mathbf k} E_c(\mathbf k)`)).toBe("E_g = minₖ E_c(k)");
    expect(prettyFormula(String.raw`\sqrt{x^2}`)).toBe("√(x²)");
  });
});
