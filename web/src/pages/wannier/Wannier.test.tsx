// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import { defaultMemory } from "../../lib/negf";
import { buildRecipe, defaultWannierMemory, stableKey, type WannierMemory } from "../../lib/wannier";
import { ModelStep } from "../negf/ModelStep";
import { Postw90Options, RunStep } from "./RunStep";
import { Postw90Section } from "./ResultsStep";
import { SourceStep, WannierRecipeCard } from "./SourceStep";
import { WannierWorkspace } from "./WannierWorkspace";
import { WannierExamplesTable, wannierResultLine } from "../WannierExamples";
import type { Example } from "../../lib/examples";
import { SLOW_TEST } from "../../testing";

const RUN = { project_id: "d1", project_name: "Silicon", job_id: "dj1", code: "qe", seed: "si", recipe: "Si", template: null,
  formula: "Si", spacegroup: "Fd-3m", gap_eV: 0.6, fermi_energy_eV: 6.2, kpoints: 41, bands: 12, soc: false, magnetic: false,
  has_projection: true, roles: [], created_at: "2026-10-09T00:00:00Z" };
const WRUN = { job_id: "wj1", kind: "wannier.qe", status: "succeeded", route: "A", seed: "si", spin: "none", num_wann: 8, project_id: "w1",
  project_name: "Si Wannier", created_at: "2026-10-09T00:00:00Z", error: null, omega: { si: 14.15 }, band_error_max: 0.02,
  converged: null, warnings: 1, model_file: "mf9", bands_file: "bf", zip_file: "z", dft_run: "dj1", restarted_from: null, efermi_eV: 6.2 };
const job = (id: string, kind: string) => ({ id, kind, status: "queued", queue: "qe", progress: 0, message: "", metric: null, error: "",
  time_limit_s: 600, cpu_seconds: 0, created_at: "", started_at: null, finished_at: null, owner_id: 1, product: "wannier", project_id: "p1" });

const PARSED = { format: "prayog-wannier-recipe", version: 1, seed: "si", source: { dft_run: "dj1" }, mesh: [6, 6, 6],
  projections: { Si: ["sp3"] }, num_bands: 12, windows: { outer: [-15, 12], frozen: [-15, 1] }, dis_conv_tol: 1e-12 };

function server(calls: { method: string; path: string; body: any }[]) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/dft/runs") return json([RUN]);
    if (path === "/wannier/runs") return json([WRUN]);
    if (path === "/wannier") return json({ available: true, qe_available: true, route_a_allowed: true, limits: {}, density_retention_days: 30,
      budget: { hours: 20, used: 1, left: 19 }, queue: { running: 0, queued: 0 }, my_jobs: [] });
    if (path.startsWith("/wannier/projects/")) return json([]);
    if (path === "/negf/fits") return json([]);
    if (path === "/wannier/parse") {                     // the test's "YAML": a JSON text, or a fixed recipe
      if (/not: \[valid/.test(body.text)) return json({ detail: "Not a readable recipe: while parsing a flow sequence" }, 422);
      const recipe = body.text.trim().startsWith("{") ? JSON.parse(body.text) : { ...PARSED };
      if (!recipe.source && body.dft_run) recipe.source = { dft_run: body.dft_run };
      return json({ recipe, yaml: "seed: si\n", notes: [] });
    }
    if (path === "/jobs" && init?.method === "POST") return json(job("j1", body.kind), 201);
    if (path.startsWith("/jobs/")) return json(job("j1", "wannier.qe"));
    return json({ detail: "not found" }, 404);
  });
}
function wrap(node: ReactNode) {
  render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>{node}</MemoryRouter></QueryClientProvider></MantineProvider>);
}
function wrap2(node: ReactNode) {
  return render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>{node}</MemoryRouter></QueryClientProvider></MantineProvider>);
}
const project = { id: "p1", name: "Si", product: "wannier", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;

/** findBy / waitFor timeout for steps that wait on a mocked request (the 1 s default fails under load). */
const SLOW = { timeout: 5000 };

describe("Wannier workspace", () => {
  it("step 1 lists the DFT runs and remembers the chosen one", async () => {
    const calls: any[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    wrap(<SourceStep project={project} mem={defaultWannierMemory("si")} remember={remember} onNext={() => undefined} />);
    // a loaded machine (Windows, full run): wait longer than findBy's 1 s for the list request and the select
    await userEvent.click(await screen.findByTestId("dft-run-select", {}, SLOW));
    await userEvent.click(await screen.findByText(/Silicon · Si/, {}, SLOW));
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ dft_run: "dj1", dft_label: "Si", projections: {}, windows: null,
      spin: "none" }), SLOW);
  }, 20000);

  it("a spin-orbit DFT run gives spinor Wannier functions", async () => {
    const calls: any[] = [];
    const base = server(calls);
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => url.endsWith("/dft/runs")
      ? new Response(JSON.stringify([{ ...RUN, job_id: "dj2", formula: "Pt", project_name: "Platinum", soc: true }]),
        { status: 200, headers: { "Content-Type": "application/json" } }) : base(url, init)));
    const remember = vi.fn();
    const { unmount } = render(<MantineProvider><QueryClientProvider client={new QueryClient()}><MemoryRouter>
      <SourceStep project={project} mem={{ ...defaultWannierMemory("pt"), dft_run: "dj2" }} remember={remember} onNext={() => undefined} />
    </MemoryRouter></QueryClientProvider></MantineProvider>);
    expect(await screen.findByTestId("spinor-note")).toHaveTextContent("count doubles");
    expect(screen.getByRole("button", { name: "Next: mesh" })).not.toBeDisabled();
    unmount();
    wrap(<SourceStep project={project} mem={defaultWannierMemory("pt")} remember={remember} onNext={() => undefined} />);
    await userEvent.click(await screen.findByTestId("dft-run-select"));
    await userEvent.click(await screen.findByText(/Platinum · Pt/));
    expect(remember).toHaveBeenCalledWith(expect.objectContaining({ dft_run: "dj2", spin: "spinor" }));
  });

  it("step 5 sends the recipe as a wannier.qe job once the check is fine", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: WannierMemory = { ...defaultWannierMemory("si"), dft_run: "dj1", dft_label: "Si", projections: { Si: ["sp3"] }, num_bands: 12,
      windows: { outer: [-15, 12], frozen: [-15, 1] } };
    const check = { issues: [], ok: true, num_wann: 8, num_bands: 12, kpoints: 64, efermi_eV: 6.2, dft_run: "dj1", win: "num_wann = 8\n" };
    wrap(<RunStep project={project} mem={mem} remember={remember} check={check} checking={false} limits={{ "wannier.qe_run": true }}
      onBack={() => undefined} onDone={() => undefined} />);
    const run = await screen.findByTestId("run-wannier");
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ job: "j1" }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body.kind).toBe("wannier.qe");
    expect(post.body.params.recipe).toMatchObject({ source: { dft_run: "dj1" }, projections: { Si: ["sp3"] }, num_bands: 12 });
    expect(screen.getByTestId("run-summary")).toHaveTextContent("8 from 12 bands");
  });

  it("step 5 (1.0.1): where the run goes and for how long, and the Queue for who may choose", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    const base = server(calls);
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/wannier") return new Response(JSON.stringify({ available: true, qe_available: true, route_a_allowed: true, limits: {},
        density_retention_days: 30, budget: { hours: 20, used: 1, left: 19 }, queue: { running: 0, queued: 0 }, my_jobs: [],
        queue_choice: true, queues: { main: { running: 1, queued: 0 }, small: { running: 0, queued: 2 } } }),
        { status: 200, headers: { "Content-Type": "application/json" } });
      return base(url, init);
    }));
    const remember = vi.fn();
    const mem: WannierMemory = { ...defaultWannierMemory("si"), dft_run: "dj1", dft_label: "Si", projections: { Si: ["sp3"] }, num_bands: 12,
      windows: { outer: [-15, 12], frozen: [-15, 1] }, queue: "main" };
    const check = { issues: [], ok: true, num_wann: 8, num_bands: 12, kpoints: 64, efermi_eV: 6.2, dft_run: "dj1", win: "num_wann = 8\n",
      lane: { queue: "qe", label: "Main queue", nprocs: 8, seconds: 240, chosen: true, pools: 4,
        steps: { nscf: 120, pw2wannier90: 60, wannier90: 30 }, calibration: { factor: 1.6, runs: 5, queue: "qe" }, seconds_model: 150 } };
    wrap(<RunStep project={project} mem={mem} remember={remember} check={check} checking={false} limits={{ "wannier.qe_run": true }}
      onBack={() => undefined} onDone={() => undefined} />);
    const lane = await screen.findByTestId("wannier-lane");
    expect(lane).toHaveTextContent("Main queue (chosen), 8 processes");
    expect(lane).toHaveTextContent("(calibrated on 5 runs here: ×1.6)");
    expect(lane).toHaveTextContent("nscf: 4 k-point pools");
    expect(lane).toHaveTextContent("pw2wannier90.x");
    expect(await screen.findByTestId("qe-queue-loads", undefined, SLOW)).toHaveTextContent("Small: 0 running, 2 waiting");
    await userEvent.click(screen.getByText("Small"));
    expect(remember).toHaveBeenCalledWith({ queue: "small" });
    await userEvent.click(await screen.findByTestId("run-wannier"));
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.path === "/jobs")!.body.params.queue).toBe("main");
  });

  it("step 5: a queue kept from before is not sent without the choice (Automatic)", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const mem: WannierMemory = { ...defaultWannierMemory("si"), dft_run: "dj1", dft_label: "Si", projections: { Si: ["sp3"] }, num_bands: 12,
      windows: { outer: [-15, 12], frozen: [-15, 1] }, queue: "small" };
    const check = { issues: [], ok: true, num_wann: 8, num_bands: 12, kpoints: 64, efermi_eV: 6.2, dft_run: "dj1", win: "" };
    wrap(<RunStep project={project} mem={mem} remember={vi.fn()} check={check} checking={false} limits={{ "wannier.qe_run": true }}
      onBack={() => undefined} onDone={() => undefined} />);
    await waitFor(() => expect(calls.some((c) => c.path === "/wannier")).toBe(true));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByTestId("qe-queue-choice")).toBeNull();
    const run = await screen.findByTestId("run-wannier");
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.path === "/jobs")!.body.params.queue).toBeUndefined();
  });

  it("step 5 shows the recipe as text; an edit is read by the server, sets the steps and is what runs", SLOW_TEST, async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: WannierMemory = { ...defaultWannierMemory("si"), dft_run: "dj1", dft_label: "Si", projections: { Si: ["sp3"] }, num_bands: 12 };
    const check = { issues: [], ok: true, num_wann: 8, num_bands: 12, kpoints: 64, efermi_eV: 6.2, dft_run: "dj1", win: "num_wann = 8\n",
      yaml: "format: prayog-wannier-recipe\nseed: si\n" };
    wrap(<RunStep project={project} mem={mem} remember={remember} check={check} checking={false} limits={{ "wannier.qe_run": true }}
      onBack={() => undefined} onDone={() => undefined} />);
    const box = await screen.findByLabelText("Wannier recipe (YAML)");
    expect(box).toHaveValue("format: prayog-wannier-recipe\nseed: si\n");
    const run = screen.getByTestId("run-wannier");
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.clear(box);
    await userEvent.type(box, "mesh: [[6, 6, 6]");
    expect(run).toBeDisabled();                                   // an edit not yet read
    await waitFor(() => expect(remember).toHaveBeenCalledWith(expect.objectContaining({ edited: expect.anything() })), { timeout: 3000 });
    const parse = calls.find((c) => c.path === "/wannier/parse")!;
    expect(parse.body).toMatchObject({ text: "mesh: [6, 6, 6]", dft_run: "dj1" });
    const patch = remember.mock.calls.find((c) => c[0].edited)![0];
    expect(patch).toMatchObject({ mesh: [6, 6, 6], projections: { Si: ["sp3"] }, windows: { outer: [-15, 12], frozen: [-15, 1] } });
    expect(patch.edited).toMatchObject({ text: "mesh: [6, 6, 6]", recipe: PARSED });
    expect(patch.edited.from).toBe(stableKey(buildRecipe({ ...mem, ...patch })));
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.type(box, "\nnot: [[valid");
    expect(await screen.findByTestId("recipe-text-error", {}, { timeout: 3000 })).toHaveTextContent("Not a readable recipe");
    expect(run).toBeDisabled();
  });

  it("step 5 submits the edited text's recipe, and can rebuild it from the steps", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const steps: WannierMemory = { ...defaultWannierMemory("si"), dft_run: "dj1", dft_label: "Si", projections: { Si: ["sp3"] }, num_bands: 12,
      mesh: [6, 6, 6], windows: { outer: [-15, 12], frozen: [-15, 1] } };
    const mem = { ...steps, edited: { text: "# mine\nseed: si\n", recipe: PARSED, from: stableKey(buildRecipe(steps)) } };
    const check = { issues: [], ok: true, num_wann: 8, num_bands: 12, kpoints: 216, efermi_eV: 6.2, dft_run: "dj1", win: "", yaml: "seed: si\n" };
    wrap(<RunStep project={project} mem={mem} remember={remember} check={check} checking={false} limits={{ "wannier.qe_run": true }}
      onBack={() => undefined} onDone={() => undefined} />);
    expect(await screen.findByLabelText("Wannier recipe (YAML)")).toHaveValue("# mine\nseed: si\n");
    expect(screen.getByTestId("wannier-recipe-text")).toHaveTextContent("edited");
    const run = screen.getByTestId("run-wannier");
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.path === "/jobs" && c.method === "POST")!.body.params.recipe).toEqual(PARSED);
    await userEvent.click(screen.getByTestId("recipe-text-reset"));
    expect(remember).toHaveBeenCalledWith({ edited: null });
  });

  it("the recipe card opens a file: the steps from it, then the Run step; the chosen DFT run is kept", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const onRecipe = vi.fn();
    wrap(<WannierRecipeCard mem={{ ...defaultWannierMemory("si"), dft_run: "dj1", dft_label: "Si" }} remember={remember} onRecipe={onRecipe} />);
    expect(await screen.findByTestId("wannier-recipe-text")).toHaveTextContent("the chosen one (Si), unless the file names another");
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    const text = JSON.stringify({ seed: "si", mesh: [5, 5, 5], projections: { Si: ["s", "p"] } });
    await userEvent.upload(input, new File([text], "si_wannier.json", { type: "application/json" }));
    await waitFor(() => expect(onRecipe).toHaveBeenCalled());
    expect(calls.find((c) => c.path === "/wannier/parse")!.body).toEqual({ text, fmt: "json", dft_run: "dj1" });
    expect(remember).toHaveBeenCalledWith(expect.objectContaining({ source: "dft", mesh: [5, 5, 5], projections: { Si: ["s", "p"] },
      edited: expect.objectContaining({ text, recipe: { seed: "si", mesh: [5, 5, 5], projections: { Si: ["s", "p"] }, source: { dft_run: "dj1" } } }) }));
  });

  it("the recipe card says prayoga-wannier-recipe, and where the DFT run comes from before one is chosen", async () => {
    vi.stubGlobal("fetch", server([]));
    wrap(<WannierRecipeCard mem={{ ...defaultWannierMemory("si"), source: "files" }} remember={vi.fn()} />);
    const card = await screen.findByTestId("wannier-recipe-card");
    expect(card).toHaveTextContent("Wannier recipe");
    expect(card).toHaveTextContent("prayoga-wannier-recipe, .yaml / .json; one marked prayog-wannier-recipe is read too");
    expect(card).toHaveTextContent("if it names none, choose the DFT run in step 1 (Source) first");
    expect(screen.getByTestId("wannier-recipe-file")).toHaveTextContent("Open a recipe file…");
  });

  it("a project started from a DFT run opens at the mesh with the recipe card above the steps; a recipe goes to Run", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    const base = server(calls);
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
      if (path === "/me") return json({ id: 1, email: "a@example.invalid", limits: { "wannier.enabled": true }, roles: [] });
      if (path.startsWith("/projects/") && init?.method === "PATCH") return json({});
      if (path === "/wannier/check") return json({ ok: true, issues: [], num_wann: 8, win: "", recipe: {} });
      return base(url, init);
    }));
    const fromDft = { ...project, settings: { wannier: { ...defaultWannierMemory("si"), source: "dft", dft_run: "dj1", dft_label: "Si" } } } as unknown as ProjectDetail;
    wrap(<WannierWorkspace project={fromDft} />);
    expect(await screen.findByTestId("mesh-size", undefined, SLOW)).toBeInTheDocument();            // step 2 (Mesh)
    const card = screen.getByTestId("wannier-recipe-card");
    expect(screen.queryByTestId("dft-run-select")).toBeNull();                                    // step 1 is not open
    expect(card).toHaveTextContent("the chosen one (Si), unless the file names another");
    const input = card.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(input, new File(["{}"], "si_wannier.yaml", { type: "text/yaml" }));
    expect(await screen.findByTestId("run-wannier", undefined, SLOW)).toBeInTheDocument();         // step 5 (Run)
    expect(calls.find((c) => c.path === "/wannier/parse")!.body.dft_run).toBe("dj1");
  });

  it("the recipe card goes once the project has a run", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
      if (path === "/me") return json({ id: 1, email: "a@example.invalid", limits: { "wannier.enabled": true }, roles: [] });
      return server([])(url, init);
    }));
    const ran = { ...project, settings: { wannier: { ...defaultWannierMemory("si"), source: "dft", dft_run: "dj1", job: "wj1" } } } as unknown as ProjectDetail;
    wrap(<WannierWorkspace project={ran} />);
    expect(await screen.findByTestId("wannier-steps", undefined, SLOW)).toBeInTheDocument();
    expect(screen.queryByTestId("wannier-recipe-card")).toBeNull();
  });

  it("step 5 keeps the postw90 files when asked (spin files only for spinors)", async () => {
    const remember = vi.fn();
    const mem: WannierMemory = { ...defaultWannierMemory("fe"), dft_run: "dj1" };
    const { unmount } = render(<MantineProvider><Postw90Options mem={mem} remember={remember} spinor={false} /></MantineProvider>);
    await userEvent.click(screen.getByTestId("postw90-keep"));
    expect(remember).toHaveBeenCalledWith({ postw90: { spin: false, shc_ryoo: false, uhu: false } });
    unmount();
    remember.mockClear();
    render(<MantineProvider><Postw90Options mem={{ ...mem, postw90: { spin: false, shc_ryoo: false, uhu: false } }} remember={remember}
      spinor={true} /></MantineProvider>);
    await userEvent.click(screen.getByLabelText(".sHu, .sIu (Ryoo spin current)"));
    expect(remember).toHaveBeenCalledWith({ postw90: { spin: true, shc_ryoo: true, uhu: false } });   // Ryoo needs the .spn too
  });

  it("results: the postw90 zip, or a job that makes the files", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const files = { zip: "fe_postw90_files.zip", zip_bytes: 13_384_046, files: { "fe.mmn": 22_317_411, "fe.spn": 1_247_828 },
      total_bytes: 23_565_239, missing: [], flags: { keep_files: true, spin: true, shc_ryoo: false, uhu: false }, spn_formatted: false,
      wannier90: "3.1.0", wannier90_x_sha256: "3ed20338ee82fc74d93f", file: "pz1" };
    const { unmount } = wrap2(<Postw90Section project={project} jobId="wj1" remember={remember} spinor files={files}
      versions={{ "pw2wannier90.x": "7.5" }} />);
    expect(screen.getByTestId("postw90-files")).toHaveTextContent("fe_postw90_files.zip (13.4 MB)");
    expect(screen.getByTestId("postw90-files")).toHaveTextContent("fe.mmn 22.3 MB");
    expect(screen.getByTestId("postw90-files")).toHaveTextContent("Wannier90 3.1.0");
    unmount();
    wrap(<Postw90Section project={project} jobId="wj1" remember={remember} spinor files={null} />);
    await userEvent.click(screen.getByLabelText(".uHu"));
    await userEvent.click(screen.getByTestId("postw90-go"));
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ job: "j1" }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body).toEqual({ kind: "wannier.postw90", project_id: "p1", params: { job: "wj1", spin: true, shc_ryoo: false, uhu: true } });
  });

  it("NEGF and Properties take the model of a Wannier run (a copy)", async () => {
    const calls: { method: string; path: string; body: any }[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    wrap(<ModelStep project={{ ...project, product: "properties" } as ProjectDetail} mem={defaultMemory()} remember={remember}
      onNext={() => undefined} product="properties" />);
    await userEvent.click(await screen.findByRole("tab", { name: "Wannier run" }));
    await userEvent.click(await screen.findByRole("button", { name: "Use this model" }));
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ wannier_run: "wj1" }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body).toEqual({ kind: "properties.model", project_id: "p1", params: { model_file: "mf9", copy: true, wannier_run: "wj1" } });
  });
});

describe("Wannier illustrative projects", () => {
  it("lists them under the Slater-Koster ones with their result", () => {
    const ex = { id: "wannier-silicon-sp3", order: 2, name: "Silicon-sp3-Wannier", material: "Silicon", speciality: ["sp³ hybrids"],
      summary: "", code: "wannier", files: [], project_id: null, advanced: false, product: "wannier",
      result: { num_wann: 8, omega_A2: 17.3465, band_error_rms_eV: 0.012 } } as unknown as Example;
    const sk = { ...ex, id: "graphene-basic", product: "skfitter" } as Example;
    wrap(<WannierExamplesTable examples={[sk, ex]} />);
    const rows = screen.getByTestId("wannier-examples-table").querySelectorAll("tbody tr");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent("Silicon-sp3-Wannier");
    expect(wannierResultLine(ex.result)).toBe("8 functions · Ω = 17.35 Å² · 12.0 meV RMS");
  });
});
