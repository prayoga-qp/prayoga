// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { continuumParams, continuumPreset, continuumProblems, crossSectionPoints, defaultContinuum, fromFit, socMatrix } from "./continuum";

describe("continuum wire models", () => {
  it("counts the grid points of a cross-section as the server does", () => {
    const f = defaultContinuum();
    expect(crossSectionPoints({ ...f, cross_section: "rectangle", width_nm: [12, 12], grid_nm: 3 })).toBe(9);
    expect(crossSectionPoints({ ...f, cross_section: "circle", diameter_nm: 1, grid_nm: 4 })).toBe(1);
    expect(continuumProblems({ ...f, cross_section: "rectangle", width_nm: [4, 4], grid_nm: 4 }).join(" ")).toContain("no grid point");
  });

  it("makes the spin-orbit tensor and the job parameters", () => {
    const f = { ...defaultContinuum(), soc_kind: "rashba" as const, soc_strength: 30, soc_axis: "y" as const };
    expect(socMatrix(f)).toEqual([[0, 0, 0], [0, 0, 0], [0, 30, 0]]);
    expect(socMatrix({ ...f, soc_kind: "radial" })).toEqual([[30, 0, 0], [0, 30, 0], [0, 0, 30]]);
    const p = continuumParams(continuumPreset("te", f));
    expect(p).toMatchObject({ seed: "te_wire", band: "valence", masses: [0.11, 0.11, 0.26], shape: "wire", cross_section: "circle", diameter_nm: 65 });
    expect(p.g).toEqual([[2, 0, 0], [0, 2, 0], [0, 0, 2]]);
    expect(p).toMatchObject({ splitting_meV: 63, valleys: 2, soc_meV_nm: [[0, 0, 0], [0, 0, 0], [0, 0, 20]] });
    expect(continuumParams({ ...defaultContinuum(), splitting_meV: 10, valleys: 1 })).toMatchObject({ valleys: 2 });   // Δ needs two valleys
    const old = { ...defaultContinuum() } as Record<string, unknown>;
    delete old.splitting_meV; delete old.valleys;                                                                     // a form saved before
    expect(continuumParams(old as never)).toMatchObject({ splitting_meV: 0, valleys: 1 });
  });

  it("takes a fit's parameters", () => {
    const g = fromFit(defaultContinuum(), { band: "valence", E0_meV: -3, masses: [0.1, 0.1, 0.3], soc_meV_nm: [[12, 0, 0], [0, 12, 0], [0, 0, 12]], fit: { k0_frac: [1 / 3, 1 / 3, 0.5] } });
    expect(g).toMatchObject({ band: "valence", E0_meV: -3, soc_kind: "radial", soc_strength: 12 });
    expect(fromFit(defaultContinuum(), { band: "conduction", E0_meV: 0, masses: [1, 1, 1], soc_meV_nm: [[1, 0, 0], [0, 2, 0], [0, 0, 3]] }).soc_kind).toBe("custom");
    const s = fromFit(defaultContinuum(), { band: "valence", E0_meV: 30, masses: [0.1, 0.1, 0.2], splitting_meV: 60, valleys: 2,
      soc_meV_nm: [[0, 0, 0], [0, 0, 0], [0, 0, 40]], fit: { split_pair: true } });
    expect(s).toMatchObject({ splitting_meV: 60, valleys: 2, soc_kind: "custom" });
  });
});
