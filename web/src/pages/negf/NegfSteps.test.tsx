// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactNode } from "react";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import { defaultElectrostatics, defaultMemory, defaultWannier, gatePreset, type ModelSummary, type NegfMemory } from "../../lib/negf";
import { defaultCb, defaultSc, scPreset } from "../../lib/sc";
import { CalcStep } from "./CalcStep";
import { ContactsStep } from "./ContactsStep";
import { ModelStep, ModelSummaryTable } from "./ModelStep";
import { SLOW_TEST } from "../../testing";

vi.mock("../../components/Plot", () => ({ Plot: () => null }));          // Plotly needs a real browser (jsdom: no canvas)

const SUMMARY: ModelSummary = { hash: "h", n_sites: 2, species: ["C", "C"], formula: "C2", orbitals: [1, 1], orbitals_per_cell: 2,
  site_orbitals: [["pz"], ["pz"]], spinful: false, soc: false, magnetic: false, non_orthogonal: false, n_neighbors: 1,
  lattice: [[2.46, 0, 0], [1.23, 2.13, 0], [0, 0, 20]], lengths: [2.46, 2.46, 20], frac_coords: [], source: {}, spin_resolved_possible: false };
const FIT = { project_id: "sk1", project_name: "Graphene fit", fit_job: "fit1", kind: "skfitter.fit", seed: "graphene", rmse_meV: 12.3,
  created_at: "2026-10-01T00:00:00Z", current: true, non_orthogonal: false, info: {},
  model_params: { dft: { vasprun: "f1" }, elements: { C: {} }, cfg: {}, seed: "graphene", param_file: "pf", source_project: "sk1" } };
const job = (id: string, kind: string, extra: Record<string, unknown> = {}) => ({ id, kind, status: "queued", queue: "default", progress: 0,
  message: "", metric: null, error: "", time_limit_s: 600, cpu_seconds: 0, created_at: "", started_at: null, finished_at: null,
  owner_id: 1, product: "negf", project_id: "p1", ...extra });

function server(calls: { method: string; path: string; body: any }[]) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/negf/fits") return json([FIT]);
    if (path === "/negf/status") return json({ ok: true, kwant: "1.5.0", solver: "mumps" });
    if (path === "/negf/device") return json({ errors: [], orbitals: 48, sites_total: 64, truncated: false, positions: [[0, 0, 0]],
      species: ["C"], region: ["device"], within_limit: true, limit_orbitals: 20000, spin_resolved: false });
    if (path === "/jobs" && init?.method === "POST") return json(job("j1", body.kind), 201);
    if (path.startsWith("/jobs/")) return json(job("j1", "negf.model"));
    return json({ detail: "not found" }, 404);
  });
}

function wrap(node: ReactNode) {
  render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}
  </QueryClientProvider></MantineProvider>);
}
const project = { id: "p1", name: "Ribbon", product: "negf", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;

/** findBy / waitFor timeout for steps that wait on a mocked request (the 1 s default fails under load). */
const SLOW = { timeout: 5000 };

describe("NEGF workspace steps", () => {
  it("builds the model from the chosen SKFitter fit", SLOW_TEST, async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    wrap(<ModelStep project={project} mem={defaultMemory()} remember={remember} onNext={() => undefined} />);
    // a loaded machine (Windows, full run): wait longer than findBy's 1 s for the fits request and the button
    await userEvent.click(await screen.findByRole("button", { name: "Use this fit" }, SLOW));
    await waitFor(() => expect(remember).toHaveBeenCalled(), SLOW);
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body).toEqual({ kind: "negf.model", project_id: "p1", params: FIT.model_params });
    expect(remember.mock.calls[0][0]).toMatchObject({ model_job: "j1", source: { kind: "fit", fit_job: "fit1", seed: "graphene" } });
  });

  it("runs a transmission job with the device and the form", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: NegfMemory = { ...defaultMemory(), model_file: "mf1", summary: SUMMARY };
    wrap(<CalcStep project={project} mem={mem} update={() => undefined} remember={remember}
      limits={{ "negf.enabled": true, "negf.max_energy_points": 400, "negf.max_bias_points": 11 }} onBack={() => undefined} />);
    const run = await screen.findByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ jobs: { transmission: "j1" } }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("negf.transmission");
    expect(post.body.params).toEqual({ model_file: "mf1", spec: { transport_axis: 0, length: 6, cells: { "1": 4, "2": 1 }, lead_cells: 1,
      calculation: "transmission", name: "", energies: { min: -2, max: 2, n: 201 }, spin: "auto" } });
  });
});

describe("NEGF self-consistent run", () => {
  it("sends the gates of step 3 with an SC potential job", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: NegfMemory = { ...defaultMemory(), calc: "scf", model_file: "mf1", summary: SUMMARY,
      electrostatics: { ...defaultElectrostatics(), mu: 0.3, gates: gatePreset("back", 20) } };
    wrap(<CalcStep project={project} mem={mem} update={() => undefined} remember={remember}
      limits={{ "negf.enabled": true, "negf.max_energy_points": 400, "negf.max_bias_points": 11, "negf.scf_max_device_orbitals": 2000 }}
      onBack={() => undefined} />);
    const run = await screen.findByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ jobs: { scf: "j1" } }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("negf.scf");
    expect(post.body.params.spec.electrostatics).toMatchObject({ mu: 0.3, gates: [{ name: "back gate", voltage: 1, eps_r: 3.9 }] });
  });
});

describe("NEGF Wannier90 tab", () => {
  it("builds a model from the chosen uploads", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const files = [{ id: "h", name: "gr_hr.dat", kind: "input", status: "ready", created_at: "2026-10-04T00:00:00Z" },
      { id: "o", name: "gr.wout", kind: "input", status: "ready", created_at: "2026-10-04T00:00:00Z" }];
    const proj = { ...project, files } as unknown as ProjectDetail;
    const mem: NegfMemory = { ...defaultMemory(), wannier: { ...defaultWannier(), efermi: 1.234, seed: "gr", files: { hr: "h", wout: "o" } } };
    wrap(<ModelStep project={proj} mem={mem} remember={remember} update={() => undefined} onNext={() => undefined} />);
    await userEvent.click(screen.getByRole("tab", { name: "Wannier90 files" }));
    await userEvent.click(await screen.findByRole("button", { name: "Build the model" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body).toMatchObject({ kind: "negf.model", params: { wannier: { hr: "h", wout: "o", spin: "none", efermi: 1.234, seed: "gr" } } });
  });
});

test("a Wannier90 model with far-off centres shows its warning", () => {
  wrap(<ModelSummaryTable s={{ ...SUMMARY, kind: "wannier", reach: [4, 4, 4], n_hoppings: 133,
    warnings: ["Some Wannier centres are 2.55 Å from the nearest atom"] }} />);
  expect(screen.getByTestId("model-warning")).toHaveTextContent("2.55 Å");
  expect(screen.getByText("Wannier90")).toBeInTheDocument();
});

test("a model without warnings shows none", () => {
  wrap(<ModelSummaryTable s={SUMMARY} />);
  expect(screen.queryByTestId("model-warning")).toBeNull();
});

describe("NEGF model tools and fields (M2c)", () => {
  const LIMITS = { "negf.enabled": true, "negf.max_energy_points": 400, "negf.max_bias_points": 11, "negf.max_field_points": 21 };
  const HEX = { ...SUMMARY, two_d: true, valleys: { K: [1 / 3, 1 / 3, 0], "K'": [2 / 3, 2 / 3, 0] } };

  it("runs a gap-vs-B sweep of the model", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: NegfMemory = { ...defaultMemory(), model_file: "mf1", summary: HEX };
    wrap(<ModelStep project={project} mem={mem} remember={remember} update={() => undefined} onNext={() => undefined} limits={LIMITS} />);
    expect(screen.getByTestId("model-tools")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Find the edges" }));
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ edges_jobs: { field: "j1" } }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body).toMatchObject({ kind: "negf.band_edges", params: { model_file: "mf1", request: { analysis: "field", valleys: "auto",
      sweep: { B_min: 0, B_max: 10, n: 6, direction: "out-of-plane" } } } });
  });

  it("applies a sublattice mass to the model as built", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: NegfMemory = { ...defaultMemory(), model_file: "mf1", summary: HEX,
      modify: { zeeman: { on: false, B: [0, 0, 10], g: 2, spin: true, orbital: true }, mass: { on: true, delta: 0.2, plus: [0], minus: [1] },
        shift: { on: false, shift: 0, element: "", orbitals: "" }, scissor: { on: false, delta: 0.5, mesh: 0 } } };
    wrap(<ModelStep project={project} mem={mem} remember={remember} update={() => undefined} onNext={() => undefined} limits={LIMITS} />);
    await userEvent.click(screen.getByRole("tab", { name: "Modify model" }));
    await userEvent.click(await screen.findByRole("button", { name: "Apply changes" }));
    await waitFor(() => expect(remember).toHaveBeenCalled());
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("negf.modify");
    expect(post.body.params.modifiers).toEqual([{ kind: "onsite_shift", shift: 0.1, sites: [0], label: "sublattice mass" },
      { kind: "onsite_shift", shift: -0.1, sites: [1], label: "sublattice mass" }]);
    expect(remember.mock.calls[0][0]).toMatchObject({ modify_job: "j1", base_file: "mf1", base_summary: HEX });
  });

  it("lists a modified model's changes", () => {
    wrap(<ModelSummaryTable s={{ ...SUMMARY, modifiers: [{ kind: "scissor", delta: 0.4 }] }} />);
    expect(screen.getByTestId("model-modifiers")).toHaveTextContent("scissor +0.4 eV");
  });

  it("runs a T(B, E) map with the field sweep", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: NegfMemory = { ...defaultMemory(), calc: "field_sweep", model_file: "mf1", summary: SUMMARY };
    wrap(<CalcStep project={project} mem={mem} update={() => undefined} remember={remember} limits={LIMITS} onBack={() => undefined} />);
    expect(screen.getByTestId("fields-block")).toBeInTheDocument();
    const run = await screen.findByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ jobs: { field_sweep: "j1" } }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("negf.field_sweep");
    expect(post.body.params.spec).toMatchObject({ calculation: "field_sweep", field_sweep: { n: 11 }, field: { B: [0, 0, 0], peierls: true } });
  });
});

describe("NEGF superconducting contacts", () => {
  it("runs a conductance map with the contacts of step 4", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const sc = { ...defaultSc(["C"]), B_T: [0, 0, 1], sweep: { ...defaultSc().sweep, variable: "angle" as const, plane: "XZ" as const, min: 0, max: 90, n: 4 } };
    const mem: NegfMemory = { ...defaultMemory(), calc: "sc_map", model_file: "mf1", summary: SUMMARY, sc };
    wrap(<CalcStep project={project} mem={mem} update={() => undefined} remember={remember}
      limits={{ "negf.enabled": true, "negf.max_energy_points": 400, "negf.max_field_points": 21, "negf.sc_max_map_points": 20000 }}
      onBack={() => undefined} />);
    const run = await screen.findByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalled());
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("negf.sc_map");
    expect(post.body.params.spec.superconductivity).toMatchObject({ right: 0, B_T: [0, 0, 1], sweep: { variable: "angle", plane: "XZ", n: 4 } });
  });

  it("the Contacts & fields step blocks overlapping regions and offers tunnel spectroscopy", async () => {
    const mem: NegfMemory = { ...defaultMemory(), model_file: "mf1", summary: SUMMARY,
      sc: { ...defaultSc(["C"]), regions: [{ cells: [0, 4], contact: 0 }, { cells: [3, 6], contact: 0 }] } };
    wrap(<ContactsStep project={project} mem={mem} update={() => undefined} remember={() => undefined} limits={{}}
      onBack={() => undefined} onNext={() => undefined} />);
    expect(await screen.findByText("The regions overlap.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next: calculation" })).toBeDisabled();
    expect(screen.getByText("Tunnel spectroscopy (tier 2)")).toBeInTheDocument();
  });

  it("runs the Andreev levels of an S–N–S wire", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const sns = scPreset("sns", 6, defaultSc(["C"]));
    wrap(<CalcStep project={project} mem={{ ...defaultMemory(), calc: "sc_abs", model_file: "mf1", summary: SUMMARY, sc: sns }}
      update={() => undefined} remember={remember} limits={{ "negf.enabled": true, "negf.max_energy_points": 400 }} onBack={() => undefined} />);
    const run = await screen.findByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalled());
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("negf.sc_abs");
    expect(post.body.params.spec.superconductivity).toMatchObject({ abs: { contact: 1, n: 37 }, regions: [{ contact: 0 }, { contact: 1 }] });
    expect(post.body.params.spec.superconductivity.sweep).toBeUndefined();
  });
});

describe("NEGF continuum wire and Coulomb diamonds (SC3)", () => {
  it("builds a continuum wire model", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    wrap(<ModelStep project={project} mem={defaultMemory()} remember={remember} update={() => undefined} onNext={() => undefined} />);
    await userEvent.click(screen.getByRole("tab", { name: "Continuum wire" }));
    await userEvent.click(await screen.findByRole("button", { name: "Build the continuum model" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body).toMatchObject({ kind: "negf.model", params: { continuum: { shape: "wire", cross_section: "circle", diameter_nm: 60 } } });
  });

  it("runs Coulomb diamonds with entered levels", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const sc = { ...defaultSc(["C"]), right: "normal" as const, charging_energy_meV: 1, cb: { ...defaultCb(), levels: "manual" as const, manual_meV: [0, 0.5] } };
    wrap(<CalcStep project={project} mem={{ ...defaultMemory(), calc: "cb_map", model_file: "mf1", summary: SUMMARY, sc }}
      update={() => undefined} remember={remember} limits={{ "negf.enabled": true, "negf.max_energy_points": 400 }} onBack={() => undefined} />);
    const run = await screen.findByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalled());
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("negf.cb_map");
    expect(post.body.params.spec.superconductivity).toMatchObject({ charging_energy_meV: 1, cb: { levels: "manual", manual_meV: [0, 0.5] } });
  });

  it("runs a dense-island Coulomb map over the field at a fixed gate (SC4)", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const sc = { ...defaultSc(["C"]), left: 0 as const, right: 0 as const, charging_energy_meV: 0.6, orientation: { tilt_deg: 35, azimuth_deg: -90 },
      cb: { ...defaultCb(), island: "dense" as const, mode: "field" as const, gate_fixed_mV: 1.5 } };
    wrap(<CalcStep project={project} mem={{ ...defaultMemory(), calc: "cb_map", model_file: "mf1", summary: SUMMARY, sc }} update={() => undefined}
      remember={remember} limits={{ "negf.enabled": true, "negf.max_energy_points": 400, "negf.max_field_points": 101, "negf.sc_max_map_points": 20000 }}
      onBack={() => undefined} />);
    expect(await screen.findByTestId("sc-sweep")).toBeInTheDocument();
    expect(screen.getByLabelText("Junction G_L")).toBeInTheDocument();
    expect(screen.queryByLabelText("Γ_L")).toBeNull();
    const run = await screen.findByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalled());
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    const p = post.body.params.spec.superconductivity;
    expect(p.cb).toMatchObject({ island: "dense", mode: "field", gate_fixed_mV: 1.5 });
    expect(p.sweep.variable).toBe("B");
    expect(p.orientation).toEqual({ tilt_deg: 35, azimuth_deg: -90 });
  });
});
// NumberField (21 Dec 2026): a number typed keystroke by keystroke reaches the request as typed (1e-12 stayed 0.12)
describe("NEGF: a field sweep typed as 2.5e-1 T", () => {
  it("reaches the band-edges job as 0.25", async () => {
    const LIMITS = { "negf.enabled": true, "negf.max_energy_points": 400, "negf.max_bias_points": 11, "negf.max_field_points": 21 };
    const HEX = { ...SUMMARY, two_d: true, valleys: { K: [1 / 3, 1 / 3, 0], "K'": [2 / 3, 2 / 3, 0] } };
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    function Harness() {
      const [mem, setMem] = useState<NegfMemory>({ ...defaultMemory(), model_file: "mf1", summary: HEX });
      const merge = (m: Partial<NegfMemory>) => setMem((x) => ({ ...x, ...m }));
      return <ModelStep project={project} mem={mem} remember={merge} update={merge} onNext={() => undefined} limits={LIMITS} />;
    }
    wrap(<Harness />);
    const field = screen.getByRole("textbox", { name: "|B| from" }) as HTMLInputElement;
    await userEvent.clear(field);
    await userEvent.type(field, "2.5e-1");
    expect(field.value).toBe("2.5e-1");
    await userEvent.click(screen.getByRole("button", { name: "Find the edges" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.path === "/jobs" && c.method === "POST")!.body.params.request.sweep.B_min).toBe(0.25);
  });
});
