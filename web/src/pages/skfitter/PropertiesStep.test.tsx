// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import type { Job, ProjectDetail } from "../../lib/api";
import type { DftResult, ExportResult, SkForms, SkMemory } from "../../lib/skfitter";
import { describeStep4, ExportView, FailedResult, PropertiesStep } from "./PropertiesStep";

const item = { tag: "wb_bands", label: "Band comparison - Wannier export (WannierBerri)", spec: { kind: "bands", source: "wb" },
  error: "Axis limits cannot be NaN or Inf", traceback: "Traceback (most recent call last):\n  ...\nValueError: Axis limits cannot be NaN or Inf" };

describe("a failed property", () => {
  it("shows the error, with the traceback closed until asked for", async () => {
    render(<MantineProvider><FailedResult item={item} /></MantineProvider>);
    expect(screen.getByText(/This calculation failed: Axis limits/)).toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: /Show the full traceback/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(/Traceback \(most recent call last\)/)).toBeNull();
    await userEvent.click(toggle);
    expect(screen.getByRole("button", { name: /Hide the full traceback/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Traceback \(most recent call last\)/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: /Hide the full traceback/ }));
    expect(screen.getByRole("button", { name: /Show the full traceback/ })).toBeInTheDocument();
    expect(screen.queryByText(/Traceback \(most recent call last\)/)).toBeNull();
  });

  it("an older result without a traceback points to the run's log", () => {
    render(<MantineProvider><FailedResult item={{ ...item, traceback: undefined }} /></MantineProvider>);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/Jobs page/)).toBeInTheDocument();
  });
});

// -- step 4 after M3f: the export, its band check and the way to Properties -------------------------------------------
type Call = { method: string; path: string; body: any };
const LIMITS = { "properties.enabled": true, "properties.geometric.enabled": true };
function server(calls: Call[]) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/me") return json({ id: 1, limits: LIMITS, usage: {} });
    if (path.startsWith("/references")) return json([]);
    if (path === "/properties/continue") return json({ id: "p9", product: "properties" }, 200);
    if (path === "/jobs" && init?.method === "POST") return json({ id: "x1", status: "queued" }, 201);
    return json({ detail: "not found" }, 404);
  });
}
const project = { id: "p1", name: "hBN-Valley", product: "skfitter", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;
const forms = { wannierberri: { ok: true, version: "1.8.0", flavour: "1.7", message: "" } } as unknown as SkForms;
const dft = { dft: "d1", meta: { lattice: [[2.5, 0, 0], [-1.25, 2.17, 0], [0, 0, 20]], elements: ["B", "N"] } } as unknown as DftResult;
const fitJob = { id: "fit1", kind: "skfitter.fit", status: "succeeded", result: { cfg: {}, seed: "hbn", param_file: "pf1", info: {} } } as unknown as Job;

function step(mem: SkMemory) {
  const node: ReactNode = (
    <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/projects/p1"]}>
        <Routes>
          <Route path="/projects/p1" element={<PropertiesStep project={project} forms={forms} dft={dft} fitJob={fitJob} mem={mem}
            remember={() => undefined} onBack={() => undefined} />} />
          <Route path="/projects/p9" element={<div>the Properties project</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider></MantineProvider>
  );
  render(node);
}

describe("step 4: export & properties", () => {
  it("an illustrative project continues in Properties with the user's fit", async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls));
    step({ example: "hbn-valley", props_continue: "the Berry curvature map, Wilson loops and valley Chern numbers" } as SkMemory);
    const go = await screen.findByRole("button", { name: "Continue in Properties →" });
    expect(screen.getByTestId("properties-link")).toHaveTextContent("continues in Properties: the Berry curvature map");
    expect(screen.queryByText(/Compute selected properties/)).toBeNull();            // the property boxes are gone
    expect(await screen.findByText("Not exported yet.")).toBeInTheDocument();          // nothing exported yet
    await waitFor(() => expect(go).not.toBeDisabled());
    await userEvent.click(go);
    expect(await screen.findByText("the Properties project")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/properties/continue")!.body).toEqual({ fit_job: "fit1" });
  });

  it("another fit gets the plain link", async () => {
    vi.stubGlobal("fetch", server([]));
    step({} as SkMemory);
    expect(await screen.findByRole("button", { name: "Properties of this model →" })).toBeInTheDocument();
    expect(screen.getByTestId("properties-link")).toHaveTextContent("Berry curvature, Wilson loops, Chern numbers");
  });

  it("exports with the band check: automatic mesh and tolerance for a non-orthogonal fit, none needed when orthogonal", async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls));
    step({} as SkMemory);
    await userEvent.click(await screen.findByTestId("export-button"));
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    const sent = calls.find((c) => c.path === "/jobs" && c.method === "POST")!.body;
    expect(sent.kind).toBe("skfitter.export");
    expect(sent.params).toMatchObject({ kmesh: "auto", tolerance_meV: 1, seed: "hbn", param_file: "pf1" });
    expect(screen.queryByRole("checkbox", { name: "automatic k-mesh" })).toBeNull();     // orthogonal: exact H(R)
    expect(screen.getByText(/This model is orthogonal: H\(R\) is exact/)).toBeInTheDocument();
  });

  it("shows the band check of an export", () => {
    const r = { seed: "hbn", kmesh: "auto", mesh_used: [16, 16, 1], exact: false, mesh_note: "automatic k-mesh, 1 along a3 (no hopping along it)", mesh_scan: [{ mesh: [12, 12, 12], rms_near_fermi_meV: 2, n_R: 91 }, { mesh: [16, 16, 16], rms_near_fermi_meV: 0.4, n_R: 151 }],
      files: { tb: "t", hr: "h", centres: "c", check: "j", zip: "z" },
      names: { tb: "hbn_tb.dat", hr: "hbn_hr.dat", centres: "hbn_centres.xyz", check: "hbn_wannier_check.json", zip: "hbn_wannier.zip" },
      check: { num_wann: 2, n_R: 151, worst_rms_near_fermi_meV: 0.41, tolerance_meV: 1, passed: true,
        sets: { path: { n_k: 65, rms_meV: 0.5, max_meV: 1.2, rms_near_fermi_meV: 0.41, max_near_fermi_meV: 0.9 },
          random: { n_k: 200, rms_meV: 0.3, max_meV: 1.1, rms_near_fermi_meV: 0.2, max_near_fermi_meV: 0.7 } },
        vs_dft_path: { skfitter_rmse_meV: 19.04, written_rmse_meV: 19.05 } } } as unknown as ExportResult;
    render(<MantineProvider><ExportView r={r} /></MantineProvider>);
    expect(screen.getByText(/Löwdin H\(R\) on a 16×16×1 k-mesh \(automatic: 2 meshes tried\)/)).toBeInTheDocument();
    expect(screen.getByTestId("band-check-verdict")).toHaveTextContent("band check passed");
    expect(screen.getByTestId("mesh-note")).toHaveTextContent("1 along a3");
    expect(screen.getByTestId("band-check-table")).toHaveTextContent("on the fitted k-path650.410 / 0.900 meV0.500 / 1.20 meV");
    expect(screen.getByText(/fit 19.04 meV, written model 19.05 meV/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download all (.zip)" })).toBeInTheDocument();
    cleanup();
    render(<MantineProvider><ExportView r={{ ...r, exact: true, check: { ...r.check!, passed: false, worst_rms_near_fermi_meV: 3 } }} /></MantineProvider>);
    expect(screen.getByTestId("band-check-verdict")).toHaveTextContent("band check failed");
    expect(screen.getByText(/unexpected for an exact export/)).toBeInTheDocument();
    cleanup();
    render(<MantineProvider><ExportView r={{ ...r, check: undefined }} /></MantineProvider>);
    expect(screen.getByText(/Exported before the band check was part of the export/)).toBeInTheDocument();
  });

  it("shows the band-check plot, fetched by its file id", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => { urls.push(String(url)); return new Response(new Blob(["png"], { type: "image/png" })); });
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:plot", revokeObjectURL: () => undefined }));
    const r = { seed: "hbn", kmesh: "auto", exact: true, files: { tb: "t", hr: "h", centres: "c", check: "j", png: "png1", zip: "z" },
      names: { tb: "hbn_tb.dat", hr: "hbn_hr.dat", centres: "hbn_centres.xyz", check: "hbn_wannier_check.json",
        png: "hbn_wannier_bands.png", zip: "hbn_wannier.zip" },
      check: { num_wann: 2, n_R: 7, worst_rms_near_fermi_meV: 0, tolerance_meV: 1, passed: true,
        sets: { path: { n_k: 65, rms_meV: 0, max_meV: 0, rms_near_fermi_meV: 0, max_near_fermi_meV: 0 } },
        vs_dft_path: { skfitter_rmse_meV: 19.04, written_rmse_meV: 19.04 } } } as unknown as ExportResult;
    render(<MantineProvider><ExportView r={r} /></MantineProvider>);
    expect(await screen.findByTestId("band-check-plot")).toHaveAttribute("src", "blob:plot");
    expect(urls.some((u) => u.endsWith("/files/png1/download"))).toBe(true);
    vi.unstubAllGlobals();
  });

  it("lists the band check and the property runs made before Properties", () => {
    expect(describeStep4({ seed: "hbn", specs: [{ kind: "bands", source: "wb" }] })).toBe("hbn · band check");
    expect(describeStep4({ seed: "hbn", specs: [{ kind: "bc" }, { kind: "ahc" }] })).toBe("hbn · 2 properties (before Properties)");
  });
});
