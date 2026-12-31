// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { bandFigure, fitFigure, windowFigure } from "../components/SkfitterPlots";
import { fitMetrics, paramsTsv } from "../pages/skfitter/ResultStep";
import type { StoredFile } from "./api";
import { SOC_NEEDS_SOC_RUN, SOC_NOT_DETERMINED, socWarning, bandWindowText, compensatedMagnet, exchangeAt, magneticPossible, momentsText, socError, addExtraSite, applyOverrides, applySaved, cfgFits, cfgSignature, cleanCfg, defaultCfg, elementPair, expandExchange,
  FIX_HALF_WIDTH, newExtraLabel, removeExtraSite, socChoices, toggleSoc, type Cfg, exportKmesh, guessFiles, integralLabel, paramLabel, parseIntegralKey,
  readTable, seedFrom, spinTexturePossible, withSideData, type DftResult, type FitResult, type SkForms } from "./skfitter";
import { characterFigure, kLabel, type CharacterView } from "./skfitter";

const file = (id: string, name: string, created = "2026-09-24T00:00:00Z"): StoredFile =>
  ({ id, name, created_at: created, project_id: "p", job_id: null, kind: "input", size: 1, content_type: "", status: "ready" });

describe("DFT files", () => {
  const vasp = [{ role: "kpoints", label: "KPOINTS", name: "KPOINTS", required: true },
    { role: "vasprun", label: "vasprun.xml", name: "vasprun.xml", required: true }];
  it("guesses which upload is which file, newest first, keeping a choice already made", () => {
    const up = [file("a", "vasprun.xml", "2026-01-01"), file("b", "vasprun_soc.xml", "2026-02-01"), file("k", "KPOINTS"), file("n", "notes.txt")];
    expect(guessFiles(vasp, up, {})).toEqual({ kpoints: "k", vasprun: "b" });
    expect(guessFiles(vasp, up, { vasprun: "a" })).toEqual({ kpoints: "k", vasprun: "a" });
    expect(guessFiles(vasp, up, { vasprun: "gone" }).vasprun).toBe("b");
    const qe = [{ role: "qe_xml", label: "", name: "", required: true }, { role: "qe_bands_in", label: "", name: "", required: false },
      { role: "qe_scf", label: "", name: "", required: false }, { role: "qe_projwfc", label: "", name: "", required: false }];
    const qu = [file("x", "graphene.xml"), file("i", "bands.in"), file("s", "scf.out"), file("p", "gr.projwfc_up")];
    expect(guessFiles(qe, qu, {})).toEqual({ qe_xml: "x", qe_bands_in: "i", qe_scf: "s", qe_projwfc: "p" });
  });
  it("guesses the off-path run and the bands.x spin files (filband with .1 .2 .3)", () => {
    const roles = ["qe_xml", "qe_bands_in", "qe_projwfc", "qe_spin", "qe_spin_1", "qe_spin_2", "qe_spin_3", "extra_xml",
      "extra_bands_in", "extra_projwfc", "extra_spin", "extra_spin_1", "extra_spin_2", "extra_spin_3"]
      .map((role) => ({ role, label: "", name: "", required: role === "qe_xml" }));
    const up = [file("x", "wse2.xml"), file("i", "bands.in"), file("p", "wse2.projwfc_up"),
      file("ex", "wse2_extra.xml", "2026-10-01"), file("ei", "extra_bands.in"), file("ep", "extra.projwfc_up"),
      file("s", "bands.dat"), file("s1", "bands.dat.1"), file("s2", "bands.dat.2"), file("s3", "bands.dat.3"),
      file("es", "extra_bands.dat"), file("es1", "extra_bands.dat.1"), file("es2", "extra_bands.dat.2"), file("es3", "extra_bands.dat.3"),
      file("lone", "other.dat"), file("lone1", "other.dat.1")];
    expect(guessFiles(roles, up, {})).toEqual({ qe_xml: "x", qe_bands_in: "i", qe_projwfc: "p", qe_spin: "s", qe_spin_1: "s1",
      qe_spin_2: "s2", qe_spin_3: "s3", extra_xml: "ex", extra_bands_in: "ei", extra_projwfc: "ep", extra_spin: "es",
      extra_spin_1: "es1", extra_spin_2: "es2", extra_spin_3: "es3" });
    // without an off-path run nothing is guessed for it, and the newest XML that is not off-path stays the bands run
    expect(guessFiles(roles, up.filter((f) => !f.name.includes("extra")), {})).not.toHaveProperty("extra_xml");
  });
  it("a set-up saved before C3 (no off-path setting) with the off-path file: ticked, fitted as then", () => {
    const base = { orbital_config: { B: ["pz"] }, include_soc: false } as unknown as Cfg;
    const d = { meta: { dft_code: "espresso", soc: false }, dft: { code: "espresso", files: { qe_xml: "x", extra_xml: "e" }, cache_file: "c" } } as unknown as DftResult;
    expect(withSideData(base, d).extra_kpoints).toEqual({ weight: 1, holdout: 0.2, seed: 0 });
    expect(withSideData({ ...base, extra_kpoints: { weight: 3, holdout: 0.1, seed: 2 } }, d).extra_kpoints).toEqual({ weight: 3, holdout: 0.1, seed: 2 });
    expect(withSideData({ ...base, extra_kpoints: null }, d).extra_kpoints).toBeNull();        // only an explicit "no" unticks
  });
  it("keeps the off-path and spin-texture set-up to what the DFT files allow", () => {
    const base = { orbital_config: { W: ["d"] }, include_soc: true } as unknown as Cfg;
    const dft = (code: string, files: Record<string, string>, soc = true) =>
      ({ meta: { dft_code: code, soc }, dft: { code, files, cache_file: "c" } }) as unknown as DftResult;
    const qe = dft("espresso", { qe_xml: "x", qe_spin: "s", extra_xml: "e" });
    expect(withSideData(base, qe)).toMatchObject({ extra_kpoints: { weight: 1, holdout: 0.2, seed: 0 }, spin_texture: true });
    expect(withSideData({ ...base, spin_texture: false, extra_kpoints: { weight: 3, holdout: 0, seed: 1 } }, qe))
      .toMatchObject({ spin_texture: false, extra_kpoints: { weight: 3, holdout: 0 } });
    expect(withSideData({ ...base, extra_kpoints: null }, qe)).toMatchObject({ extra_kpoints: null });   // not fitted: kept
    const plain = withSideData({ ...base, spin_texture: true, extra_kpoints: { weight: 3, holdout: 0, seed: 1 } }, dft("espresso", { qe_xml: "x" }));
    expect(plain).not.toHaveProperty("spin_texture");
    expect(plain).not.toHaveProperty("extra_kpoints");
    expect(withSideData({ ...base, include_soc: false }, qe)).not.toHaveProperty("spin_texture");
    expect(spinTexturePossible(dft("vasp", { vasprun: "v" }))).toBe(true);          // non-collinear vasprun.xml
    expect(spinTexturePossible(dft("vasp", { vasprun: "v" }, false))).toBe(false);
    expect(withSideData(base, dft("vasp", { vasprun: "v" }))).toMatchObject({ spin_texture: false });   // VASP: the user's choice
  });
  it("makes a seedname from the project name", () => {
    expect(seedFrom("Fe bcc (SOC)")).toBe("fe_bcc_soc");
    expect(seedFrom("  ")).toBe("fit");
  });
});

describe("fit set-up", () => {
  const forms = { setup_defaults: { n_bands_below: 6, n_bands_above: 5, n_neighbors: 2, symprec: 1e-3, fit_eta: true, fixed_eta: 2.5,
    non_orthogonal: false, tb_nelect: null } } as unknown as SkForms;
  const dft = { meta: { soc: false, magnetic: true }, elements: [{ symbol: "Fe", default_orbitals: ["s", "d"], default_magnetic: ["d"] }] } as unknown as DftResult;
  it("starts from the desktop's defaults for the DFT data", () => {
    const c = defaultCfg(forms, dft);
    expect(c.orbital_config).toEqual({ Fe: ["s", "d"] });
    expect(c.magnetic_orbitals).toEqual({ Fe: ["d"] });
    expect(c.n_bands_below).toBe(6);
    expect(cfgSignature(c)).not.toBe(cfgSignature({ ...c, n_neighbors: 3 }));
    expect(cfgSignature(c)).toBe(cfgSignature({ ...c }));
    expect(cfgSignature({ ...c, hopping_mode: "decay" })).toBe(cfgSignature(c));          // the default: as before
    expect(cfgSignature({ ...c, hopping_mode: "shell" })).not.toBe(cfgSignature(c));
  });
  it("reads the parameter table like the desktop (errors per row, start clipped into the bounds)", () => {
    const rows = [{ key: "a", group: "", start: "5", lo: "-1", hi: "2" }, { key: "b", group: "", start: "x", lo: "0", hi: "1" },
      { key: "c", group: "", start: "0", lo: "1", hi: "1" }];
    const t = readTable(rows);
    expect(t.initial).toEqual({ a: 2 });
    expect(t.bounds).toEqual({ a: [-1, 2] });
    expect(Object.keys(t.errors)).toEqual(["b", "c"]);
    const [next, n] = applySaved(rows, { a: 0.123456789, z: 1 });
    expect(n).toBe(1);
    expect(next[0].start).toBe("0.123457");
  });

  // the per-shell starts from a decay-law fit are SKFitter's (shell_start_from_decay, through /skfitter/paramfile):
  // server/tests/test_skfitter_pair_labels.py checks them on hBN (the decay model's bands to 1e-8 eV)

  it("reads SKFitter's element-pair parameter names", () => {
    expect(parseIntegralKey("v_Mn_d-Ir_d_dds_1")).toEqual({ pre: "v", el1: "Mn", tag1: "d", el2: "Ir", tag2: "d", label: "dds",
      shell: 1, btype: "Mn_d-Ir_d_dds", pair: "Ir-Mn" });
    expect(parseIntegralKey("s_B_pz-N_pz_ppp")?.shell).toBeNull();
    expect(parseIntegralKey("v_dds_0")).toBeNull();
    expect(parseIntegralKey("v_pz.pz.p_0")).toBeNull();
    expect(elementPair("N", "B")).toBe("B-N");
    expect(integralLabel("v_B_pz-N_pz_ppp_0")).toBe("B pz–N pz π");
    expect(paramLabel("v_B_pz-B_pz_ppp_1")).toBe("B pz–B pz π · B–B shell 2");
    expect(paramLabel("s_B_pz-N_pz_ppp_0")).toBe("overlap B pz–N pz π · B–N shell 1");
    expect(paramLabel("eta_B_pz-N_pz_ppp")).toBe("η B pz–N pz π");
    expect(paramLabel("eta_s_B_pz-N_pz_ppp")).toBe("η overlap B pz–N pz π");
    expect(paramLabel("e_orbit0_B_pz")).toBe("");
  });
});

describe("plots and result", () => {
  const seg = { color: "#2a78d6", width: 1.5, x: [0, 1, null], y: [0, 1, null] };
  it("draws spin panels side by side with the k-path ticks", () => {
    const { data, layout } = bandFigure({ panels: [{ title: "Spin up (majority)", traces: [seg] }, { title: "Spin down (minority)", traces: [seg] }],
      legend: [{ label: "d", color: "#1baf7a" }], colorbar: null, note: "", window: [-6, 6], x_range: [0, 2], ticks: [0, 1, 2], tick_labels: ["Γ", "X", "M"] });
    expect(data.filter((d: any) => d.xaxis === "x2")).toHaveLength(1);
    expect(layout.xaxis.ticktext).toEqual(["Γ", "X", "M"]);
    expect(layout.yaxis2.matches).toBe("y");
    expect(layout.annotations.map((a: any) => a.text)).toEqual(["Spin up (majority)", "Spin down (minority)"]);
    expect(data.at(-1).name).toBe("d");
  });
  it("highlights the fitted window", () => {
    const { data } = windowFigure({ fitted: [seg], others: [seg], window: [-6, 6], x_range: [0, 1], ticks: [0, 1], tick_labels: null }, 2);
    expect(data.map((d: any) => d.name).filter(Boolean)).toEqual(["fitted (2 bands)", "not fitted"]);
  });
  const r = {
    x: [0, 1, 2], ticks: [0, 2], tick_labels: ["Γ", "K"], e_dft: [[-1, 0, -1], [1, 2, 1]], e_tb: [[-1.1, 0, -1], [1, 2.1, 1]],
    rmse_meV: 45.678, report: { near_fermi: 12.3, symmetry_points: null }, cancelled: true, stop_reason: "", non_orthogonal: false,
    params: {}, rows: [{ group: "Hopping", key: "v_pps_0", value: 1.23456789, lo: -8, hi: 8, at_bound: false, initial: 0 }],
    info: { nk: 3, n_target_bands: 2 }, seed: "g", convergence: null,
  } as unknown as FitResult;
  it("draws DFT vs tight-binding with the RMSE", () => {
    const { data, layout } = fitFigure(r);
    expect(data.filter((d: any) => d.showlegend).map((d: any) => d.name)).toEqual(["DFT", "Tight-binding fit"]);
    expect(layout.annotations[0].text).toBe("RMSE = 45.7 meV");
    expect(layout.yaxis.range[0]).toBeCloseTo(-1.4);
  });
  it("summarises the errors and copies the parameter table", () => {
    expect(fitMetrics(r)).toBe("RMSE 45.68 meV over 3 k-points × 2 bands  ·  within 0.5 eV of E_F: 12.30 meV  ·  stopped early");
    // the CLI's 1 eV window
    expect(fitMetrics({ ...r, cancelled: false, report: { near_fermi_1eV: 58.412 } } as typeof r))
      .toBe("RMSE 45.68 meV over 3 k-points × 2 bands  ·  within 1 eV of E_F: 58.41 meV");
    expect(paramsTsv(r).split("\n")[1]).toBe("Hopping\tv_pps_0\t1.23457\t0\t[-8, 8]");
  });
});

describe("export and the illustrative project's set-up", () => {
  const graphene = [[2.468, 0, 0], [-1.234, 2.137, 0], [0, 0, 20]];
  const bulk = [[0, 2.7, 2.7], [2.7, 0, 2.7], [2.7, 2.7, 0]];
  it("chooses the desktop's export k-meshes", () => {
    expect(exportKmesh(graphene)).toEqual([12, 12, 1]);
    expect(exportKmesh(bulk)).toEqual([8, 8, 8]);
  });
  it("an illustrative project: its fixed starting values", () => {
    const rows = [{ key: "lambda_C_p", group: "Spin-orbit", start: "0", lo: "0", hi: "1" }, { key: "v_sss_0", group: "Hopping", start: "-5", lo: "-8", hi: "2" }];
    const out = applyOverrides(rows, { lambda_C_p: [0.0077, 0.00769, 0.00771], other_key: [1, 0, 2] });
    expect(out[0]).toMatchObject({ start: "0.0077", lo: "0.00769", hi: "0.00771" });
    expect(out[1]).toBe(rows[1]);
  });
});

describe("result table", () => {
  it("names every n-th row in English", async () => {
    const { ordinal } = await import("../pages/skfitter/PropertiesStep");
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 102].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "102nd"]);
  });
});

describe("orbital character tab", () => {
  const cv: CharacterView = {
    points: [{ label: "G", index: 0, frac: [0, 0, 0] }], error: "",
    k: { index: 0, frac: [0, 0, 0], label: "G", asked: null, distance: 0, x: 0 },
    channels: ["Mn d", "Te p", "unassigned"],
    rows: [{ band: 3, E: -0.5, spin: "up", weights: { "Mn d": 0.2, "Te p": 0.7, unassigned: 0.1 }, total: 0.9 },
      { band: 4, E: 1.2, spin: "down", weights: { "Mn d": 0.8, "Te p": 0.1, unassigned: 0.1 }, total: 0.9 }],
  };
  it("stacks one horizontal bar per fitted state, one trace per channel", () => {
    const f = characterFigure(cv, ["#111111", "#222222"]);
    expect(f.data).toHaveLength(3);
    expect((f.data[0] as any).x).toEqual([0.2, 0.8]);
    expect((f.data[1] as any).orientation).toBe("h");
    expect((f.data[2] as any).marker.color).toBe("#d4d2ca");          // unassigned: grey
    expect((f.data[0] as any).y[0]).toContain("↑");
    expect(String((f.layout as any).title.text)).toContain("Γ");
  });
  it("writes Γ for G in path labels", () => {
    expect(kLabel("G")).toBe("Γ");
    expect(kLabel("G'")).toBe("Γ′");
    expect(kLabel("K")).toBe("K");
  });
});

describe("SKFitter 1.1 / 1.1.1 set-up options", () => {
  const base: Cfg = { orbital_config: { Ni: ["s", "d_t2g", "d_eg"], O: ["p"] }, magnetic_orbitals: { Ni: ["d"] }, n_bands_below: 4,
    n_bands_above: 2, n_neighbors: 2, symprec: 1e-3, fit_eta: true, fixed_eta: 2.5, include_soc: true, non_orthogonal: false,
    tb_nelect: null };
  const fam = (o: string) => ({ d_t2g: "d", d_eg: "d", pxy: "p", pz: "p" } as Record<string, string>)[o] ?? o;

  it("keeps the signatures of older set-ups and changes them for each new option", () => {
    const sig = cfgSignature(base);
    expect(cfgSignature({ ...base, site_classes: "structure", exchange: "global", moment_tol: 0.05 })).toBe(sig);
    for (const extra of [{ soc_orbitals: { Ni: ["d_t2g"] } }, { extra_sites: { X: [[0.25, 0, 0]] } }, { site_classes: "magnetic" as const },
      { exchange: "class" as const }]) expect(cfgSignature({ ...base, ...extra })).not.toBe(sig);
    expect(cfgSignature({ ...base, site_classes: "magnetic", moment_tol: 0.2 }))
      .not.toBe(cfgSignature({ ...base, site_classes: "magnetic" }));
    expect(cfgSignature({ ...base, moment_tol: 0.2 })).toBe(sig);          // only with magnetic classes
  });

  it("sends only what is set (cleanCfg) and accepts a saved set-up with extra sites (cfgFits)", () => {
    const c = cleanCfg({ ...base, include_soc: false, soc_orbitals: { Ni: ["d"] }, site_classes: "structure", moment_tol: 0.2,
      exchange: "global", extra_sites: {} });
    expect(["soc_orbitals", "site_classes", "moment_tol", "exchange", "extra_sites"].filter((k) => k in c)).toEqual([]);
    const withX = addExtraSite(base, "X", [0.25, 0, 0]);
    expect(withX.orbital_config.X).toEqual(["s"]);
    expect(cfgFits(withX, ["Ni", "O"])).toBe(true);
    expect(cfgFits({ ...base, orbital_config: { ...base.orbital_config, X: ["s"] } }, ["Ni", "O"])).toBe(false);
    expect(cfgFits(base, ["Ni", "O", "Li"])).toBe(false);
  });

  it("adds and removes extra sites", () => {
    expect(newExtraLabel(base)).toBe("X");
    let c = addExtraSite(addExtraSite(base, "X", [0.25, 0, 0]), "X", [0.75, 0, 0]);
    expect(newExtraLabel(c)).toBe("X2");
    expect(c.extra_sites).toEqual({ X: [[0.25, 0, 0], [0.75, 0, 0]] });
    c = removeExtraSite({ ...c, soc_orbitals: { X: ["p"], Ni: ["d"] } }, "X", 0);
    expect(c.extra_sites).toEqual({ X: [[0.75, 0, 0]] });
    c = removeExtraSite(c, "X", 0);
    expect(c.extra_sites).toBeUndefined();
    expect("X" in c.orbital_config).toBe(false);
    expect(c.soc_orbitals).toEqual({ Ni: ["d"] });
  });

  it("offers the p / d / f families and their subshells for spin-orbit coupling", () => {
    expect(socChoices(["s", "d_t2g", "d_eg"], fam)).toEqual(["d", "d_t2g", "d_eg"]);
    expect(socChoices(["s"], fam)).toEqual([]);
    expect(toggleSoc({ Ni: ["d"] }, "Ni", "d", false)).toEqual({});
    expect(toggleSoc({}, "Ni", "d_t2g", true)).toEqual({ Ni: ["d_t2g"] });
  });

  it("holds a fixed parameter at its start value", () => {
    const rows = [{ key: "lambda_Ni_d", group: "", start: "0.05", lo: "0", hi: "1", fixed: true },
      { key: "b", group: "", start: "", lo: "0", hi: "1", fixed: true }];
    const t = readTable(rows);
    expect(t.initial).toEqual({ lambda_Ni_d: 0.05 });
    expect(t.bounds.lambda_Ni_d[0]).toBeCloseTo(0.05 - FIX_HALF_WIDTH, 12);
    expect(t.bounds.lambda_Ni_d[1]).toBeCloseTo(0.05 + FIX_HALF_WIDTH, 12);
    expect(Object.keys(t.errors)).toEqual(["b"]);
  });

  it("gives a value written for the global exchange to every site class (the server's exchange_classes)", () => {
    const classes = { delta_spin_Mn_d: ["delta_spin_orbit0_Mn_d", "delta_spin_orbit1_Mn_d"] };
    expect(expandExchange({ delta_spin_Mn_d: 4, delta_spin_orbit1_Mn_d: 3, e_orbit0_Mn_s: 6 }, classes))
      .toEqual({ delta_spin_orbit0_Mn_d: 4, delta_spin_orbit1_Mn_d: 3, e_orbit0_Mn_s: 6 });
    expect(expandExchange({ delta_spin_Mn_d: 4 }, undefined)).toEqual({ delta_spin_Mn_d: 4 });
    const rows = ["delta_spin_orbit0_Mn_d", "delta_spin_orbit1_Mn_d"].map((key) => ({ key, group: "", start: "0", lo: "-5", hi: "5" }));
    const next = applyOverrides(rows, { delta_spin_Mn_d: [4, 0, 8] }, classes);
    expect(next.map((r) => [r.start, r.lo, r.hi])).toEqual([["4", "0", "8"], ["4", "0", "8"]]);
    const [saved, n] = applySaved(rows, { delta_spin_Mn_d: 2.5 }, classes);
    expect(n).toBe(2);
    expect(saved[1].start).toBe("2.5");
  });

  it("puts a saved fit's values on top of an illustrative project's fixed starts, keeping its bounds (MnTe)", () => {
    // SetupStep applies the overrides only to a table built from the model / a set; a saved fit and the user's edits
    // come after them (before 15 Nov the overrides were applied again on every change: δ and Mn s stayed 4 and 6)
    const classes = { delta_spin_Mn_d: ["delta_spin_orbit0_Mn_d"] };
    const rows = ["e_orbit0_Mn_s", "delta_spin_orbit0_Mn_d"].map((key) => ({ key, group: "", start: "0", lo: "-5", hi: "5" }));
    const built = applyOverrides(rows, { e_orbit0_Mn_s: [6, 3, 12], delta_spin_Mn_d: [4, 0, 8] }, classes);
    const [saved, n] = applySaved(built, { e_orbit0_Mn_s: 3, delta_spin_orbit0_Mn_d: 7.134 }, classes);
    expect(n).toBe(2);
    expect(saved.map((r) => [r.start, r.lo, r.hi])).toEqual([["3", "3", "12"], ["7.134", "0", "8"]]);
  });
});

describe("spin-orbit coupling needs a run that carries it (issue 23)", () => {
  it("refuses it on spin-degenerate runs without spin-orbit coupling, as the server's soc_error", () => {
    expect(SOC_NEEDS_SOC_RUN).toBe("Spin-orbit needs a DFT run with spin-orbit (noncollinear). This run has none; turn "
      + "spin-orbit off or use an SOC run.");
    expect(socError({ soc: false, magnetic: false }, true)).toBe(SOC_NEEDS_SOC_RUN);   // hBN, a compensated AFM (up = down)
    expect(socError({ soc: false, magnetic: false }, false)).toBe("");
    expect(socError({ soc: true, magnetic: false }, true)).toBe("");                   // graphene-soc, Pt
    expect(socError({ soc: false, magnetic: true }, true)).toBe("");                   // Iron-Magnetic: split bands
    // ... allowed there, but warned: the bands of a run without spin-orbit coupling do not determine λ
    expect(SOC_NOT_DETERMINED).toBe("λ is not determined by this DFT run (no spin-orbit)");
    expect(socWarning({ soc: false, magnetic: true }, true)).toBe(SOC_NOT_DETERMINED);
    expect(socWarning({ soc: true, magnetic: false }, true)).toBe("");
    expect(socWarning({ soc: false, magnetic: true }, false)).toBe("");
  });
});

describe("band numbers from 1 (issue 25)", () => {
  it("shows the window as Quantum ESPRESSO counts bands", () => {
    // hBN: indices 3-4 (0-based) are the 4th and 5th bands; a defect supercell: band 381 (index 380)
    expect(bandWindowText({ first: 3, last: 4, count: 2, lo: -3.5247, hi: 7.5649, vbm: 3 }))
      .toBe("DFT bands 4–5 (2 bands, -3.52 to 7.56 eV around E_F; last occupied band 4)");
    expect(bandWindowText({ first: 375, last: 385, count: 11, lo: -3.21, hi: 1.57, vbm: 380 }))
      .toContain("DFT bands 376–386 (11 bands, -3.21 to 1.57 eV around E_F; last occupied band 381)");
  });
});

describe("magnetic by the site moments, Stoner exchange (issue 24; SKFitter 1.1.3 decides)", () => {
  const comp = { magnetic: true, kind: "compensated" as const, min: 1.62, max: 1.67, net: 0, text: "compensated (…)" };
  const afm = { soc: false, magnetic: false, moments: [1.62, -1.67, 0, 1.67, -1.62], magnetism: comp };
  it("takes SKFitter's verdict on a compensated antiferromagnet", () => {
    expect(compensatedMagnet(afm)).toBe(true);
    expect(magneticPossible(afm)).toBe(true);
    // spin-split bands: an ordinary magnet; no verdict (an older DFT result): not compensated until the set-up check
    expect(compensatedMagnet({ magnetism: { ...comp, kind: "spin-polarised" } })).toBe(false);
    expect(compensatedMagnet({ soc: false, magnetic: false, moments: [1.6, -1.6] } as never)).toBe(false);
    expect(magneticPossible({ magnetic: false, magnetism: { ...comp, magnetic: false, kind: "non-magnetic" } })).toBe(false);
    expect(momentsText(afm, ["Ni", "Ni", "O", "Ni", "Ni"])).toBe("Ni ±1.62–1.67 μB, net 0.00");
  });
  it("works out Δ per class from the table's starts (Stoner: I × |m|)", () => {
    const rows = [{ class: 0, element: "Ni", sites: [0, 3], moment: 1.62, delta: { s: 1, d_eg: 1 } },
      { class: 1, element: "Ni", sites: [1], moment: 1.67, delta: { s: 1, d_eg: 1 } }];
    const at = exchangeAt(rows, { I_Ni_d_eg: 4.9, delta_spin_Ni_s: -0.35 });
    expect(at[0].delta.d_eg).toBeCloseTo(7.938, 3);
    expect(at[1].delta.d_eg).toBeCloseTo(8.183, 3);
    expect(at[0].delta.s).toBe(-0.35);
    expect(exchangeAt(rows, { delta_spin_orbit1_Ni_d_eg: 9 })[1].delta.d_eg).toBe(9);   // per class
  });
  it("sends Stoner orbitals only with the Stoner exchange, and only magnetic ones", () => {
    const base = { ...defaultCfgLike(), magnetic_orbitals: { Ni: ["s", "d_eg"] }, site_classes: "magnetic" as const };
    expect(cleanCfg({ ...base, exchange: "class", stoner_orbitals: { Ni: ["d_eg"] } }).stoner_orbitals).toBeUndefined();
    expect(cleanCfg({ ...base, exchange: "stoner", stoner_orbitals: { Ni: ["d_eg", "p"] } }).stoner_orbitals).toEqual({ Ni: ["d_eg"] });
    expect(cfgSignature({ ...base, exchange: "stoner", stoner_orbitals: { Ni: ["d_eg"] } }))
      .not.toBe(cfgSignature({ ...base, exchange: "stoner" }));
  });
});

function defaultCfgLike() {
  return { orbital_config: { Ni: ["s", "d_t2g", "d_eg"], O: ["p"] }, magnetic_orbitals: {} as Record<string, string[]>,
    n_bands_below: 6, n_bands_above: 5, n_neighbors: 3, symprec: 1e-3, fit_eta: true, fixed_eta: 2.5, include_soc: false,
    non_orthogonal: false, tb_nelect: null };
}

