// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { bandZoomFigure, defaultEdges, defaultField, defaultModify, describeField, describeModifiers, edgesProblems, edgesRequest,
  fieldMapFigure, fieldProblems, leadBandsFigure, modifiersOf, modifyProblems, parseValleys, slopeRows, sweepFigure, valleyLevelsFigure } from "./fields";
import { calcProblems, calcSpec, defaultCalcForm, defaultDevice, describeRun } from "./negf";

describe("fields of a calculation", () => {
  it("adds the field to the spec only when it is on", () => {
    const f = defaultCalcForm();
    expect(calcSpec(defaultDevice(), "transmission", f).field).toBeUndefined();
    expect(calcSpec(defaultDevice(), "transmission", { ...f, field: defaultField() }).field).toBeUndefined();   // zero B and E
    const on = { ...f, field: { ...defaultField(), B: [0, 0, 300] } };
    expect(calcSpec(defaultDevice(), "ldos", on).field).toMatchObject({ B: [0, 0, 300], peierls: true, zeeman: true });
  });
  it("sweeps |B| for T(B, E) and keeps the rest of the field", () => {
    const f = { ...defaultCalcForm(), field: { ...defaultField(), B: [1, 2, 3], zeeman: false } };
    const s = calcSpec(defaultDevice(), "field_sweep", f);
    expect(s).toMatchObject({ calculation: "field_sweep", energies: { n: 201 }, field_sweep: { B_min: 0, B_max: 10, n: 11, direction: "out-of-plane" },
      field: { B: [0, 0, 0], zeeman: false } });
    expect(calcSpec(defaultDevice(), "lead_bands", f)).toMatchObject({ lead_bands: { nk: 201 }, energies: { min: -2, max: 2 } });
    expect(describeRun({ spec: s })).toContain("T(B, E)");
    expect(describeRun({ spec: calcSpec(defaultDevice(), "transmission", { ...f, field: { ...defaultField(), B: [0, 0, 5] } }) }))
      .toContain("B (0, 0, 5) T");
  });
  it("refuses an electric field along the device", () => {
    const f = { ...defaultField(), E: [0.01, 0, 0] };
    expect(fieldProblems(f, undefined, 0, [[2.46, 0, 0]])).toHaveLength(1);
    expect(fieldProblems({ ...f, E: [0, 0.01, 0] }, undefined, 0, [[2.46, 0, 0]])).toEqual([]);
    expect(calcProblems("field_sweep", { ...defaultCalcForm(), field_sweep: { B_min: 1, B_max: 1, n: 1, direction: "in-plane" } })).toHaveLength(2);
    expect(describeField({ B: [0, 0, 0], E: [0, 0.02, 0] })).toBe("E (0, 0.02, 0) V/Å");
  });
  it("draws T(B, E) and the lead bands", () => {
    const m = fieldMapFigure({ E: [0, 1], B: [1, 2, 3], T: [[1, 1], [1, 3], [3, 3]], direction: [0, 0, 1] });
    expect((m.data[0] as any).type).toBe("heatmap");
    const lb = leadBandsFigure({ k: [0, 1, 2], bands: [[-1, 1], [-0.5, 0.5], [-1, 1]], spec: { energies: { min: -2, max: 2 } } });
    const ys = (lb.data[0] as any).y;
    expect(ys).toEqual([-1, -0.5, -1, null, 1, 0.5, 1, null]);
    expect((lb.layout.yaxis as any).range).toEqual([-2, 2]);
  });
});

describe("model modifiers", () => {
  it("builds the modifier list: gap changes first, the field last", () => {
    const m = defaultModify(2);
    expect(modifyProblems(m, 2)).toEqual(["Switch on at least one change."]);
    const on = { ...m, mass: { ...m.mass, on: true, delta: 0.2 }, zeeman: { ...m.zeeman, on: true }, scissor: { on: true, delta: 0.5, mesh: 12 } };
    const mods = modifiersOf(on, [1, 1, 0]);
    expect(mods.map((x) => x.kind)).toEqual(["onsite_shift", "onsite_shift", "scissor", "zeeman"]);
    expect(mods[0]).toMatchObject({ shift: 0.1, sites: [0] });
    expect(mods[1]).toMatchObject({ shift: -0.1, sites: [1] });
    expect(mods[2]).toEqual({ kind: "scissor", delta: 0.5, mesh: [12, 12, 1] });
    const nv = modifiersOf({ ...on, scissor: { on: true, delta: 0.3, mesh: 0, nValence: 12 } }, [1, 1, 0]);
    expect(nv.find((x) => x.kind === "scissor")).toEqual({ kind: "scissor", delta: 0.3, n_valence: 12 });
    expect(modifyProblems(on, 2)).toEqual([]);
    expect(modifyProblems({ ...on, mass: { ...on.mass, minus: [0] } }, 2)).toContain("Sublattice mass: an atom cannot be on both sublattices.");
    expect(describeModifiers([...mods, { kind: "spinful", auto: true }])).toEqual(["sublattice mass Δ = 0.2 eV", "scissor +0.5 eV",
      "Zeeman B (0, 0, 10) T, spin + orbit"]);
  });
  it("puts atomic spin-orbit coupling first, with Wannier labels when given", () => {
    const m = defaultModify(3);
    const on = { ...m, soc: { on: true, element: "Te", family: "p" as const, lam: 0.49, labels: "" }, scissor: { on: true, delta: 0.2, mesh: 0 } };
    expect(modifiersOf(on).map((x) => x.kind)).toEqual(["atomic_soc", "scissor"]);
    expect(modifiersOf(on)[0]).toEqual({ kind: "atomic_soc", lam: { Te_p: 0.49 } });
    const w = modifiersOf({ ...on, soc: { ...on.soc, family: "all" as const, labels: "pz, px py" } })[0];
    expect(w).toEqual({ kind: "atomic_soc", lam: { Te: 0.49 }, labels: { Te: ["pz", "px", "py"] } });
    expect(modifyProblems({ ...m, soc: { ...on.soc, element: " " } }, 3)).toContain("Spin-orbit coupling: choose the element.");
    expect(describeModifiers([w])).toEqual(["atomic SOC λ(Te) = 0.49 eV (labels given)"]);
  });
  it("adds a uniform electric field before the Zeeman term", () => {
    const m = defaultModify(2);
    const on = { ...m, efield: { on: true, E: [0, 0, 0.2] }, zeeman: { ...m.zeeman, on: true } };
    expect(modifiersOf(on).map((x) => x.kind)).toEqual(["efield", "zeeman"]);
    expect(modifiersOf(on)[0]).toEqual({ kind: "efield", E: [0, 0, 0.2] });
    expect(modifyProblems({ ...m, efield: { on: true, E: [0, 0, 0] } }, 2)).toEqual(["Electric field: give E."]);
    expect(describeModifiers([{ kind: "efield", E: [0, 0, 0.2] }])).toEqual(["electric field E (0, 0, 0.2) V/Å"]);
  });
  it("shifts named orbitals of one element", () => {
    const m = defaultModify(3);
    const mods = modifiersOf({ ...m, shift: { on: true, shift: -0.2, element: "Mo", orbitals: "dz2, dxy" } });
    expect(mods).toEqual([{ kind: "onsite_shift", shift: -0.2, element: "Mo", orbitals: ["dz2", "dxy"] }]);
  });
});

describe("band-edge tools", () => {
  it("reads valleys with fractions and builds the request", () => {
    expect(parseValleys("K = 2/3, 1/3, 0; K' = 1/3 2/3 0")).toEqual({ K: [2 / 3, 1 / 3, 0], "K'": [1 / 3, 2 / 3, 0] });
    expect(() => parseValleys("K = 1/3")).toThrow(/k1, k2, k3/);
    const f = defaultEdges();
    expect(edgesRequest(f)).toMatchObject({ analysis: "field", valleys: "auto", sweep: { B_min: 0, B_max: 10, n: 6, direction: "out-of-plane" } });
    expect(edgesRequest({ ...f, analysis: "angle" })).toMatchObject({ B: 10, angles: { min: 0, max: 90, n: 7, phi: 0 } });
    expect(edgesRequest({ ...f, analysis: "bands", valleys: "none" })).toMatchObject({ B: [0, 0, 10], window: 0.3, valleys: {} });
    expect(edgesRequest({ ...f, analysis: "efield" })).toMatchObject({ analysis: "efield", sweep: { E_min: 0, E_max: 0.3, n: 7 } });
    expect(edgesProblems({ ...f, analysis: "efield", spin: false, orbital: false })).toEqual([]);           // no Zeeman needed
    expect(edgesProblems({ ...f, analysis: "efield", esweep: { E_min: 0.1, E_max: 0.1, n: 5 } })).toEqual(["The field range needs two different ends."]);
    expect(edgesProblems({ ...f, valleys: "custom", custom: "K = x" })).toHaveLength(1);
  });
  it("plots shifts in meV from the first point and lists the g factors", () => {
    const r = { x: "B", direction: [0, 0, 1], valleys: { K: [2 / 3, 1 / 3, 0] }, slopes: { "K:vb": { slope_meV_per_T: 0.1737, g: 3.0 } },
      rows: [{ B: 0, vbm: -0.1, cbm: 1.5, gap: 1.6, direct_gap: 1.6, "K:vb": -0.1, "K:cb": 1.5, "K:gap": 1.6 },
        { B: 10, vbm: -0.0983, cbm: 1.4994, gap: 1.5977, direct_gap: 1.5977, "K:vb": -0.0983, "K:cb": 1.4994, "K:gap": 1.5977 }] };
    const e = sweepFigure(r, "edges");
    expect(e.data.map((d: any) => d.name)).toEqual(["VBM", "CBM", "VB top at K", "CB bottom at K"]);
    expect((e.data[0] as any).y[1]).toBeCloseTo(1.7, 6);
    const g = sweepFigure(r, "gaps");
    expect(g.data.map((d: any) => d.name)).toEqual(["gap", "smallest direct gap", "gap at K"]);
    expect(String((g.layout.title as any).text)).toContain("1.6000 eV");
    expect(slopeRows(r)).toEqual([{ key: "K:vb", slope: 0.1737, g: 3.0 }]);
  });
  it("draws valley levels by spin and the band zoom", () => {
    const v = valleyLevelsFigure({ valley_edges: { K: { vb_levels: [-0.1, -0.25], cb_levels: [1.5, 1.503], vb_spins: [[0, 0, 1], [0, 0, -1]],
      cb_spins: [[0, 0, -1], [0, 0, 1]] } } });
    expect(v.data).toHaveLength(4);
    expect((v.data[0] as any).line.color).toBe("#c0392b");
    expect((v.data[2] as any).yaxis).toBe("y2");
    const z = bandZoomFigure({ bands: { x: [0, 1], energies: [[-0.1, 1.5], [-0.2, 1.6]] }, bands_field: { x: [0, 1], energies: [[-0.1, 1.5], [-0.2, 1.6]] },
      B: [0, 0, 20], ticks: [[0, "Γ"], [1, "K"]], window: [-0.4, 1.8], edges: { vbm: { E: -0.1 }, cbm: { E: 1.5 } } });
    expect(z.data).toHaveLength(4);                                   // gap 1.6 eV > 1.5 x window: two panels
    expect((z.layout as any).yaxis2.range).toEqual([1.5 - 0.3 / 3, 1.8]);
    expect((z.layout.xaxis as any).ticktext).toEqual(["Γ", "K"]);
    const one = bandZoomFigure({ bands: { x: [0, 1], energies: [[-0.1, 0.1], [-0.2, 0.2]] }, ticks: [[0, "Γ"], [1, "K"]], window: [-0.4, 0.4],
      edges: { vbm: { E: -0.1 }, cbm: { E: 0.1 } } });
    expect(one.data).toHaveLength(1);
    expect((one.layout as any).yaxis.range).toEqual([-0.4, 0.4]);
  });
});
