// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { atomRows, fmtCalibration, fmtPools, cutoffsFor, elementOf, fmtEstimate, getIn, groupIssues, pathLabels, pathPoints, roughSeconds, roughTime, setIn, setPseudo, speciesRows, uniqueElements,
  withAtoms, type PseudoOption } from "./qe";

const hbn = {
  structure: { lattice: { ibrav: 4, a: 2.504, c: 20 }, positions: "crystal",
    atoms: [["B", 0.333, 0.667, 0], ["N", 0.667, 0.333, 0]] },
  species: { B: { mass: 10.811, pseudo: "B.UPF" }, N: { mass: 14.007, pseudo: "N.UPF" } },
  bands: { nbnd: 12, path: { units: "crystal_b", points: [[0, 0, 0, 40, "G"], [0.333, 0.333, 0, 24, "K"], [0.5, 0, 0, 24, "M"],
    [0.667, -0.333, 0, 40, "K'"], [0, 0, 0, 1, "G"]] } },
};
const opt = (file: string, ew: number, er: number, type = "PAW"): PseudoOption => ({ file, element: "C", source: "", ecutwfc: ew,
  ecutrho: er, relativistic: "scalar", pseudo_type: type, functional: "PBE", z_valence: 4, orbitals: "", projections: true,
  recommended: false, notes: [] });

describe("recipes", () => {
  it("reads the species, their atoms and elements in both forms", () => {
    expect(speciesRows(hbn)).toEqual([{ label: "B", element: "B", pseudo: "B.UPF", count: 1 }, { label: "N", element: "N", pseudo: "N.UPF", count: 1 }]);
    const list = { species: [{ label: "Fe1", pseudo: "Fe.UPF" }, { label: "Fe2", pseudo: "Fe.UPF" }],
      structure: { atoms: [{ species: "Fe1", position: [0, 0, 0] }, ["Fe2", 0.5, 0.5, 0.5]] } };
    expect(speciesRows(list).map((r) => [r.element, r.count])).toEqual([["Fe", 1], ["Fe", 1]]);
    expect(uniqueElements(speciesRows(list))).toEqual(["Fe"]);
    expect(elementOf("Mn_")).toBe("Mn");
  });
  it("changes values without touching the original", () => {
    const r = setIn(hbn, ["cutoffs", "ecutwfc"], 60);
    expect(getIn(r, ["cutoffs", "ecutwfc"])).toBe(60);
    expect((hbn as any).cutoffs).toBeUndefined();
    expect(getIn(setIn(r, ["cutoffs", "ecutwfc"], undefined), ["cutoffs"])).toEqual({});
    expect(setPseudo(hbn, "B", "B2.UPF").species.B).toEqual({ mass: 10.811, pseudo: "B2.UPF" });
    expect(hbn.species.B.pseudo).toBe("B.UPF");
    const list = { species: [{ label: "C", pseudo: "a" }] };
    expect(setPseudo(list, "C", "b").species).toEqual([{ label: "C", pseudo: "b" }]);
  });
  it("counts the path like pw.x and labels it", () => {
    expect(pathPoints(hbn)).toBe(129);
    expect(pathLabels(hbn)).toBe("Γ – K – M – K' – Γ");
    expect(pathPoints({})).toBe(0);
  });
  it("chooses cutoffs for a set of files", () => {
    expect(cutoffsFor([opt("a", 40, 320), opt("b", 45, 300)])).toEqual({ ecutwfc: 45, ecutrho: 360 });
    expect(cutoffsFor([opt("a", 60, 200, "NC")])).toEqual({ ecutwfc: 60, ecutrho: 240 });
    expect(cutoffsFor([opt("a", 0, 0)])).toBeNull();
    // a header's cutoff in odd units (CeO2 from the COD): rounded up, ecutrho from the rounded ecutwfc - no warning
    expect(cutoffsFor([opt("Ce", 46.64946111663, 0), opt("O", 40, 320)])).toEqual({ ecutwfc: 47, ecutrho: 376 });
  });
  it("groups issues and gives a rough time", () => {
    const g = groupIssues([{ level: "note", code: "n", where: "", message: "" }, { level: "error", code: "e", where: "", message: "" }]);
    expect([g.error.length, g.warning.length, g.note.length]).toEqual([1, 0, 1]);
    // hBN: the model's 1-process time; measured in the QE-5 pilot: 118 / 76 / 63 s on 1 / 2 / 4 processes
    const est = { atoms: 2, volume_A3: 1, plane_waves: 1, fft_grid: null, kpoints_scf: 576, kpoints_bands: 129, bands: 12,
      spinor: 1, spins: 1, memory_mb: 1, work: 2.8e10, kpoints_scf_irr: 61, serial_seconds: 104.9 };
    expect(roughSeconds(est, 2)).toBeCloseTo(5 + 104.9 / Math.SQRT2, 6);
    expect(roughTime(est, 2)).toBe("about 80 s");
    expect(roughTime(est, 4)).toBe("about 60 s");
    expect(roughTime(est, 1)).toBe("about 2 min");
    expect(roughTime({ ...est, serial_seconds: 3600 * 5 }, 4)).toBe("about 2.5 h");
    expect(roughTime({ ...est, serial_seconds: 17.3 }, 2)).toBe("about 20 s");      // graphene quick: 12.7 s measured
    expect(roughTime({ ...est, serial_seconds: null }, 4)).toBeNull();
    expect(roughTime({ ...est, serial_seconds: undefined }, 4)).toBeNull();          // a server without the model
    expect(fmtEstimate(est)).toContain("61 SCF k-points (576 before symmetry)");
    expect(fmtEstimate({ ...est, kpoints_scf_irr: null })).toContain("576 SCF k-points (before symmetry)");
  });
});

describe("the atoms of a recipe", () => {
  const r = { species: { B: { pseudo: "B.UPF" }, N: { pseudo: "N.UPF" } },
    structure: { positions: "crystal", atoms: [["B", 0.333, 0.667, 0], { species: "N", position: [0.667, 0.333, 0] }] } };
  it("reads both atom forms as rows", () => {
    expect(atomRows(r)).toEqual([{ label: "B", x: 0.333, y: 0.667, z: 0 }, { label: "N", x: 0.667, y: 0.333, z: 0 }]);
  });
  it("adds a species for a new element and drops one left without atoms", () => {
    const rows = atomRows(r);
    const swapped = withAtoms(r, [rows[0], { ...rows[1], label: "C" }]);
    expect(Object.keys(swapped.species)).toEqual(["B", "C"]);
    expect(swapped.species.C).toEqual({ pseudo: null });
    expect(swapped.species.B).toEqual({ pseudo: "B.UPF" });
    expect(swapped.structure.atoms).toEqual([["B", 0.333, 0.667, 0], ["C", 0.667, 0.333, 0]]);
    expect(swapped.structure.positions).toBe("crystal");
  });
});

describe("the Check's run line (1.0.1)", () => {
  it("k-point pools per step, only those over 1", () => {
    expect(fmtPools({ scf: 4, bands: 2, dos: 1 })).toBe(" · k-point pools: scf 4, bands 2");
    expect(fmtPools({ scf: 1 })).toBe("");
    expect(fmtPools(undefined)).toBe("");
  });
  it("the calibration on this server's runs", () => {
    expect(fmtCalibration({ factor: 1.43, runs: 12, queue: "qe" })).toBe(" (calibrated on 12 runs here: ×1.4)");
    expect(fmtCalibration({ factor: 0.5, runs: 3, queue: "qe-small" })).toBe(" (calibrated on 3 runs here: ×0.50)");
    expect(fmtCalibration(null)).toBe("");
  });
});
