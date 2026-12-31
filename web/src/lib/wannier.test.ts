// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { buildRecipe, editedRecipe, memoryFromRecipe, routeARecipe, stableKey, type WannierMemory, modelBandsFigure, countWann, defaultWannierMemory, draggedWindows, liveSpreadPoint, filesProblems, projectionsFromDefaults, recipeProblems, runParams,
  suggestMesh, vacuumAxes } from "./wannier";

const SI = [[0, 2.7155, 2.7155], [2.7155, 0, 2.7155], [2.7155, 2.7155, 0]];
const HBN = [[2.504, 0, 0], [-1.252, 2.1685, 0], [0, 0, 20]];

describe("Wannier recipe helpers", () => {
  it("counts Wannier functions from the projections and the atoms", () => {
    expect(countWann({ Si: ["sp3"] }, { Si: 2 })).toBe(8);
    expect(countWann({ Fe: ["s", "p", "d"] }, { Fe: 1 })).toBe(9);
    expect(countWann({ B: ["pz"], N: ["pz"] }, { B: 1, N: 1 }, "spinor")).toBe(4);
  });

  it("takes SKFitter's default orbitals, without s*", () => {
    expect(projectionsFromDefaults([{ symbol: "Si", default_orbitals: ["s", "p", "s*"] }])).toEqual({ Si: ["s", "p"] });
  });

  it("suggests meshes from the cell, with one k-point across vacuum", () => {
    const frac = [[0, 0, 0], [0.25, 0.25, 0.25]];
    expect(suggestMesh(SI, frac, 0.55)).toEqual([4, 4, 4]);
    expect(suggestMesh(SI, frac, 0.27)).toEqual([8, 8, 8]);
    const hbn = [[1 / 3, 2 / 3, 0.5], [2 / 3, 1 / 3, 0.5]];
    expect(vacuumAxes(HBN, hbn)).toEqual([false, false, true]);
    expect(suggestMesh(HBN, hbn, 0.27)[2]).toBe(1);
  });

  it("builds the route-A recipe from the steps", () => {
    const m = { ...defaultWannierMemory("si"), dft_run: "d1", projections: { Si: ["sp3"], C: [] }, num_bands: 12,
      windows: { outer: [-15, 12] as [number, number], frozen: [-15, 1] as [number, number] } };
    expect(buildRecipe(m)).toEqual({ format: "prayoga-wannier-recipe", version: 1, seed: "si", source: { dft_run: "d1" },
      mesh: [4, 4, 4], projections: { Si: ["sp3"] }, iterations: { disentangle: 500, localise: 200 }, num_bands: 12,
      windows: { outer: [-15, 12], frozen: [-15, 1] } });
    expect(recipeProblems(m)).toEqual([]);
    expect(recipeProblems({ ...m, windows: { outer: [-15, 12], frozen: [-16, 1] } })).toEqual(["The frozen window must lie inside the outer one."]);
    expect(runParams(m).kind).toBe("wannier.qe");
    const expert = buildRecipe({ ...m, projections: {}, expert: "f=0.25,0.25,0.25:s\n", num_wann: 4 });
    expect(expert.projections).toEqual({ expert: ["f=0.25,0.25,0.25:s"] });
    expect(expert.num_wann).toBe(4);
  });

  it("projectability disentanglement and SCDM in the recipe", () => {
    const m = { ...defaultWannierMemory("si"), dft_run: "d1", projections: { Si: ["sp3"] }, num_bands: 12,
      windows: { outer: [-15, 12] as [number, number], frozen: [-15, 1] as [number, number] } };
    const pd = { ...m, pd: { min: 0.01, max: 0.95, frozen: false } };
    expect(buildRecipe(pd).windows).toEqual({ projectability: { min: 0.01, max: 0.95 } });
    expect(buildRecipe({ ...pd, pd: { ...pd.pd, frozen: true } }).windows).toEqual({ projectability: { min: 0.01, max: 0.95 }, frozen: [-15, 1] });
    expect(recipeProblems({ ...pd, pd: { min: 0.9, max: 0.5, frozen: false } })).toEqual(["Projectability: min must be below max."]);
    const sc = { ...m, projections: {}, num_bands: 4, num_wann: 4, windows: null, scdm: { entanglement: "isolated" as const, mu: 1, sigma: 2 } };
    const r = buildRecipe(sc);
    expect(r.projections).toBeUndefined();
    expect(r).toMatchObject({ scdm: { entanglement: "isolated" }, num_wann: 4, num_bands: 4 });
    expect(recipeProblems(sc)).toEqual([]);
    expect(recipeProblems({ ...sc, num_wann: null })).toEqual(["Give num_wann for SCDM."]);
    const er = buildRecipe({ ...sc, num_bands: 12, num_wann: 8, windows: m.windows, scdm: { entanglement: "erfc", mu: 1, sigma: 2 } });
    expect(er).toMatchObject({ scdm: { entanglement: "erfc", mu: 1, sigma: 2 }, windows: m.windows });
  });

  it("route B and C: the files they need and the job they send", () => {
    const b = { ...defaultWannierMemory("si"), source: "files" as const, files: { win: "w", amn: "a", mmn: "m" }, efermi: 6.5 };
    expect(filesProblems(b)).toEqual(["Choose the .eig."]);
    expect(runParams({ ...b, files: { ...b.files, eig: "e" } })).toEqual({ kind: "wannier.w90",
      params: { files: { win: "w", amn: "a", mmn: "m", eig: "e" }, spin: "none", efermi: 6.5, seed: "si" } });
    // spinors may add the .spn; it is sent only with spin "spinor"
    const sp = { ...b, files: { ...b.files, eig: "e", spn: "s" } };
    expect((runParams({ ...sp, spin: "spinor" }).params.files as Record<string, string>).spn).toBe("s");
    expect(runParams(sp).params.files).toEqual({ win: "w", amn: "a", mmn: "m", eig: "e" });
    const c = { ...defaultWannierMemory("x"), source: "model" as const, model: { hr: "h" }, spin: "collinear" as const };
    expect(filesProblems(c)).toEqual(["Choose the .wout, or the .win and the _centres.xyz.", "Choose the spin-down _hr.dat."]);
    expect(runParams({ ...c, model: { hr: "h", hr_dn: "d", wout: "o" }, efermi: 1 })).toEqual({ kind: "wannier.model",
      params: { seed: "x", spin: "collinear", hop_cutoff: 0, hr: "h", hr_dn: "d", wout: "o", efermi: 1 } });
  });
});

describe("Wannier windows and live spread", () => {
  it("turns a drag of the shaded windows into new windows", () => {
    const w = { outer: [-15, 12] as [number, number], frozen: [-15, 1] as [number, number] };
    expect(draggedWindows(w, { "shapes[1].y1": 2.3456 })).toEqual({ outer: [-15, 12], frozen: [-15, 2.35] });
    expect(draggedWindows(w, { "shapes[0].y0": 13, "shapes[0].y1": -14 })).toEqual({ outer: [-14, 13], frozen: [-15, 1] });
    expect(draggedWindows(w, { "xaxis.range[0]": 1 })).toBeNull();
    expect(draggedWindows({ outer: [-1, 1] }, { "shapes[1].y0": 0 })).toBeNull();     // no frozen window: shape 1 is a path line
  });
  it("reads the spread from the job's progress message", () => {
    expect(liveSpreadPoint("localisation: iteration 40, spread 14.2031")).toEqual({ phase: "loc", iter: 40, value: 14.2031 });
    expect(liveSpreadPoint("disentanglement: iteration 3, Omega_I 13.5576")).toEqual({ phase: "dis", iter: 3, value: 13.5576 });
    expect(liveSpreadPoint("nscf: k-point 12 of 216")).toBeNull();
  });
});

describe("route B band plot", () => {
  it("draws the mesh states on the path as points", () => {
    const b = { efermi_eV: 0, spin: "none", seeds: ["si"], channels: { si: null }, windows: { frozen: [-10, 1] } as never,
      dft: { x: [0, 1, 2], ticks: [[0, "Γ"], [2, "X"]] as [number, string][], lsda: false, relative: true, source: "structure" as const,
        points: { si: { x: [0, 2], energies: [[-5, 0], [-3, -1]] } } },
      model: { si: [[-5, -4, -3], [0, -0.5, -1]] } };
    const f = modelBandsFigure(b, "si");
    const pts = f.data.find((d: { mode: string }) => d.mode === "markers");
    expect(pts.x).toEqual([0, 0, 2, 2]);
    expect(pts.y).toEqual([-5, 0, -3, -1]);
    expect(f.layout.shapes.filter((s: { type: string }) => s.type === "rect")).toHaveLength(1);   // the frozen window only
  });
});

describe("Wannier recipe text", () => {
  const base: WannierMemory = { ...defaultWannierMemory("si"), dft_run: "dj1" };
  const cases: WannierMemory[] = [
    { ...base, projections: { Si: ["sp3"] }, num_bands: 12, exclude_bands: "1-5", windows: { outer: [-15, 12], frozen: [-15, 1] } },
    { ...base, projections: { Ga: ["s", "p"], As: ["sp3"] }, expert: "f=0.25,0.25,0.25:s", num_wann: 9, windows: { outer: [-10, 5] },
      iterations: { disentangle: 900, localise: 50 }, mesh: [6, 6, 2] },
    { ...base, projections: { Fe: ["s", "p", "d"] }, pd: { min: 0.1, max: 0.9, frozen: true }, windows: { outer: [-8, 2], frozen: [-8, 2] } },
    { ...base, projections: {}, scdm: { entanglement: "erfc", mu: 1.5, sigma: 2 }, num_wann: 18 },
  ];
  it("sets the steps from a recipe so that they build it again", () => {
    for (const m of cases) {
      const r = buildRecipe(m);
      const back = { ...base, ...memoryFromRecipe(JSON.parse(JSON.stringify(r)), base) };
      expect(buildRecipe(back)).toEqual(r);
    }
    const p = memoryFromRecipe({ source: { dft_run: "other" }, exclude_bands: [1, 2, 9], projections: { Si: "sp3" }, mesh: [2, 2, 2] }, base);
    expect(p).toMatchObject({ dft_run: "other", exclude_bands: "1, 2, 9", projections: { Si: ["sp3"] }, windows: null, pd: null, scdm: null });
  });

  it("the edited text runs while the steps match it; a change in the steps rebuilds it", () => {
    expect(stableKey({ b: 1, a: { d: [1, { y: 2, x: 1 }], c: null } })).toBe(stableKey({ a: { c: null, d: [1, { x: 1, y: 2 }] }, b: 1 }));
    const m = cases[0];
    const recipe = { ...buildRecipe(m), dis_conv_tol: 1e-12 };                // a key the steps do not show
    const edited = { ...m, edited: { text: "...", recipe, from: stableKey(buildRecipe(m)) } };
    expect(editedRecipe(edited)?.recipe).toBe(recipe);
    expect(routeARecipe(edited)).toBe(recipe);
    expect(runParams(edited).params.recipe).toBe(recipe);
    const reordered = { ...edited, projections: Object.fromEntries(Object.entries(m.projections).reverse()), windows: { frozen: m.windows!.frozen, outer: m.windows!.outer } };
    expect(routeARecipe(reordered as WannierMemory)).toBe(recipe);           // the settings' keys came back reordered
    const changed = { ...edited, mesh: [8, 8, 8] as [number, number, number] };
    expect(editedRecipe(changed)).toBeNull();
    expect(routeARecipe(changed)).toEqual(buildRecipe(changed));
  });
});

describe("Wannier postw90 files", () => {
  it("the recipe keeps them when asked, and the steps read them back", () => {
    const m = { ...defaultWannierMemory("fe"), dft_run: "d1", projections: { Fe: ["s", "p", "d"] } };
    expect(buildRecipe(m).postw90).toBeUndefined();
    const on = { ...m, postw90: { spin: true, shc_ryoo: false, uhu: true } };
    expect(buildRecipe(on).postw90).toEqual({ keep_files: true, spin: true, shc_ryoo: false, uhu: true });
    expect(memoryFromRecipe(buildRecipe(on), m).postw90).toEqual({ spin: true, shc_ryoo: false, uhu: true });
    expect(memoryFromRecipe({ postw90: true }, m).postw90).toEqual({ spin: false, shc_ryoo: false, uhu: false });
    expect(memoryFromRecipe({ postw90: { keep_files: false, spin: true } }, m).postw90).toBeNull();
  });
});
