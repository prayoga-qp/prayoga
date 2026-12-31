// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { describe, expect, it } from "vitest";
import { bondParamKeys, clampRepeat, defaultRepeat, fitRepeat, isLimited, modelScene, pairShellLabel, pairShellOf, shellColor, shellLegendItems,
  shellRowText, siteLine, siteParamKeys,
  supercellAtoms, supercellBonds, type ModelBond, type StructureView } from "./lattice";
import { pickKeys, rowPick } from "../pages/skfitter/ResultStep";

// simple cubic, one atom, a = 2: 6 first neighbours (2.0 Å), 12 second (2.83 Å)
const SC: StructureView = {
  formula: "Po", n_sites: 1, n_elements: 1, lattice: [[2, 0, 0], [0, 2, 0], [0, 0, 2]], reciprocal: [[3.14, 0, 0], [0, 3.14, 0], [0, 0, 3.14]],
  abc: [2, 2, 2], angles: [90, 90, 90], volume: 8, density: 1, spacegroup: { symbol: "Pm-3m", number: 221, crystal_system: "cubic" },
  n_inequivalent: 1, vacuum_axes: [], dimensionality: "3D",
  elements: [{ symbol: "Po", Z: 84, count: 1, color: "#ab5c00", radius: 1.9 }],
  sites: [{ index: 0, label: "Po1", symbol: "Po", frac: [0, 0, 0], cart: [0, 0, 0], eq: 0, eq_label: "Po1", moment: null }],
  shells: [2, 2.828],
  d0: 2,
  bonds: [
    { i: 0, j: 0, image: [1, 0, 0], dist: 2, shell: 1, label: "Po1–Po1" }, { i: 0, j: 0, image: [0, 1, 0], dist: 2, shell: 1, label: "Po1–Po1" },
    { i: 0, j: 0, image: [0, 0, 1], dist: 2, shell: 1, label: "Po1–Po1" },
    { i: 0, j: 0, image: [1, 1, 0], dist: 2.828, shell: 2, label: "Po1–Po1" },
  ],
  dft_code: "vasp", limit: null,
  limits: { "skfitter.structure_view": true, "skfitter.max_cell_atoms": 8, "skfitter.max_shells": 5, "skfitter.max_basis": 48,
    "skfitter.view_max_atoms": 500, "skfitter.view_max_repeat": 6, "skfitter.view_max_bonds": 1000 },
};

describe("supercells", () => {
  it("draws n1 n2 n3 copies and only bonds with both ends inside", () => {
    const atoms = supercellAtoms(SC, [3, 3, 3]);
    expect(atoms).toHaveLength(27);
    expect(atoms[atoms.length - 1].pos).toEqual([4, 4, 4]);
    // shell 1 bonds along +a, +b, +c inside a 3x3x3 block: 3 directions x 2 x 3 x 3
    expect(supercellBonds(SC.bonds, atoms, 1)).toHaveLength(54);
    expect(supercellBonds(SC.bonds, atoms, 2)).toHaveLength(54 + 2 * 2 * 3);
    expect(supercellBonds(SC.bonds, atoms, 0)).toHaveLength(0);
  });
  it("hides elements", () => {
    expect(supercellAtoms(SC, [2, 2, 2], new Set())).toHaveLength(0);
  });
  it("keeps repeats within the plan", () => {
    expect(clampRepeat([0, 9, 2.4], 6)).toEqual([1, 6, 2]);
    expect(fitRepeat(10, [6, 6, 6], 500, 6)).toEqual([3, 4, 4]);          // 480 atoms
    expect(fitRepeat(2, [3, 3, 3], 500, 6)).toEqual([3, 3, 3]);
    expect(defaultRepeat(SC)).toEqual([2, 2, 2]);
    expect(defaultRepeat({ ...SC, vacuum_axes: [2], n_sites: 2 })).toEqual([3, 3, 1]);
    expect(defaultRepeat({ ...SC, abc: [3.17, 3.17, 12.4], n_sites: 6 })).toEqual([2, 2, 1]);          // bulk MoS2-like
    expect(defaultRepeat({ ...SC, abc: [4.8, 4.8, 15.8], n_sites: 300 })).toEqual([1, 1, 1]);         // over the atom limit
  });
});

const B = (shell: number, image: [number, number, number], keys: string[]): ModelBond =>
  ({ i: 0, j: 0, image, dist: shell === 1 ? 2 : 2.828, shell, label: "Po1–Po1",
    integrals: keys.map((k) => ({ key: k, label: k, v0: 1, eta: 2, value: 1 })) });

describe("model scenes", () => {
  it("draws each bond of a centre atom both ways round, partners in other cells", () => {
    const bonds = [B(1, [1, 0, 0], ["v_C_s-C_s_sss"]), B(1, [0, 1, 0], ["v_C_s-C_s_sss"]), B(1, [0, 0, 1], ["v_C_s-C_s_sss"])];
    const s = modelScene(SC, bonds, 0, shellColor);
    expect(s.bonds).toHaveLength(6);                  // the six first neighbours of simple cubic
    expect(s.atoms).toHaveLength(7);
    expect(s.bonds.every((b) => b.color === shellColor(1))).toBe(true);
    const all = modelScene(SC, bonds, null, shellColor);
    expect(all.bonds).toHaveLength(3);
    expect(all.atoms.filter((a) => a.ghost)).toHaveLength(3);
  });
  it("names the table rows of a bond and of a site", () => {
    expect(bondParamKeys(B(2, [1, 1, 0], ["v_C_p-C_p_pps", "v_C_p-C_p_ppp"]), true, false))
      .toEqual(["v_C_p-C_p_pps_0", "eta_C_p-C_p_pps", "v_C_p-C_p_ppp_0", "eta_C_p-C_p_ppp"]);
    expect(bondParamKeys(B(1, [1, 0, 0], ["v_C_s-C_s_sss"]), false, true)).toEqual(["v_C_s-C_s_sss_0", "s_C_s-C_s_sss_0"]);
    expect(bondParamKeys(B(1, [1, 0, 0], ["v_C_s-C_s_sss"]), true, true)).toEqual(["v_C_s-C_s_sss_0", "eta_C_s-C_s_sss",
      "s_C_s-C_s_sss_0", "eta_s_C_s-C_s_sss"]);
    // per shell: the integral of the bond's own pair shell (B-B at 4.337 Å is shell 2 of B-B: _1)
    const bb = { ...B(4, [1, 1, 0], ["v_B_pz-B_pz_ppp"]), pair: "B-B", pair_shell: 1 };
    expect(bondParamKeys(bb, true, true, true)).toEqual(["v_B_pz-B_pz_ppp_1", "s_B_pz-B_pz_ppp_1"]);
    const site = { index: 0, label: "Fe1", symbol: "Fe", eq_label: "Fe1", onsite: [{ orbital: "d", key: "e_orbit0_Fe_d", value: 1 }],
      soc: [{ family: "d", key: "lambda_Fe_d", value: 0.05 }], exchange: [{ family: "d", key: "delta_spin_Fe_d", value: 2, sign: 1, site_value: 1 }] };
    expect(siteParamKeys(site)).toEqual(["e_orbit0_Fe_d", "lambda_Fe_d", "delta_spin_Fe_d"]);
    const pm = { n_neighbors: 2, n_shells: 2, cutoff: 3, d0: 2, shells: [2, 2.8], n_pairs: 2, warnings: [], distance_decay: true,
      hopping_keys: [], non_orthogonal: false, bonds: [B(1, [1, 0, 0], ["v_Fe_d-Fe_d_dds"]), B(2, [1, 1, 0], ["v_Fe_d-Fe_d_dds", "v_Fe_d-Fe_d_ddp"])], sites: [site],
      limit: null, limits: SC.limits };
    expect([...pickKeys(pm, { kind: "bond", index: 1 })]).toEqual(["v_Fe_d-Fe_d_dds_0", "eta_Fe_d-Fe_d_dds", "v_Fe_d-Fe_d_ddp_0",
      "eta_Fe_d-Fe_d_ddp"]);
    expect([...rowPick(pm, "v_Fe_d-Fe_d_dds_0").bonds]).toEqual([0, 1]);
    expect([...rowPick(pm, "v_Fe_d-Fe_d_ddp_0").bonds]).toEqual([1]);
    expect(rowPick(pm, "lambda_Fe_d").pick).toEqual({ kind: "site", index: 0 });
  });
  it("tells a limit answer from a view", () => {
    expect(isLimited({ limit: { detail: "x", limit: "skfitter.max_cell_atoms", allowed: 8, requested: 10 }, limits: SC.limits })).toBe(true);
    expect(isLimited(undefined)).toBe(false);
  });
  it("writes a site's shells as text", () => {
    expect(siteLine({ index: 0, label: "B1", eq: 0, n_bonds: 9, missing_shells: [], shells: [
      { shell: 1, dist: 1.446, count: 3, by_element: { N: 3 }, beyond: false, neighbours: [] },
      { shell: 2, dist: 2.504, count: 6, by_element: { B: 6 }, beyond: false, neighbours: [] }] }))
      .toBe("B1 - shell 1: 3 × N at 1.446 Å; shell 2: 6 × B at 2.504 Å");
  });
  it("labels bonds by element pair and pair shell (hBN: B-N 1.446 / 2.892 Å, B-B 2.504 / 4.337 Å)", () => {
    const ps = { "B-B": [2.504, 4.337], "B-N": [1.446, 2.892], "N-N": [2.504, 4.337] };
    expect(pairShellOf(ps, "N", "B", 2.892)).toBe(1);
    expect(pairShellOf(ps, "B", "B", 2.504)).toBe(0);                    // the cell's shell 2, B-B's first
    expect(pairShellOf(undefined, "B", "B", 2.504)).toBeNull();
    expect(pairShellLabel({ pair: "B-B", pair_shell: 0 })).toBe("B–B shell 1");
    expect(pairShellLabel({})).toBe("");
    const row = { shell: 2, dist: 2.504, count: 6, by_element: { B: 6 }, beyond: false, neighbours: [] };
    expect(shellRowText(row, "B", ps)).toBe("shell 2: 6 × B at 2.504 Å (B–B shell 1)");
    expect(siteLine({ index: 0, label: "B1", eq: 0, n_bonds: 9, missing_shells: [], shells: [
      { shell: 1, dist: 1.446, count: 3, by_element: { N: 3 }, beyond: false, neighbours: [] }, row] }, "B", ps))
      .toBe("B1 - shell 1: 3 × N at 1.446 Å (B–N shell 1); shell 2: 6 × B at 2.504 Å (B–B shell 1)");
    const bonds = [{ ...B(1, [1, 0, 0], []), pair: "B-N", pair_shell: 0 }, { ...B(2, [0, 1, 0], []), pair: "B-B", pair_shell: 0 },
      { ...B(2, [0, 0, 1], []), pair: "N-N", pair_shell: 0 }, { ...B(3, [1, 1, 0], []), pair: "B-N", pair_shell: 1 }];
    expect(shellLegendItems(bonds, [1.446, 2.504, 2.892]).map((x) => x.label))
      .toEqual(["1: 1.446 Å · B–N 1", "2: 2.504 Å · B–B 1, N–N 1", "3: 2.892 Å · B–N 2"]);
  });
});
