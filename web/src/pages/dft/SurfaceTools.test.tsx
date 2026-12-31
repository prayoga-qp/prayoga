// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's surfaces (D-4): the slab builder (terminations, the request it sends), a slab's summary with its
// adsorption sites and adsorbates, the references; and the results: the potential figure, the work function, the
// surface energy and the adsorption energy views.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { findCall } from "../../testing/calls";
import { vi } from "vitest";
import type { SurfaceSetup, WorkFunction } from "../../lib/qe";
import { AdsorptionView, defaultRefs, potentialFigure, SurfaceEnergyView, WorkFunctionView } from "./SurfaceResults";
import { SurfacesPanel, validSpecies } from "./SurfaceTools";

vi.mock("../../components/Plot", () => ({ Plot: () => <div data-testid="plot" />, PALETTE: ["#111", "#222", "#333"] }));
vi.mock("./StructureTools", () => ({ RecipeStructure: () => <div /> }));

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
function stub(calls: Call[], handle: (c: Call) => Response | null) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    return handle(c) ?? json({ detail: "not found" }, 404);
  }));
}
const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

const PT = { name: "Pt", structure: { lattice: { ibrav: 0, vectors: [[0, 1.96, 1.96], [1.96, 0, 1.96], [1.96, 1.96, 0]] }, positions: "crystal",
  atoms: [["Pt", 0, 0, 0]] }, species: { Pt: { pseudo: "Pt.upf" } } };
const OPTIONS = {
  miller: [1, 1, 1], miller_primitive: [1, 1, 1], area_A2: 6.67, in_plane: { a_A: 2.775, b_A: 2.775, gamma_deg: 60 }, planes_per_unit: 1,
  unit_height_A: 2.27, units: 4, bulk: "Pt", symmetric_requested: false,
  terminations: [{ index: 0, shift: 0.5, top: "Pt", bottom: "Pt", symmetric: true, stoichiometric: true, polar: null, dipole_e_per_A: null,
    atoms: 4, layers: 4, formula: "Pt4", thickness_A: 6.8 }],
};
const SLAB_INFO = { kind: "slab", label: "(111) 2x2", host: "Pt", miller: [1, 1, 1], top: "Pt", bottom: "Pt", layers: 4, atoms_total: 16,
  area_A2: 26.7, vacuum_A: 20, fixed_layers: [1, 2], dipole: { emaxpos: 0.92, eopreg: 0.05 }, adsorbates: [], supercell: [[2, 0], [0, 2]] };
const SITES = { top_layer: [13, 14, 15, 16], top_z_A: 15.5, area_A2: 26.7, top_atoms: 4, sites: [
  { id: "ontop-1", kind: "ontop", frac: [0.25, 0.25, 0.65], xy_A: [2, 1.2], height_A: 2.0, coordination: 1, neighbours: [13], nearest_A: 0,
    below_layer: null, surface_element: "Pt" },
  { id: "fcc-1", kind: "fcc", frac: [0.08, 0.08, 0.62], xy_A: [0.7, 0.4], height_A: 1.2, coordination: 3, neighbours: [13, 14, 15], nearest_A: 1.6,
    below_layer: 3, surface_element: "Pt" }] };

describe("surfaces: helpers", () => {
  it("knows the adsorbates", () => {
    expect(validSpecies("O")).toBe(true);
    expect(validSpecies("CO")).toBe(true);
    expect(validSpecies("Co")).toBe(true);
    expect(validSpecies("co")).toBe(false);
    expect(validSpecies("XYZ")).toBe(false);
  });
  it("chooses the molecule reference first, else the element", () => {
    const s: SurfaceSetup = { bulk: [], clean: [], adsorbate: [], kind: "adsorbate", needed: ["CO", "O"],
      molecules: { CO: [{ job_id: "co", name: "CO", created_at: null, atoms: 2 }] },
      elements: { O: [{ job_id: "o2", name: "O2", created_at: null, atoms: 2 }] } };
    expect(defaultRefs(s)).toEqual({ CO: "co", O: "o2" });
  });
});

describe("surfaces: the builder", () => {
  it("lists the terminations and sends the slab's settings", async () => {
    const calls: Call[] = [];
    const onChange = vi.fn();
    stub(calls, (c) => (c.path === "/dft/surfaces/options" ? json(OPTIONS)
      : c.path === "/dft/surfaces/build" ? json({ recipe: { ...PT, surface: SLAB_INFO }, notes: ["(1 1 1) slab: 4 atomic layers"], surface: SLAB_INFO })
        : null));
    wrap(<SurfacesPanel recipe={PT} onChange={onChange} projectId="p1" />);
    const terms = await screen.findByTestId("terminations", {}, { timeout: 3000 });
    expect(within(terms).getAllByRole("row")).toHaveLength(2);
    expect(screen.getByText(/2.775 × 2.775 Å/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("supercell n1"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("supercell n2"), { target: { value: "2" } });
    fireEvent.click(screen.getByTestId("build-slab"));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    const b = calls.find((c) => c.path === "/dft/surfaces/build")!.body;
    expect(b).toMatchObject({ miller: [1, 1, 1], layers: 6, vacuum: 20, termination: 0, supercell: [[2, 0], [0, 2]], fix: "bottom",
      relax: {}, dipole: null, project_id: "p1" });
    expect(await screen.findByText("(1 1 1) slab: 4 atomic layers")).toBeTruthy();
  });

  it("a slab: its sites, adsorbates and references", async () => {
    const calls: Call[] = [];
    const onChange = vi.fn();
    stub(calls, (c) => (c.path === "/dft/surfaces/sites" ? json(SITES)
      : c.path === "/dft/surfaces/adsorbate" ? json({ recipe: { ...PT }, notes: ["O@fcc"], surface: SLAB_INFO })
        : c.path === "/dft/surfaces/reference" ? json({ recipe: { ...PT }, notes: ["oriented bulk"], surface: null }) : null));
    wrap(<SurfacesPanel recipe={{ ...PT, surface: SLAB_INFO }} onChange={onChange} />);
    expect(screen.getByText(/layers 1, 2 held fixed/)).toBeTruthy();
    const sites = await screen.findByTestId("adsorption-sites", {}, { timeout: 3000 });
    expect(within(sites).getAllByRole("row")).toHaveLength(3);
    fireEvent.change(screen.getByLabelText("adsorbate at fcc-1"), { target: { value: "O" } });
    const row = within(sites).getAllByRole("row")[2];
    fireEvent.click(within(row).getByText("Add"));
    fireEvent.click(await screen.findByTestId("build-adsorbate"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/surfaces/adsorbate")).toBe(true));
    expect(calls.find((c) => c.path === "/dft/surfaces/adsorbate")!.body.adsorbates).toEqual([{ species: "O", site: "fcc-1" }]);
    fireEvent.click(screen.getByTestId("make-bulk-ref"));
    await waitFor(() => expect(calls.find((c) => c.path === "/dft/surfaces/reference")?.body.kind).toBe("bulk"));
  });

  it("an adsorbate run: the clean slab and the gas references", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => (c.path === "/dft/surfaces/reference" ? json({ recipe: { ...PT }, notes: [], surface: null }) : null));
    const info = { ...SLAB_INFO, kind: "adsorbate", adsorbate_label: "CO@ontop", coverage_ML: 0.25,
      adsorbates: [{ species: "CO", kind: "ontop", height_A: 1.85, atoms: [17, 18], xy_A: [2, 1.2] }] };
    wrap(<SurfacesPanel recipe={{ ...PT, surface: info }} onChange={vi.fn()} />);
    expect(screen.getByText(/CO at ontop/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("reference for CO"));
    await findCall(calls, { path: "/dft/surfaces/reference", body: { kind: "molecule", species: "CO" } });
    fireEvent.click(screen.getByTestId("make-clean-ref"));
    await findCall(calls, { path: "/dft/surfaces/reference", body: { kind: "clean" } });
  });
});

const WF: WorkFunction = {
  profile: { z_A: [0, 5, 10, 15, 20, 25, 30], v_eV: [0.3, 0.3, -10, -10, 0.8, 0.8, 0.3], c_A: 30, points: 300 },
  work_function: { fermi_eV: -4, vacuum_top_eV: 0.8, vacuum_bottom_eV: 0.3, work_function_eV: 4.8, work_function_top_eV: 4.8,
    work_function_bottom_eV: 4.3, step_eV: 0.5, dipole_correction: true, warnings: [],
    plateaus: { top: { level_eV: 0.8, spread_eV: 0, from_A: 18, to_A: 26 }, bottom: { level_eV: 0.3, spread_eV: 0, from_A: 1, to_A: 6 } } },
  slab_z: [0.3, 0.5], kind: "slab", surface: { kind: "slab", label: "(111) 1x1" },
};

describe("surfaces: results", () => {
  it("draws the planar average, the Fermi level and the vacuum levels", () => {
    const f = potentialFigure(WF);
    expect(f.data.map((t: any) => t.name)).toEqual(["planar average", "Fermi level", "vacuum (top)", "vacuum (bottom)"]);
    expect(f.data[2].y).toEqual([0.8, 0.8]);
    expect(f.layout.shapes[0].x0).toBeCloseTo(9);
  });

  it("shows the work functions", async () => {
    stub([], (c) => (c.path === "/dft/runs/j1/work_function" ? json(WF) : null));
    wrap(<WorkFunctionView jobId="j1" />);
    expect(await screen.findByText("top face 4.800 eV", {}, { timeout: 3000 })).toBeTruthy();
    expect(screen.getByText("bottom face 4.300 eV")).toBeTruthy();
  });

  it("the surface energy against the bulk reference", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => (c.path === "/dft/runs/s1/surface_setup" ? json({ bulk: [{ job_id: "b1", name: "bulk", created_at: null, atoms: 4 }],
      clean: [], adsorbate: [], molecules: {}, elements: {}, kind: "slab", needed: [] })
      : c.path === "/dft/surfaces/energy" ? json({ bulk_units: 6, area_A2: 7, unrelaxed_eV_A2: 0.05, unrelaxed_J_m2: 0.801, relaxation_eV: -0.05,
        relaxed_eV_A2: 0.043, relaxed_J_m2: 0.687, faces: "top relaxed", slab_job: "s1", bulk_job: "b1", label: "(111) 1x1", host: "Al", warnings: [] })
        : null));
    wrap(<SurfaceEnergyView jobId="s1" />);
    expect(await screen.findByText("0.687 J/m² (top relaxed)", {}, { timeout: 3000 })).toBeTruthy();
    expect(calls.find((c) => c.path === "/dft/surfaces/energy")!.body).toEqual({ slab_job: "s1", bulk_job: "b1" });
  });

  it("the adsorption energy with its references", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => (c.path === "/dft/runs/a1/surface_setup" ? json({ bulk: [], adsorbate: [], kind: "adsorbate", needed: ["O"],
      clean: [{ job_id: "c0", name: "slab", created_at: null, atoms: 16 }, { job_id: "c1", name: "clean ref", created_at: null, atoms: 16, reference: true }],
      molecules: {}, elements: { O: [{ job_id: "o2", name: "O reference (molecule)", created_at: null, atoms: 2 }] } })
      : c.path === "/dft/surfaces/adsorption" ? json({ adsorption_eV: -1.234, adsorbates: 1, references: { O: -4.9 }, total_eV: -1.234,
        work_function_change_eV: 0.45, job_id: "a1", clean_job: "c1", label: "O@fcc", coverage_ML: 0.25, sites: ["fcc"],
        reference_runs: [{ species: "O", job_id: "o2", name: "O reference", energy_eV: -4.9 }], warnings: [] }) : null));
    wrap(<AdsorptionView jobId="a1" />);
    expect(await screen.findByText("-1.234 eV per O@fcc", {}, { timeout: 3000 })).toBeTruthy();
    expect(screen.getByText("Δφ +0.450 eV")).toBeTruthy();
    expect(calls.find((c) => c.path === "/dft/surfaces/adsorption")!.body).toEqual({ job_id: "a1", clean_job: "c1", references: { O: "o2" } });
  });
});
