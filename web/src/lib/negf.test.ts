// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { vi } from "vitest";
import { calcProblems, defaultMemory, fitToNegf, calcSpec, defaultCalcForm, defaultDevice, describeRun, det3, deviceFigure, deviceSpec, IDENTITY, ivFigure,
  G0_SIEMENS, transmissionFigure, withAxis } from "./negf";

describe("NEGF device spec", () => {
  it("keeps only the transverse axes, rounds the widths and leaves out an identity supercell", () => {
    const d = { ...defaultDevice(), cells: { "0": 9, "1": 3.6, "2": 1 }, supercell: IDENTITY };
    expect(deviceSpec(d)).toEqual({ transport_axis: 0, length: 6, cells: { "1": 4, "2": 1 }, lead_cells: 1 });
    const rect = [[1, 2, 0], [1, 0, 0], [0, 0, 1]];
    expect(deviceSpec({ ...d, supercell: rect }).supercell).toEqual(rect);
    expect(det3(rect)).toBe(-2);
    expect(det3(IDENTITY)).toBe(1);
  });
  it("moves the widths when the transport direction changes", () => {
    const d = withAxis({ ...defaultDevice(), cells: { "1": 8, "2": 1 } }, 1);
    expect(d.transport_axis).toBe(1);
    expect(d.cells).toEqual({ "0": 1, "2": 1 });
  });
  it("puts only the chosen calculation's settings in the spec", () => {
    const f = { ...defaultCalcForm(), name: "  zz 8 " };
    const t = calcSpec(defaultDevice(), "transmission", f);
    expect(t).toMatchObject({ calculation: "transmission", name: "zz 8", energies: { n: 201 }, spin: "auto" });
    expect(t.iv).toBeUndefined();
    const iv = calcSpec(defaultDevice(), "iv", f);
    expect(iv.iv).toEqual(f.iv);
    expect(iv.energies).toBeUndefined();
    expect(calcSpec(defaultDevice(), "ldos", f).ldos).toEqual({ energy: 0 });
  });
  it("finds form problems before the server does", () => {
    const f = defaultCalcForm();
    expect(calcProblems("transmission", f)).toEqual([]);
    expect(calcProblems("transmission", { ...f, energies: { min: 1, max: 1, n: 1 } })).toHaveLength(2);
    expect(calcProblems("iv", { ...f, iv: { ...f.iv, dE: 0, temperature_K: -1 } })).toHaveLength(2);
  });
  it("describes runs for the list", () => {
    expect(describeRun({ spec: { calculation: "transmission", name: "zz", length: 6, energies: { min: -1, max: 1, n: 51 } } }))
      .toBe("zz · T(E) -1…1 eV (51 points), L=6");
    expect(describeRun({ spec: { calculation: "iv", length: 4, iv: { mode: "linear", bias_min: -0.2, bias_max: 0.2, n: 5 } } }))
      .toContain("I–V linear");
  });
});

describe("NEGF figures", () => {
  it("draws a flat device in 2D and a bulk one in 3D, coloured by region", () => {
    const flat = deviceFigure({ errors: [], positions: [[0, 0, 0], [1.4, 0, 0], [2.8, 1, 0]], region: ["left lead", "device", "right lead"], species: ["C", "C", "C"] });
    expect((flat.data as any[]).map((t) => [t.type, t.x.length])).toEqual([["scatter", 1], ["scatter", 1], ["scatter", 1]]);
    const bulk = deviceFigure({ errors: [], positions: [[0, 0, 0], [1, 1, 1]], region: ["device", "device"], species: ["Si", "Si"] });
    expect((bulk.data as any[])[1].type).toBe("scatter3d");
    expect((bulk.data as any[])[1].z).toEqual([0, 1]);
  });
  it("adds spin channels to T(E) and plots I in µA, G in 2e²/h", () => {
    expect(transmissionFigure({ E: [0], T: [1], channels: [1] }).data).toHaveLength(2);
    expect(transmissionFigure({ E: [0], T: [1], channels: [1], T_up: [0.5], T_down: [0.5] }).data).toHaveLength(4);
    const f = ivFigure({ V: [0, 0.1], I: [0, 1e-6], G: [G0_SIEMENS, G0_SIEMENS], mode: "rigid" });
    expect((f.data[0] as any).y[1]).toBeCloseTo(1);
    expect((f.data[1] as any).y).toEqual([1, 1]);
  });
});

import { defaultElectrostatics, electrostaticsFigure, esProblems, esSpec, gatePreset, siteMapFigure, defaultScfIv } from "./negf";

describe("NEGF self-consistent settings", () => {
  it("writes gates for the server, leaving out empty extents and a vacuum gap", () => {
    const es = { ...defaultElectrostatics(), gates: [...gatePreset("back", 30), ...gatePreset("split", 30)] };
    const g = esSpec(es).gates as any[];
    expect(g[0]).toEqual({ name: "back gate", side: "below", distance: 10, thickness: 2, voltage: 1, eps_r: 3.9 });
    expect(g[1].x).toEqual([10, 20]);
    expect(g[1].eps_r).toBeUndefined();
    expect(esProblems(es)).toEqual([]);
    expect(esProblems({ ...es, grid: 9, gates: [{ ...es.gates[0], distance: 0 }] })).toHaveLength(2);
  });
  it("puts the electrostatics only into self-consistent specs", () => {
    const f = defaultCalcForm();
    const es = { ...defaultElectrostatics(), mu: 0.3 };
    expect(calcSpec(defaultDevice(), "transmission", f, es).electrostatics).toBeUndefined();
    const sc = calcSpec(defaultDevice(), "scf", f, es);
    expect(sc).toMatchObject({ calculation: "scf", energies: f.energies, electrostatics: { mu: 0.3, gates: [] } });
    expect(calcSpec(defaultDevice(), "scf_iv", f, es).iv).toEqual(defaultScfIv());
    expect(describeRun({ spec: sc })).toContain("self-consistent, μ 0.3 eV");
  });
  it("draws gates and dielectrics as boxes around the atoms", () => {
    const g = { errors: [], frame_positions: [[0, 0, 0], [5, 2, 0]], region: ["device", "device"],
      electrostatics: { errors: [], gates: [{ name: "back", voltage: 1, box: { z: [-12, -10] } }],
        dielectrics: [{ box: { z: [-10, -0.5] }, eps_r: 3.9 }], x_ends: [-1, 6], grid_bounds: [[-1, 6], [-8, 10], [-13, 8]] } };
    const side = electrostaticsFigure(g, "side");
    const shapes = side.layout.shapes as any[];
    expect(shapes.filter((s) => s.type === "rect").map((s) => [s.x0, s.x1, s.y0, s.y1])).toEqual([[-1, 6, -10, -0.5], [-1, 6, -12, -10]]);
    expect((side.layout.annotations as any[])[0].text).toBe("back: 1 V");
    const m = siteMapFigure([[0, 0, 0], [1, 3, 0]], [-0.2, 0.1], "U", "eV");
    expect((m.data[0] as any).marker.cmin).toBe(-0.2);
    expect((m.data[0] as any).y).toEqual([0, 3]);
  });
});

import { defaultHubbard, scfTransmissionFigure } from "./negf";

describe("NEGF magnetism (Hubbard U)", () => {
  it("sends Hubbard U only when switched on, and Poisson off only when unticked", () => {
    const es = defaultElectrostatics();
    expect(esSpec(es).hubbard).toBeUndefined();
    expect(esSpec(es).poisson).toBeUndefined();
    const hub = { ...defaultHubbard(["C", "C"]), enabled: true };
    expect(hub.U).toEqual({ C: 2.7 });
    const spec = esSpec({ ...es, poisson: false, hubbard: hub });
    expect(spec).toMatchObject({ poisson: false, hubbard: { U: { C: 2.7 }, seed: "auto", lead_magnetism: true } });
    expect(esProblems({ ...es, hubbard: { ...hub, U: { C: 0 } } })).toEqual(["Give a Hubbard U above 0 for at least one element."]);
    expect(describeRun({ spec: { calculation: "scf", length: 4, electrostatics: { mu: 0, hubbard: { U: { C: 2.7 } } } } })).toContain("U C 2.7 eV");
  });
  it("adds the spin channels to T(E)", () => {
    const f = scfTransmissionFigure({ E: [0, 1], T: [0, 1], T_flat: [1, 1], T_up: [0, 1], T_down: [0, 1] });
    expect((f.data as any[]).map((d) => d.name)).toEqual(["flat band", "self-consistent (spin average)", "spin up", "spin down"]);
  });
});

import { defaultWannier, guessWannierFiles, wannierParams, wannierProblems, wannierRoles } from "./negf";

describe("NEGF Wannier90 models", () => {
  const f = (id: string, name: string, created = "2026-10-04T00:00:00Z") => ({ id, name, created_at: created });
  it("asks for the files of each spin variant", () => {
    const w = defaultWannier();
    expect(wannierRoles(w).filter((r) => r.required).map((r) => r.role)).toEqual(["hr", "wout"]);
    expect(wannierRoles({ ...w, spin: "collinear", geometry: "win" }).filter((r) => r.required).map((r) => r.role))
      .toEqual(["hr", "hr_dn", "win", "centres"]);
    expect(wannierProblems(w)).toEqual(["Choose seedname_hr.dat.", "Choose seedname.wout (lattice, atoms, centres).",
      "Give the Fermi energy of the DFT run (eV)."]);
  });
  it("guesses uploads by name, spin down by its tag", () => {
    const files = [f("a", "fe_up_hr.dat"), f("b", "fe_dn_hr.dat"), f("c", "fe_up.wout"), f("d", "notes.txt")];
    expect(guessWannierFiles({ ...defaultWannier(), spin: "collinear" }, files)).toEqual({ hr: "a", hr_dn: "b", wout: "c" });
    expect(guessWannierFiles(defaultWannier(), [f("x", "gr_hr.dat"), f("y", "gr.wout")])).toEqual({ hr: "x", wout: "y" });
  });
  it("sends only the files the variant uses", () => {
    const w = { ...defaultWannier(), files: { hr: "a", hr_dn: "b", wout: "c" }, efermi: 1.2, seed: " gr " };
    expect(wannierParams(w)).toEqual({ hr: "a", wout: "c", spin: "none", spinor_order: "auto", efermi: 1.2, hop_cutoff: 0.001,
      max_range: null, seed: "gr" });
    expect(wannierProblems(w)).toEqual([]);
  });
});

describe("Use in NEGF Transport", () => {
  afterEach(() => vi.unstubAllGlobals());
  const FIT = { project_id: "sk1", project_name: "Diamond fit", fit_job: "fit1", kind: "skfitter.fit", seed: "diamond",
    rmse_meV: 40, created_at: "", current: true, non_orthogonal: false, info: {}, model_params: { seed: "diamond", param_file: "pf" } };
  function serve(calls: { method: string; path: string; body: any }[]) {
    return vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ method, path, body });
      const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { "Content-Type": "application/json" } });
      if (path === "/negf/fits") return json([FIT]);
      if (path === "/projects" && method === "POST") return json({ id: "n1", name: body.name, product: "negf" }, 201);
      if (path === "/jobs" && method === "POST") return json({ id: "m1", kind: body.kind, status: "queued" }, 201);
      if (path === "/projects/n1" && method === "PATCH") return json({ id: "n1" });
      return json({ detail: "not found" }, 404);
    });
  }

  it("makes an NEGF project that builds the model from the fit", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", serve(calls));
    const p = await fitToNegf("fit1", "Diamond fit");
    expect(p.id).toBe("n1");
    const proj = calls.find((c) => c.path === "/projects" && c.method === "POST")!;
    expect(proj.body).toEqual({ product: "negf", name: "Diamond fit - transport" });
    const job = calls.find((c) => c.path === "/jobs")!;
    expect(job.body).toEqual({ kind: "negf.model", project_id: "n1", params: FIT.model_params });
    const mem = calls.find((c) => c.method === "PATCH")!.body.settings.negf;
    expect(mem.model_job).toBe("m1");
    expect(mem.source).toEqual({ kind: "fit", fit_job: "fit1", project_name: "Diamond fit", seed: "diamond" });
    expect(mem.device).toEqual(defaultDevice());
  });

  it("refuses a fit that is not listed, before making a project", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", serve(calls));
    await expect(fitToNegf("other", "X")).rejects.toThrow("not among your saved fits");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});

describe("the job spec of an illustrative project's settings", () => {
  // the same case as server/tests/test_negf_examples.py::test_settings_make_the_web_spec (prayoga_server.examples.negf_spec)
  it("matches the server's port of calcSpec", () => {
    const m = defaultMemory();
    const es = { ...defaultElectrostatics(), mu: 0.3,
      gates: [{ name: "g", side: "below" as const, distance: 10, thickness: 2, voltage: 1, eps_r: 3.9, x: [8, 16], y: null }],
      hubbard: { enabled: true, U: { C: 2.7 }, seed: "auto" as const, lead_magnetism: true } };
    const spec = calcSpec({ ...m.device, cells: { "1": 6, "2": 1 } }, "scf", m.form, es);
    expect(spec).toEqual({ transport_axis: 0, length: 6, cells: { "1": 6, "2": 1 }, lead_cells: 1, calculation: "scf",
      name: "", energies: { min: -2, max: 2, n: 201 },
      electrostatics: { temperature_K: 300, mu: 0.3, eps_r: 1, grid: 1, vacuum: 8, doping: 0, tol_meV: 1, max_iter: 60, mixing: 0.3,
        dE: 0.002, hubbard: { U: { C: 2.7 }, seed: "auto", lead_magnetism: true },
        gates: [{ name: "g", side: "below", distance: 10, thickness: 2, voltage: 1, eps_r: 3.9, x: [8, 16] }] } });
  });
});
