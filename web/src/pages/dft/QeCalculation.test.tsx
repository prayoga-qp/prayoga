// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import type { DftMemory } from "../../lib/qe";
import { QeCalculation } from "./QeCalculation";
import { SLOW_TEST } from "../../testing";

const RECIPE = {
  format: "prayog-qe-recipe", version: 1, name: "Monolayer hBN",
  structure: { lattice: { ibrav: 4, a: 2.504, c: 20 }, positions: "crystal",
    atoms: [["B", 0.333333333333, 0.666666666667, 0], ["N", 0.666666666667, 0.333333333333, 0]] },
  species: { B: { mass: 10.811, pseudo: "B.pbe-n-kjpaw_psl.1.0.0.UPF" }, N: { mass: 14.007, pseudo: "N.pbe-n-kjpaw_psl.1.0.0.UPF" } },
  spin: "none", cutoffs: { ecutwfc: 60, ecutrho: 480 }, occupations: { kind: "fixed" },
  electrons: { conv_thr: 1e-10, mixing_beta: 0.3, diago_full_acc: true }, scf: { kmesh: [24, 24, 1], nbnd: 8 },
  bands: { nbnd: 12, conv_thr: 1e-13, path: { units: "crystal_b", points: [[0, 0, 0, 40, "G"], [0.333333333333, 0.333333333333, 0, 24, "K"],
    [0.5, 0, 0, 24, "M"], [0.666666666667, -0.333333333333, 0, 40, "K'"], [0, 0, 0, 1, "G"]] } },
};
const option = (file: string, element: string, recommended: boolean) => ({ file, element, source: "SSSP", ecutwfc: 40, ecutrho: 320,
  relativistic: "scalar", pseudo_type: "PAW", functional: "PBE", z_valence: 3, orbitals: "2S 2P", projections: true, recommended, notes: [] });

function server(allowed: boolean, calls: { method: string; path: string; body: any }[], libraryFiles = 6) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/dft") return json({ available: true, allowed, limits: {}, nprocs: 4, queue: { running: 1, queued: 0 }, my_jobs: [],
      library: { files: libraryFiles, elements: libraryFiles ? ["B", "C", "N"] : [], sources: libraryFiles ? ["SSSP"] : [] },
      templates: [{ id: "hbn", name: "Monolayer hBN", description: "Hexagonal boron nitride", file: "hbn.yaml" }] });
    if (path === "/dft/templates/hbn") return json({ id: "hbn", recipe: RECIPE, yaml: "name: Monolayer hBN\n" });
    if (path.startsWith("/dft/pseudos")) return json({ spin: "none", missing: [], recommended_cutoffs: { ecutwfc: 40, ecutrho: 320 },
      options: { B: [option("B.pbe-n-kjpaw_psl.1.0.0.UPF", "B", true)], N: [option("N.pbe-n-kjpaw_psl.1.0.0.UPF", "N", true)] } });
    if (path === "/dft/check") return json({ ok: true, allowed, yaml: "name: Monolayer hBN\n",
      issues: [{ level: "note", code: "structure.vacuum", where: "structure", message: "vacuum along lattice vector(s) 3" }],
      estimate: { atoms: 2, volume_A3: 108, plane_waves: 5751, fft_grid: [34, 34, 265], kpoints_scf: 576, kpoints_bands: 129, bands: 12,
        spinor: 1, spins: 1, memory_mb: 113, work: 2.8e10, kpoints_scf_irr: 61, serial_seconds: 104.9 },
      expected_outputs: ["qe_bands.xml", "qe_bands.in", "qe_scf.out", "qe_projwfc_up"],
      inputs: { "scf.in": "&CONTROL\n  calculation = 'scf'\n/\n", "qe_bands.in": "", "projwfc.in": "" } });
    if (path === "/jobs" && init?.method === "POST") return json({ id: "job1", kind: "dft.qe", status: "queued", queue: "qe",
      queue_position: 1, progress: 0, message: "", metric: null, error: "", time_limit_s: 14400, cpu_seconds: 0, created_at: "",
      started_at: null, finished_at: null, owner_id: 1, product: "dft", project_id: "p1" }, 201);
    return json({ detail: "not found" }, 404);
  });
}

function setup(allowed: boolean, libraryFiles = 6, mem: DftMemory = { seed: "hbn" }) {
  const calls: { method: string; path: string; body: any }[] = [];
  vi.stubGlobal("fetch", server(allowed, calls, libraryFiles));
  const remember = vi.fn();
  const update = vi.fn();
  const project = { id: "p1", name: "hBN", product: "dft", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;
  render(
    <MantineProvider>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <QeCalculation project={project} mem={mem} update={update} remember={remember} job={undefined} views={null} />
      </QueryClientProvider>
    </MantineProvider>,
  );
  return { calls, remember, update };
}

/** findBy / waitFor timeout for steps that wait on a mocked request (a loaded machine: the 1 s default failed). */
const SLOW = { timeout: 5000 };

async function chooseHbn() {
  await screen.findByText(/runs one calculation at a time: 1 running/, {}, SLOW);  // the status (and its recipes) has loaded
  await userEvent.click(screen.getByRole("textbox", { name: "Ready-made recipe" }));
  // Mantine's dropdown is still "hidden" for testing-library in jsdom (its transition does not run)
  await userEvent.click(await screen.findByRole("option", { name: "Monolayer hBN", hidden: true }, SLOW));
  await screen.findByTestId("qe-settings", {}, SLOW);
}

afterEach(() => vi.unstubAllGlobals());

describe("DFT module: a Quantum ESPRESSO calculation", () => {
  it("runs a ready-made recipe: settings, pseudopotential table, checks, size, then the job", SLOW_TEST, async () => {
    const { calls, remember } = setup(true);
    await chooseHbn();
    const table = await screen.findByTestId("qe-pseudos", {}, SLOW);
    expect(within(table).getAllByText("× 1", { exact: false })).toHaveLength(2);           // one B, one N
    await waitFor(() => expect(within(table).getAllByText(/SSSP · PAW · scalar-relativistic/).length).toBe(2), SLOW);
    const checks = await screen.findByTestId("qe-checks", {}, SLOW);
    await waitFor(() => expect(within(checks).getByText(/5,751 plane waves/)).toBeInTheDocument(), SLOW);
    expect(within(checks).getByText(/run time about 60 s on 4 processes/)).toBeInTheDocument();
    // when the checks last ran (they run by themselves), and the notes under a heading, by section
    await waitFor(() => expect(within(checks).getByTestId("qe-check-state")).toHaveTextContent(/Checked at/), SLOW);
    await userEvent.click(within(checks).getByText(/Notes on this recipe \(1\)/));
    const notes = await within(checks).findByTestId("qe-notes");
    expect(notes).toHaveTextContent("Structure");
    expect(notes).toHaveTextContent("vacuum along lattice vector(s) 3");
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    expect(remember.mock.calls[0][0]).toMatchObject({ qe: { template: "hbn" } });          // the recipe taken: kept at once
    await waitFor(() => expect(remember).toHaveBeenCalledTimes(2), SLOW);
    const submitted = calls.find((c) => c.path === "/jobs")!;
    expect(submitted.body).toEqual({ kind: "dft.qe", project_id: "p1", params: { template: "hbn", seed: "hbn" } });
    expect(remember.mock.calls.map((c) => c[0]).find((m) => m.job)).toMatchObject({ job: "job1", qe: { template: "hbn", changed: false } });
  });

  it("sends the changed recipe once a setting is edited", SLOW_TEST, async () => {
    const { calls } = setup(true);
    await chooseHbn();
    const ecut = screen.getByRole("textbox", { name: "ecutwfc (Ry)" });
    await userEvent.clear(ecut);
    await userEvent.type(ecut, "70");
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/check" && c.body.recipe.cutoffs.ecutwfc === 70)).toBe(true),
      { timeout: 3000 });
    await waitFor(() => expect(screen.getByTestId("qe-run")).toBeEnabled());
    await userEvent.click(screen.getByTestId("qe-run"));
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true));
    const sent = calls.find((c) => c.path === "/jobs")!.body.params;
    expect(sent.template).toBeUndefined();
    expect(sent.recipe.cutoffs.ecutwfc).toBe(70);
  });

  it("spin texture: only with spin-orbit or non-collinear spins, then in the recipe sent", SLOW_TEST, async () => {
    const { calls } = setup(true);
    await chooseHbn();
    const box = screen.getByTestId("spin-texture-switch");
    expect(box).toBeDisabled();                                                        // no spin: bands are not spinors
    await userEvent.click(screen.getByRole("textbox", { name: "Spin" }));
    await userEvent.click(await screen.findByRole("option", { name: "Spin-orbit coupling", hidden: true }));
    await waitFor(() => expect(screen.getByTestId("spin-texture-switch")).toBeEnabled());
    await userEvent.click(screen.getByTestId("spin-texture-switch"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/check" && c.body.recipe.spin === "soc"
      && c.body.recipe.spin_texture === true)).toBe(true), { timeout: 3000 });
  });

  it("says so when the server's pseudopotential library is empty", async () => {
    setup(true, 0);
    expect(await screen.findByTestId("qe-no-library")).toHaveTextContent("collect_pseudos.py");
  });

  it("has no library warning when there are files", async () => {
    setup(true);
    await screen.findByText(/runs one calculation at a time/, {}, SLOW);
    expect(screen.queryByTestId("qe-no-library")).toBeNull();
  });

  it("explains the Advanced plan and does not run on Base", async () => {
    setup(false);
    expect(await screen.findByText("Advanced plan")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Request access" })).toBeInTheDocument();
    await chooseHbn();
    await screen.findByTestId("qe-checks");
    expect(screen.getByTestId("qe-run")).toBeDisabled();
  });
});

describe("DFT module: a run from an earlier SCF (P2)", () => {
  const FROM = { job_id: "j0", seed: "first", converged: false, accuracy_Ry: 3e-6 };
  it("a relaxation left in the recipe is dropped: the run is accepted (stack, 20 Dec: a vc-relax run continued)", SLOW_TEST, async () => {
    const withRelax = { ...RECIPE, relax: { forc_conv_thr: 1e-5, cell: { cell_dofree: "2Dxy" } }, electrons: { conv_thr: 1e-12 } };
    const { calls } = setup(true, 6, { seed: "first_scf2", qe: { recipe: withRelax, template: null, changed: true, from_run: { ...FROM, mode: "continue" } } });
    await screen.findByTestId("qe-from-scf", {}, SLOW);
    expect(screen.queryByTestId("qe-from-scf-relax")).toBeNull();
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), SLOW);
    const sent = calls.find((c) => c.path === "/jobs")!.body.params;
    expect("relax" in sent.recipe).toBe(false);
    expect(sent.recipe.electrons.conv_thr).toBe(1e-12);
    expect(sent.scf).toBe("continue");
  });
  it("continues that SCF: the mode switch, its text, and from_run + scf: continue in the job", SLOW_TEST, async () => {
    const { calls, remember } = setup(true, 6, { seed: "first_scf2", qe: { recipe: RECIPE, template: null, changed: true, from_run: { ...FROM, mode: "continue" } } });
    const box = await screen.findByTestId("qe-from-scf", {}, SLOW);
    expect(box).toHaveTextContent("runs again, starting from its charge density");
    expect(screen.getByTestId("qe-from-scf-unconverged")).toHaveTextContent("this run finishes it");
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), SLOW);
    const sent = calls.find((c) => c.path === "/jobs")!.body.params;
    expect(sent).toMatchObject({ seed: "first_scf2", from_run: "j0", scf: "continue" });
    expect(sent.recipe.name).toBe(RECIPE.name);
    await waitFor(() => expect(remember.mock.calls.map((c) => c[0]).find((m) => m.job)).toMatchObject({ qe: { from_run: { mode: "continue" } } }), SLOW);
  });

  it("switching back to its density as it is: no scf field, the bands-only text", SLOW_TEST, async () => {
    const { calls, remember } = setup(true, 6, { seed: "first_bands2", qe: { recipe: RECIPE, template: null, changed: true, from_run: { ...FROM, mode: "continue" } } });
    await screen.findByTestId("qe-from-scf", {}, SLOW);
    await userEvent.click(screen.getByText("Use its density (no SCF)"));
    expect(screen.getByTestId("qe-from-scf")).toHaveTextContent("no SCF again");
    expect(screen.getByTestId("qe-from-scf-unconverged")).toHaveTextContent("did not converge");
    expect(remember).toHaveBeenLastCalledWith({ qe: expect.objectContaining({ from_run: { ...FROM, mode: "reuse" } }) });
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), SLOW);
    const sent = calls.find((c) => c.path === "/jobs")!.body.params;
    expect(sent.from_run).toBe("j0");
    expect("scf" in sent).toBe(false);
  });
});

describe("QE run summary: the moments of a DFT+U(+V) run", () => {
  it("shows the sphere moments and the moments on the Hubbard projectors, and the V check", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    const summary: any = { qe_version: "7.5", kpoints_path: 151, bands: 38, electrons: 48, lsda: true, fermi_energy_eV: 14.7,
      gap_eV: 3.71, gap_direct: false, total_magnetization: 0, absolute_magnetization: 3.54, site_moments: [1.618, -1.618, 0, 0],
      hubbard_moments: { projector: "ortho-atomic", definition: "Tr[n(up)] - Tr[n(down)] ...",
        atoms: [{ atom: 1, label: "Ni1", up: 4.968, down: 3.322, total: 8.29, moment: 1.646 },
                { atom: 2, label: "Ni2", up: 3.322, down: 4.968, total: 8.29, moment: -1.646 }] },
      hubbard_v: { pairs: 24, pw_table: 24, mismatch: [] }, seconds: 160, nprocs: 24, steps: {} };
    render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <QeSummaryCard summary={summary} files={{}} seed="nio_uv" /></QueryClientProvider></MantineProvider>);
    expect(screen.getByTestId("qe-magnetization").textContent).toContain("per site 1.62, -1.62, 0.00, 0.00 (spheres)");
    expect(screen.getByTestId("qe-hubbard-moments").textContent)
      .toBe("Moments on the Hubbard projectors (ortho-atomic): Ni1 1.65, Ni2 -1.65 μB");
    expect(screen.getByTestId("qe-hubbard-v").textContent).toContain("24 atom pairs written, the same as pw.x's table");
  });
});

describe("QE run summary: the downloads", () => {
  it("offers the run's data and its figures", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    const summary: any = { qe_version: "7.5", kpoints_path: 100, bands: 12, electrons: 8, seconds: 60, nprocs: 4, steps: {} };
    render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <QeSummaryCard summary={summary} files={{ "qe_run.zip": "z1" }} seed="si" figures="z2" /></QueryClientProvider></MantineProvider>);
    expect(screen.getByRole("button", { name: "Download data (.zip)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download figures (.zip)" })).toBeInTheDocument();
  });
});
// NumberField (21 Dec 2026): a number typed keystroke by keystroke reaches the request as typed (1e-12 stayed 0.12)
describe("DFT module: number fields", () => {
  it("SCF conv_thr typed as 1e-12 reaches the job as 1e-12", SLOW_TEST, async () => {
    const { calls } = setup(true);
    await chooseHbn();
    const field = screen.getByRole("textbox", { name: "SCF conv_thr" }) as HTMLInputElement;
    await userEvent.clear(field);
    await userEvent.type(field, "1e-12");
    expect(field.value).toBe("1e-12");
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/check" && c.body.recipe.electrons.conv_thr === 1e-12)).toBe(true), SLOW);
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), SLOW);
    expect(calls.find((c) => c.path === "/jobs")!.body.params.recipe.electrons.conv_thr).toBe(1e-12);
  });
});
