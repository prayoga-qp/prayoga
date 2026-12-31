// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { calcSpec, defaultCalcForm, defaultDevice, describeRun } from "./negf";
import { axesRotation, bSpherical, contactMatrix, defaultCb, defaultContact, defaultSc, gSpec, responsePrincipal, scPreset, scProblems, scSpec, toSpherical } from "./sc";

describe("superconducting contacts: angles", () => {
  it("follows the measurements' convention (φ from Z, θ from X towards Y)", () => {
    expect(bSpherical(0.9, 0, 0)).toEqual([0, 0, 0.9]);
    expect(bSpherical(0.9, 0, 90)).toEqual([0.9, 0, 0]);
    expect(bSpherical(0.9, 90, 90)).toEqual([0, 0.9, 0]);
    const s = toSpherical(bSpherical(2, 30, 60));
    expect(s.mag).toBeCloseTo(2, 10);
    expect(s.theta).toBeCloseTo(30, 6);
    expect(s.phi).toBeCloseTo(60, 6);
  });
});

describe("superconducting contacts: the spec", () => {
  it("sends the contacts, leads, g-tensor and the sweep of a map", () => {
    const sc = { ...defaultSc(["Te"]), g_mode: "diagonal" as const, g_diag: [10, 10, 20], B_T: [0, 0, 2], temperature_K: 0.05,
      charging_energy_meV: 0.4 };
    const spec = calcSpec(defaultDevice(), "sc_map", { ...defaultCalcForm(), name: "Te" }, undefined, sc);
    const p = spec.superconductivity as Record<string, any>;
    expect(spec.calculation).toBe("sc_map");
    expect(spec.field).toBeUndefined();
    expect(p.g).toEqual([[10, 0, 0], [0, 10, 0], [0, 0, 20]]);
    expect(p).toMatchObject({ left: "normal", right: 0, B_T: [0, 0, 2], temperature_K: 0.05, charging_energy_meV: 0.4,
      sweep: { variable: "B", direction: "z" } });
    expect(scSpec(sc, "sc_conductance").sweep).toBeUndefined();
    expect(describeRun({ spec })).toContain("G(V, B)");
  });

  it("g per element", () => {
    const sc = { ...defaultSc(["Te", "Pd"]), g_mode: "element" as const, g_element: { Te: [1, 2, 3], Pd: [2, 2, 2] } };
    expect(gSpec(sc)).toEqual({ Te: [[1, 0, 0], [0, 2, 0], [0, 0, 3]], Pd: [[2, 0, 0], [0, 2, 0], [0, 0, 2]] });
  });

  it("lists the problems and the presets make valid set-ups", () => {
    const sc = defaultSc();
    expect(scProblems({ ...sc, right: "normal" }, 6).join(" ")).toContain("Nothing is superconducting");
    expect(scProblems({ ...sc, regions: [{ cells: [0, 4], contact: 0 }, { cells: [3, 6], contact: 0 }] }, 6)).toContain("The regions overlap.");
    for (const k of ["ns", "nsn", "wire", "te"] as const) expect(scProblems(scPreset(k, 10, sc), 10, "sc_map")).toEqual([]);
    expect(scProblems(scPreset("sns", 10, sc), 10, "sc_abs")).toEqual([]);
    expect(scProblems({ ...sc, left: 0 }, 6, "sc_conductance").join(" ")).toContain("tunnel method");
    expect(scProblems({ ...sc, left: 0, method: "tunnel" }, 6, "sc_conductance")).toEqual([]);
    expect(scPreset("nsn", 9, sc).regions).toEqual([{ cells: [3, 6], contact: 0 }]);
  });
});

describe("superconducting contacts: SC2 specs", () => {
  it("sends the tunnel settings, the Andreev-level settings and the LDOS energy", () => {
    const te = scPreset("te", 8, defaultSc(["Te"]));
    const p = scSpec(te, "sc_map") as Record<string, any>;
    expect(p).toMatchObject({ method: "tunnel", left: 1, right: 1, tunnel: { probe_contact: 0, wire: "bdg", G_N: 0.25 },
      contacts: [{ delta_meV: 0.3, Bc_T: [0.9, 0.9, 1.4], Tc_K: 4.5 }, { delta_meV: 0.3 }] });
    const a = scSpec({ ...scPreset("sns", 8, defaultSc()), abs: { contact: 1, phase_min_deg: 0, phase_max_deg: 360, n: 9, levels: 4, map: true } }, "sc_abs") as Record<string, any>;
    expect(a.abs.n).toBe(9);
    expect(a.sweep).toBeDefined();
    expect((scSpec({ ...defaultSc(), ldos: { energy_meV: 0.01 } }, "sc_ldos") as any).ldos).toEqual({ energy_meV: 0.01 });
  });
});

describe("Coulomb diamonds settings", () => {
  it("send the rate-equation settings and need a charging energy", () => {
    const sc = { ...defaultSc(), charging_energy_meV: 1.2, cb: { ...defaultCb(), levels: "manual" as const, manual_meV: [0, 0.4] } };
    const p = scSpec(sc, "cb_map") as Record<string, any>;
    expect(p.cb).toMatchObject({ levels: "manual", manual_meV: [0, 0.4], lever_arm: 0.1 });
    expect(p.charging_energy_meV).toBe(1.2);
    expect(scProblems({ ...sc, charging_energy_meV: 0 }, 6, "cb_map").join(" ")).toContain("charging energy");
    expect(scProblems({ ...sc, right: "normal" }, 6, "cb_map")).toEqual([]);
  });
});

describe("phase SC4: gap law, wire orientation, charging-island maps", () => {
  it("sends the law, the orientation and, over the field, the sweep", () => {
    const f = { ...defaultSc(), contacts: [{ ...defaultContact(), law: "pair_breaking" as const }], orientation: { tilt_deg: 35, azimuth_deg: -90 },
      charging_energy_meV: 0.6, sweep: { ...defaultSc().sweep, variable: "angle" as const, plane: "YZ" as const },
      cb: { ...defaultCb(), island: "dense" as const, mode: "field" as const, gate_fixed_mV: 1.5 } };
    const p = scSpec(f, "cb_map") as Record<string, any>;
    expect(p.contacts[0].law).toBe("pair_breaking");
    expect(p.orientation).toEqual({ tilt_deg: 35, azimuth_deg: -90 });
    expect(p.sweep.variable).toBe("angle");
    expect(p.cb).toMatchObject({ island: "dense", mode: "field", gate_fixed_mV: 1.5 });
    expect(scSpec({ ...f, cb: { ...f.cb, mode: "gate" } }, "cb_map").sweep).toBeUndefined();
    const old = { ...defaultSc(), contacts: [{ name: "Pd", delta_meV: 0.3, phase_deg: 0, Tc_K: null, Bc_T: null, mu_meV: 0 }] };
    expect((scSpec(old, "sc_map") as any).contacts[0].law).toBe("gl");                     // settings saved before SC4
    expect((scSpec(old, "sc_map") as any).orientation).toEqual({ tilt_deg: 0, azimuth_deg: 0 });
  });

  it("checks the island and the field sweep", () => {
    const f = { ...defaultSc(), charging_energy_meV: 0.6, cb: { ...defaultCb(), island: "dense" as const, G_L: 0, mode: "field" as const },
      sweep: { ...defaultSc().sweep, variable: "gate" as const } };
    const p = scProblems(f, 10, "cb_map").join(" ");
    expect(p).toContain("junction conductances");
    expect(p).toContain("sweeps |B| or the field angle");
    expect(scProblems({ ...f, orientation: { tilt_deg: 200, azimuth_deg: 0 } }, 10, "cb_map").join(" ")).toContain("tilt");
  });
});

describe("phase SC4: field response of a contact", () => {
  const M1 = [[1.10803324, 0.02930492, 0.1614631], [0.02930492, 1.18147448, 0.09555335], [0.1614631, 0.09555335, 0.59171598]];
  it("builds M from rotated axes and recovers the principal form", () => {
    const c = { ...defaultContact(), Bc_T: [0.8, 1.0, 1.5], field_axes: "rotated" as const, axes_deg: { tilt_deg: 17, azimuth_deg: -150, roll_deg: 40 } };
    const M = contactMatrix(c)!;
    const pr = responsePrincipal(M);
    expect([...pr.Bc_T].sort()).toEqual([0.8, 1.0, 1.5].map((x) => expect.closeTo(x, 9)));
    expect(pr.tilt_deg).toBeCloseTo(17, 6);
    expect(pr.azimuth_deg).toBeCloseTo(-150, 6);
    const R = axesRotation(17, -150, 40);
    expect(R[2][2]).toBeCloseTo(Math.cos((17 * Math.PI) / 180), 12);
  });
  it("reads the Te fit as a 17° tilt and sends each mode's keys", () => {
    const pr = responsePrincipal(M1);
    expect(pr.tilt_deg).toBeCloseTo(17, 0);
    expect(pr.Bc_T[2]).toBeCloseTo(1.368, 2);
    const base = defaultSc();
    const sent = (c: object) => (scSpec({ ...base, contacts: [{ ...defaultContact(), ...c }] }, "sc_map") as any).contacts[0];
    expect(sent({}).axes_deg).toBeNull();
    expect(sent({ field_axes: "matrix", response_T2: M1 }).response_T2).toEqual(M1);
    expect(sent({ field_axes: "rotated", Bc_T: [1, 1, 2], axes_deg: { tilt_deg: 17, azimuth_deg: 0, roll_deg: 0 } }).axes_deg.tilt_deg).toBe(17);
    const bad = (c: object) => scProblems({ ...base, contacts: [{ ...defaultContact(), ...c }] }, 10).join(" ");
    expect(bad({ field_axes: "matrix", response_T2: [[1, 0.5, 0], [0, 1, 0], [0, 0, 1]] })).toMatch(/symmetric/);
    expect(bad({ field_axes: "matrix", response_T2: [[1, 0, 0], [0, -1, 0], [0, 0, 1]] })).toMatch(/positive semi-definite/);
    expect(bad({ field_axes: "rotated", Bc_T: null })).toMatch(/need the critical fields/);
    expect(bad({ field_axes: "matrix", response_T2: M1 })).not.toMatch(/Contact 1/);
  });
});

describe("phase SC5: bias split and field-dependent gate charge", () => {
  it("sends eta and Q and checks them", () => {
    const Q = [[-0.1, 0.02, 0], [0.02, 0, 0], [0, 0, 0.03]];
    const f = { ...defaultSc(), charging_energy_meV: 0.6, cb: { ...defaultCb(), island: "dense" as const, eta: 0.41, gate_Q_per_T2: Q } };
    const p = scSpec(f, "cb_map") as Record<string, any>;
    expect(p.cb).toMatchObject({ eta: 0.41, gate_Q_per_T2: Q });
    expect(defaultCb()).toMatchObject({ eta: 0.5, gate_Q_per_T2: null });
    expect(scProblems(f, 10, "cb_map")).toEqual([]);
    expect(scProblems({ ...f, cb: { ...f.cb, eta: 1 } }, 10, "cb_map").join(" ")).toContain("bias split");
    expect(scProblems({ ...f, cb: { ...f.cb, gate_Q_per_T2: [[0, 1, 0], [0, 0, 0], [0, 0, 0]] } }, 10, "cb_map").join(" ")).toContain("symmetric");
  });
});
