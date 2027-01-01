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

interface Extra { status?: object; check?: (body: any) => object | null }

function server(allowed: boolean, calls: { method: string; path: string; body: any }[], libraryFiles = 6, extra: Extra = {}) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/dft") return json({ ...extra.status, available: true, allowed, limits: {}, nprocs: 4, queue: { running: 1, queued: 0 }, my_jobs: [],
      library: { files: libraryFiles, elements: libraryFiles ? ["B", "C", "N"] : [], sources: libraryFiles ? ["SSSP"] : [] },
      templates: [{ id: "hbn", name: "Monolayer hBN", description: "Hexagonal boron nitride", file: "hbn.yaml" }] });
    if (path === "/dft/templates/hbn") return json({ id: "hbn", recipe: RECIPE, yaml: "name: Monolayer hBN\n" });
    if (path.startsWith("/dft/pseudos")) return json({ spin: "none", missing: [], recommended_cutoffs: { ecutwfc: 40, ecutrho: 320 },
      options: { B: [option("B.pbe-n-kjpaw_psl.1.0.0.UPF", "B", true)], N: [option("N.pbe-n-kjpaw_psl.1.0.0.UPF", "N", true)] } });
    const over = path === "/dft/check" && extra.check ? extra.check(body) : null;
    if (over) return json(over);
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

function setup(allowed: boolean, libraryFiles = 6, mem: DftMemory = { seed: "hbn" }, extra: Extra = {}) {
  const calls: { method: string; path: string; body: any }[] = [];
  vi.stubGlobal("fetch", server(allowed, calls, libraryFiles, extra));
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

// the Run section's Queue (1.0.1): Automatic / Main / Small for a plan with dft.queue_choice
describe("DFT module: choosing the queue", () => {
  const QUEUES = { queue_choice: true, queues: { main: { running: 1, queued: 2 }, small: { running: 0, queued: 1 } } };

  it("a plan without the limit: no Queue control, and the job sends no choice", SLOW_TEST, async () => {
    const { calls } = setup(true, 6, { seed: "hbn" }, { status: { queue_choice: false, queues: QUEUES.queues } });
    await chooseHbn();
    expect(screen.queryByTestId("qe-queue-choice")).toBeNull();
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.find((c) => c.path === "/jobs")).toBeTruthy(), SLOW);
    expect(calls.find((c) => c.path === "/jobs")!.body.params).not.toHaveProperty("queue");
    expect(calls.filter((c) => c.path === "/dft/check").every((c) => !("queue" in c.body))).toBe(true);
  });

  it("with it: each queue's load, Small checked and sent; Automatic sends nothing", SLOW_TEST, async () => {
    const { calls } = setup(true, 6, { seed: "hbn" }, { status: QUEUES });
    await chooseHbn();
    const box = await screen.findByTestId("qe-queue-choice", {}, SLOW);
    expect(within(box).getByTestId("qe-queue-loads").textContent).toBe("Main: 1 running, 2 waiting · Small: 0 running, 1 waiting");
    await userEvent.click(within(box).getByText("Small"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/check" && c.body.queue === "small")).toBe(true), SLOW);
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.find((c) => c.path === "/jobs")).toBeTruthy(), SLOW);
    expect(calls.find((c) => c.path === "/jobs")!.body.params).toEqual({ template: "hbn", seed: "hbn", queue: "small" });
  });

  it("Small refused on memory: the Check's error, and Run off", SLOW_TEST, async () => {
    const reason = "the small queue cannot take this run: it needs about 7.2 GB (with a margin of 1.2), more than the small "
      + "queue's 6.0 GB (QE_SMALL_MEMORY). Choose Main or Automatic.";
    setup(true, 6, { seed: "hbn" }, { status: QUEUES, check: (b) => b.queue === "small" ? { ok: false, allowed: true, yaml: "",
      issues: [{ level: "error", code: "queue.small_memory", where: "queue", message: reason }], estimate: null,
      expected_outputs: null, inputs: null } : null });
    await chooseHbn();
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(within(await screen.findByTestId("qe-queue-choice", {}, SLOW)).getByText("Small"));
    const checks = screen.getByTestId("qe-checks");
    await waitFor(() => expect(within(checks).getByText(/QE_SMALL_MEMORY/)).toBeInTheDocument(), SLOW);
    expect(screen.getByTestId("qe-run")).toBeDisabled();
  });

  it("the run card says the queue used and whether it was chosen", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    const base: any = { qe_version: "7.5", kpoints_path: 100, bands: 12, electrons: 8, seconds: 60, nprocs: 4, steps: {} };
    const { unmount } = render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <QeSummaryCard summary={{ ...base, queue: { queue: "qe-small", label: "small queue", chosen: true } }} files={{}} seed="si" />
    </QueryClientProvider></MantineProvider>);
    expect(screen.getByTestId("qe-queue").textContent).toBe("Queue: small queue (chosen)");
    unmount();
    render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <QeSummaryCard summary={{ ...base, queue: { queue: "qe", label: "main queue", chosen: false } }} files={{}} seed="si" />
    </QueryClientProvider></MantineProvider>);
    expect(screen.getByTestId("qe-queue").textContent).toBe("Queue: main queue (automatic)");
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
    await userEvent.click(await screen.findByRole("tab", { name: "SCF" }, SLOW));          // the SCF tab (1.0.1)
    const field = screen.getByRole("textbox", { name: /^conv_thr/ }) as HTMLInputElement;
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

describe("QE run summary: the SCF convergence ladder", () => {
  it("shows the accepted level against the target and the energy as mean ± std with its spread", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    const summary: any = { qe_version: "7.5", kpoints_path: 100, bands: 40, electrons: 30, seconds: 3600, nprocs: 8, steps: {},
      scf_convergence: { target_Ry: 1e-9, accepted_Ry: 1e-6, median_Ry: 2.0e-7, median_iterations: 40, iterations: 58, stopped: "stall",
        energy_eV: -8331.4205, spread_meV: 0.217, mean_eV: -8331.42039, std_meV: 0.0884, tail_iterations: 40 } };
    render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <QeSummaryCard summary={summary} files={{}} seed="toy" /></QueryClientProvider></MantineProvider>);
    const t = screen.getByTestId("qe-scf-ladder").textContent ?? "";
    expect(t).toContain("SCF accepted at 1.00e-6 Ry (target 1.00e-9 Ry): stalled after 58 iterations, median accuracy of the last 40 2.00e-7 Ry");
    expect(screen.getByTestId("qe-scf-energy").textContent)
      .toBe("Energy -8331.420390 eV ± 0.088 meV (mean ± std over 40 iterations) · spread 0.217 meV over the last 20");
  });
  it("says nothing more for an SCF that converged by itself", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    const summary: any = { qe_version: "7.5", seconds: 60, nprocs: 4, steps: {},
      scf_convergence: { target_Ry: 1e-9, accepted_Ry: 1e-9, iterations: 24, stopped: "converged" } };
    render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <QeSummaryCard summary={summary} files={{}} seed="si" /></QueryClientProvider></MantineProvider>);
    expect(screen.queryByTestId("qe-scf-ladder")).toBeNull();
  });
});

describe("DFT module: a recipe pasted while continuing an SCF (L5 02, 27 Dec)", () => {
  const FROM = { job_id: "j0", seed: "first", converged: false, accuracy_Ry: 1e-6 };
  /** The page with "From this SCF -> Continue its SCF", a server whose /dft/parse returns ``pasted`` and whose check
   * says the recipe matches run j0 only while its structure is hBN's. */
  function continuing(pasted: typeof RECIPE) {
    const calls: { method: string; path: string; body: any }[] = [];
    const base = server(true, calls);
    const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { "Content-Type": "application/json" } });
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      if (path === "/dft/parse") {
        calls.push({ method: "POST", path, body });
        return json({ recipe: pasted, yaml: "pasted\n" });
      }
      if (path === "/dft/check" && body?.from_run) {
        const r = await (await base(url, init)).json();
        calls.pop();
        calls.push({ method: "POST", path, body });
        const same = JSON.stringify(body.recipe.structure) === JSON.stringify(RECIPE.structure);
        return json({ ...r, scf_from: same ? { ok: true, job_id: body.from_run, mode: body.scf }
          : { ok: false, job_id: body.from_run, mode: body.scf, message: "This recipe's SCF differs from run j0 (structure.atoms[1])" } });
      }
      return base(url, init);
    }));
    const project = { id: "p1", name: "hBN", product: "dft", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;
    render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <QeCalculation project={project} mem={{ seed: "first_2", qe: { recipe: RECIPE, template: null, changed: true,
        from_run: { ...FROM, mode: "continue" } } }} update={vi.fn()} remember={vi.fn()} job={undefined} views={null} />
    </QueryClientProvider></MantineProvider>);
    return calls;
  }
  async function paste(text: string, calls: { path: string }[]) {
    await screen.findByTestId("qe-from-scf", {}, SLOW);
    await userEvent.click(screen.getByRole("tab", { name: "Recipe (YAML)" }));
    const area = screen.getByRole("textbox", { name: "Recipe (YAML)" });
    await userEvent.clear(area);
    await userEvent.click(area);
    await userEvent.paste(text);
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/parse")).toBe(true), SLOW);
  }

  it("a settings-only change keeps continuing: the check is asked with from_run, the job continues run j0", SLOW_TEST, async () => {
    const calls = continuing({ ...RECIPE, electrons: { ...RECIPE.electrons, mixing_beta: 0.1 } });
    await paste("electrons: {mixing_beta: 0.1}\n", calls);
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/check" && c.body.recipe.electrons.mixing_beta === 0.1
      && c.body.from_run === "j0" && c.body.scf === "continue")).toBe(true), SLOW);
    expect(screen.getByTestId("qe-from-scf")).toHaveTextContent("runs again, starting from its charge density");
    expect(screen.queryByTestId("qe-from-scf-off")).toBeNull();
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), SLOW);
    const sent = calls.find((c) => c.path === "/jobs")!.body.params;
    expect(sent).toMatchObject({ from_run: "j0", scf: "continue" });
    expect(sent.recipe.electrons.mixing_beta).toBe(0.1);
  });

  it("a change in the SCF tab keeps continuing (settings only)", SLOW_TEST, async () => {
    const calls = continuing(RECIPE);
    await screen.findByTestId("qe-from-scf", {}, SLOW);
    await userEvent.click(screen.getByRole("tab", { name: "SCF" }));
    await userEvent.click(screen.getByTestId("scf-preset-magnetic"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/check" && c.body.from_run === "j0"
      && c.body.recipe.electrons.mixing_beta === 0.1)).toBe(true), SLOW);
    expect(screen.queryByTestId("qe-from-scf-off")).toBeNull();
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), SLOW);
    const sent = calls.find((c) => c.path === "/jobs")!.body.params;
    expect(sent).toMatchObject({ from_run: "j0", scf: "continue" });
    expect(sent.recipe).toMatchObject({ electrons: { mixing_beta: 0.1 }, extra: { electrons: { mixing_ndim: 12 } },
      convergence: { accept: [1e-8, 1e-7, 1e-6] } });
  });

  it("the SCF tab and the YAML tab are one recipe: a pasted mixing shows in the SCF tab", SLOW_TEST, async () => {
    const calls = continuing({ ...RECIPE, electrons: { ...RECIPE.electrons, mixing_beta: 0.2 },
      extra: { electrons: { mixing_mode: "local-TF", diagonalization: "cg" } }, convergence: { accept: [1e-7, 1e-6], max_iterations: 150 } } as typeof RECIPE);
    await paste("electrons: {mixing_beta: 0.2}\n", calls);
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/check" && c.body.recipe.extra?.electrons?.mixing_mode === "local-TF")).toBe(true), SLOW);
    await userEvent.click(screen.getByRole("tab", { name: /^SCF/ }));
    const tab = await screen.findByTestId("scf-tab", {}, SLOW);
    expect((within(tab).getByRole("textbox", { name: /^mixing_beta/ }) as HTMLInputElement).value).toBe("0.2");
    expect(within(screen.getByTestId("scf-mixing-mode")).getByRole("radio", { name: "local-TF" })).toBeChecked();
    expect(within(screen.getByTestId("scf-diagonalization")).getByRole("radio", { name: "cg" })).toBeChecked();
    expect(screen.getByTestId("scf-ladder")).toBeChecked();
    expect((screen.getByTestId("scf-ladder-accept") as HTMLInputElement).value).toBe("1e-7, 1e-6");
    expect((within(tab).getByRole("textbox", { name: /^max_iterations/ }) as HTMLInputElement).value).toBe("150");
    expect(screen.getByTestId("qe-from-scf")).toHaveTextContent("runs again");
  });

  it("another structure: says so plainly - continuing is off, the run has its own SCF", SLOW_TEST, async () => {
    const moved = { ...RECIPE, structure: { ...RECIPE.structure, atoms: [RECIPE.structure.atoms[0], ["N", 0.7, 0.3, 0]] } };
    const calls = continuing(moved as typeof RECIPE);
    await paste("structure: ...\n", calls);
    const off = await screen.findByTestId("qe-from-scf-off", {}, SLOW);
    expect(off).toHaveTextContent("This recipe no longer matches run first; continuing is off");
    expect(off).toHaveTextContent("structure.atoms[1]");
    expect(screen.getByTestId("qe-from-scf")).toBeInTheDocument();          // the link is shown, not silently gone
    const run = screen.getByTestId("qe-run");
    await waitFor(() => expect(run).toBeEnabled(), SLOW);
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), SLOW);
    const sent = calls.find((c) => c.path === "/jobs")!.body.params;
    expect("from_run" in sent).toBe(false);
    expect("scf" in sent).toBe(false);
  });
});
