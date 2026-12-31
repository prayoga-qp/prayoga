// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The way from the DFT module into SKFitter: "Import from a DFT project" in SKFitter's DFT step (copies of a run's files,
// read at once), a project made with "Use in SKFitter" (read as soon as it opens), and the DFT workspace's button.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import type { SkForms, SkMemory } from "../../lib/skfitter";
import { DftStep } from "../skfitter/DftStep";
import { DftWorkspace } from "./DftWorkspace";

vi.mock("../skfitter/DftStep", async (orig) => {
  const mod = await orig<typeof import("../skfitter/DftStep")>();
  // the band and lattice views need Plotly / three.js: a stand-in that shows the action (DftWorkspace's "Use in SKFitter")
  return { ...mod, DftViews: ({ action }: { action?: React.ReactNode }) => <div data-testid="dft-views">{action}</div> };
});

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const JOB = { id: "read1", kind: "skfitter.dft", status: "queued", queue: "normal", progress: 0, message: "", metric: null, error: "",
  time_limit_s: 900, cpu_seconds: 0, created_at: "", started_at: null, finished_at: null, owner_id: 1, product: "skfitter", project_id: "s1" };
const RUN = { project_id: "d1", project_name: "hBN DFT", job_id: "qe1", code: "qe", seed: "hbn", recipe: "Monolayer hBN", template: "hbn",
  formula: "BN", spacegroup: "P-6m2", gap_eV: 4.675, fermi_energy_eV: -4.05, kpoints: 129, bands: 12, soc: false, magnetic: false,
  has_projection: true, roles: ["qe_bands_in", "qe_projwfc", "qe_scf", "qe_xml"], created_at: "2026-10-04T10:00:00" };
const COPIES = { qe_xml: "c1", qe_bands_in: "c2", qe_scf: "c3", qe_projwfc: "c4" };
const FORMS = { codes: [{ value: "vasp", label: "VASP" }, { value: "espresso", label: "Quantum ESPRESSO" }],
  files: { vasp: [{ role: "vasprun", label: "vasprun.xml", required: true }], espresso: [{ role: "qe_xml", label: "XML data file", required: true }] },
} as unknown as SkForms;

function server(calls: Call[], extra: (path: string, method: string) => Response | null = () => null) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const own = extra(path, method);
    if (own) return own;
    if (path === "/dft/runs") return json([RUN]);
    if (path === "/skfitter/import_dft" && method === "POST") return json({ code: "espresso", files: COPIES, seed: "hbn" });
    if (path === "/jobs" && method === "POST") return json(JOB, 201);
    return json({ detail: "not found" }, 404);
  });
}

const wrap = (ui: React.ReactNode, at = "/") => render(
  <MantineProvider>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="/" element={ui} />
          <Route path="/projects/:id" element={<div data-testid="opened-project">opened</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  </MantineProvider>,
);

function skProject(): ProjectDetail {
  return { id: "s1", name: "hBN fit", product: "skfitter", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;
}

afterEach(() => vi.unstubAllGlobals());

describe("SKFitter: Import from a DFT project", () => {
  it("lists the DFT runs; Import copies the files and reads them at once", async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: SkMemory = { code: "vasp", files: {}, seed: "x", dft_source: "import" };
    wrap(<DftStep project={skProject()} forms={FORMS} mem={mem} update={vi.fn()} remember={remember} dftJob={undefined} onNext={vi.fn()} />);
    const panel = await screen.findByTestId("dft-import");
    const row = (await within(panel).findByText("hBN DFT")).closest("tr")!;
    expect(row).toHaveTextContent("BN · Monolayer hBN");
    expect(row).toHaveTextContent("129 k × 12 bands");
    expect(row).toHaveTextContent("4.675 eV");
    await userEvent.click(within(row).getByRole("button", { name: "Import" }));
    await waitFor(() => expect(remember).toHaveBeenCalled());
    expect(calls.find((c) => c.path === "/skfitter/import_dft")!.body).toEqual({ project_id: "s1", job_id: "qe1" });
    expect(calls.find((c) => c.path === "/jobs")!.body).toEqual({ kind: "skfitter.dft", project_id: "s1",
      params: { dft: { code: "espresso", files: COPIES }, seed: "hbn" } });
    expect(remember.mock.calls[0][0]).toMatchObject({ dft_job: "read1", code: "espresso", files: COPIES, seed: "hbn",
      dft_source: "upload", imported_from: { project_id: "d1", job_id: "qe1" }, auto_read: false });
  });

  it("says how to make a run when there is none", async () => {
    vi.stubGlobal("fetch", server([], (path) => (path === "/dft/runs" ? json([]) : null)));
    const mem: SkMemory = { code: "vasp", files: {}, seed: "x", dft_source: "import" };
    wrap(<DftStep project={skProject()} forms={FORMS} mem={mem} update={vi.fn()} remember={vi.fn()} dftJob={undefined} onNext={vi.fn()} />);
    expect(await screen.findByText(/No finished DFT runs yet/)).toBeInTheDocument();
  });

  it("reads the files of a project made with \"Use in SKFitter\" as soon as it opens, once", async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: SkMemory = { code: "espresso", files: COPIES, seed: "hbn", dft_source: "upload", auto_read: true,
      imported_from: { project_id: "d1", job_id: "qe1" } };
    wrap(<DftStep project={skProject()} forms={FORMS} mem={mem} update={vi.fn()} remember={remember} dftJob={undefined} onNext={vi.fn()} />);
    await waitFor(() => expect(remember).toHaveBeenCalled());
    expect(calls.filter((c) => c.path === "/jobs" && c.method === "POST")).toHaveLength(1);
    expect(remember.mock.calls[0][0]).toMatchObject({ dft_job: "read1", auto_read: false });
    expect(screen.getByTestId("imported-from")).toHaveTextContent("copies from a run of your DFT project");
  });
});

describe("DFT workspace", () => {
  const ME = (skfitter: boolean) => ({ id: 1, email: "a@b", name: "A", role: "user", status: "active", plan: { key: "advanced", name: "Advanced" },
    limits: { "dft.enabled": true, "dft.qe_run": true, "skfitter.enabled": skfitter }, usage: {} });
  const DONE = { ...JOB, id: "qe1", kind: "dft.qe", status: "succeeded", queue: "qe", product: "dft", project_id: "d1",
    result: { seed: "hbn", meta: {}, qe: { recipe: "Monolayer hBN", template: "hbn", seconds: 75, steps: {}, warnings: [], nprocs: 2 },
      qe_files: {} } };
  const dftProject = { id: "d1", name: "hBN DFT", product: "dft", settings: { dft: { seed: "hbn", job: "qe1" } }, files: [], jobs: [] } as unknown as ProjectDetail;
  const status = { available: true, allowed: true, limits: {}, nprocs: 2, queue: { running: 0, queued: 0 }, my_jobs: [],
    library: { files: 6, elements: ["B", "N"], sources: [] }, templates: [] };

  it("\"Use in SKFitter\" makes an SKFitter project from the run and opens it", async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls, (path, method) => {
      if (path === "/me") return json(ME(true));
      if (path === "/jobs/qe1") return json(DONE);
      if (path === "/dft") return json(status);
      if (path === "/dft/runs/qe1/to_skfitter" && method === "POST") return json({ id: "s9", name: "hBN DFT (from DFT)", product: "skfitter" }, 201);
      return null;
    }));
    wrap(<DftWorkspace project={dftProject} />);
    const button = await screen.findByTestId("use-in-skfitter");
    await userEvent.click(button);
    expect(await screen.findByTestId("opened-project")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/dft/runs/qe1/to_skfitter" && c.method === "POST")).toBe(true);
  });

  it("offers no SKFitter step when SKFitter is not in the plan", async () => {
    vi.stubGlobal("fetch", server([], (path) => (path === "/me" ? json(ME(false)) : path === "/jobs/qe1" ? json(DONE)
      : path === "/dft" ? json(status) : null)));
    wrap(<DftWorkspace project={dftProject} />);
    expect(await screen.findByTestId("use-in-skfitter")).toBeDisabled();
  });
});
