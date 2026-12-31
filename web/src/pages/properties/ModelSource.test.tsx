// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The Model step of a Properties project opened from a Wannier run ("Continue in Properties") or from a fit: the
// picker shows the project's own source, not the first item of the list, and its button says "In use" (found in the
// rc1 stack reruns, 23 Dec 2026: "EuMn2Bi2-SOC-O2 (Wan)V4 - properties" showed the first Wannier run of the list,
// and "Use this model" would have replaced the model being built with that run's).
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import { defaultMemory, type NegfMemory } from "../../lib/negf";
import { fitLabel, ModelStep, runLabel } from "../negf/ModelStep";
import { SLOW_TEST } from "../../testing";

vi.mock("../../components/Plot", () => ({ Plot: () => null }));

type Call = { method: string; path: string; body: any };
const SLOW = { timeout: 5000 };
const run = (job_id: string, project_name: string, seed: string, num_wann: number) => ({
  job_id, kind: "wannier.w90", status: "succeeded", route: "a", seed, spin: "none", num_wann, project_id: `pw-${job_id}`,
  project_name, created_at: "2026-12-01T00:00:00Z", error: null, omega: null, band_error_max: null, converged: null,
  warnings: 0, model_file: `mf-${job_id}`, bands_file: null, zip_file: null, dft_run: null, restarted_from: null,
  efermi_eV: null, imported: null });
const RUNS = [run("w1", "NiO-Pristine-New (Wannier)", "nio_u76o30_spd", 18), run("w2", "EuMn2Bi2-SOC-O2 (Wan)V4", "eumn2bi2", 128)];
const fit = (fit_job: string, project_name: string, seed: string) => ({ project_id: `sk-${fit_job}`, project_name, fit_job,
  kind: "skfitter.fit", seed, rmse_meV: 12.3, created_at: "2026-10-01T00:00:00Z", current: true, non_orthogonal: false, info: {},
  model_params: { seed, param_file: `pf-${fit_job}`, source_project: `sk-${fit_job}` } });
const FITS = [fit("fit1", "Graphene fit", "graphene"), fit("fit2", "Graphene-on-hBN", "graphene_hbn")];
const job = (id: string, status: string) => ({ id, kind: "properties.model", status, queue: "default", progress: 0.3,
  message: "", metric: null, error: "", time_limit_s: 600, cpu_seconds: 0, created_at: "", started_at: null, finished_at: null,
  owner_id: 1, product: "properties", project_id: "p1" });

function server(calls: Call[], { modelStatus = "running", runs = RUNS }: { modelStatus?: string; runs?: unknown[] } = {}) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/properties/fits") return json(FITS);
    if (path === "/wannier/runs") return json(runs);
    if (path === "/jobs" && init?.method === "POST") return json(job("j-new", "queued"), 201);
    if (path.startsWith("/jobs/")) return json(job(path.split("/")[2], modelStatus));
    return json({ detail: "not found" }, 404);
  });
}
function wrap(node: ReactNode) {
  render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}
  </QueryClientProvider></MantineProvider>);
}
const project = { id: "p1", name: "EuMn2Bi2-SOC-O2 (Wan)V4 - properties", product: "properties", settings: {}, files: [],
  jobs: [] } as unknown as ProjectDetail;
// project.settings.properties as POST /wannier/runs/{id}/continue and POST /properties/continue write them
const fromRun = (id: string): NegfMemory => ({ ...defaultMemory(), model_job: "m1", wannier_run: id,
  source: { kind: "wannier", name: "eumn2bi2", spin: "none" } });
const fromFit: NegfMemory = { ...defaultMemory(), model_job: "m1",
  source: { kind: "fit", fit_job: "fit2", project_name: "Graphene-on-hBN", seed: "graphene_hbn" } };
const posts = (calls: Call[]) => calls.filter((c) => c.path === "/jobs" && c.method === "POST");

describe("Properties model step: the project's own source", () => {
  it("opened from a Wannier run: that run is shown and in use, the first run of the list is not", SLOW_TEST, async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    wrap(<ModelStep project={project} mem={fromRun("w2")} remember={remember} onNext={() => undefined} product="properties" />);
    const select = await screen.findByTestId("wannier-run-select", {}, SLOW);
    await waitFor(() => expect(select).toHaveValue(runLabel(RUNS[1] as any)), SLOW);
    expect(screen.getByText("Building the model")).toBeInTheDocument();
    const button = screen.getByTestId("use-wannier-run");
    expect(button).toHaveTextContent("In use");
    expect(button).toBeDisabled();
    // another run: the button builds from that one
    await userEvent.click(select);
    await userEvent.click(await screen.findByRole("option", { name: runLabel(RUNS[0] as any), hidden: true }, SLOW));
    expect(button).toHaveTextContent("Use this model");
    await userEvent.click(button);
    await waitFor(() => expect(posts(calls)).toHaveLength(1), SLOW);
    expect(posts(calls)[0].body).toEqual({ kind: "properties.model", project_id: "p1",
      params: { model_file: "mf-w1", copy: true, wannier_run: "w1" } });
  });

  it("a failed build from the project's run: the same run can be used again", SLOW_TEST, async () => {
    vi.stubGlobal("fetch", server([], { modelStatus: "failed" }));
    wrap(<ModelStep project={project} mem={fromRun("w2")} remember={vi.fn()} onNext={() => undefined} product="properties" />);
    const select = await screen.findByTestId("wannier-run-select", {}, SLOW);
    await waitFor(() => expect(select).toHaveValue(runLabel(RUNS[1] as any)), SLOW);
    await waitFor(() => expect(screen.getByTestId("use-wannier-run")).toHaveTextContent("Use this model"), SLOW);
    expect(screen.getByTestId("use-wannier-run")).not.toBeDisabled();
  });

  it("the project's run is not in the list: nothing chosen, said so, no button to press", SLOW_TEST, async () => {
    vi.stubGlobal("fetch", server([], { runs: [RUNS[0]] }));
    wrap(<ModelStep project={project} mem={fromRun("w2")} remember={vi.fn()} onNext={() => undefined} product="properties" />);
    expect(await screen.findByTestId("wannier-run-in-use-missing", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByTestId("wannier-run-select")).toHaveValue("");
    expect(screen.getByTestId("use-wannier-run")).toBeDisabled();
  });

  it("opened from a fit: that fit is shown and in use, the first fit of the list is not", SLOW_TEST, async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls));
    wrap(<ModelStep project={project} mem={fromFit} remember={vi.fn()} onNext={() => undefined} product="properties" />);
    const select = await screen.findByTestId("fit-select", {}, SLOW);
    await waitFor(() => expect(select).toHaveValue(fitLabel(FITS[1] as any)), SLOW);
    const button = screen.getByTestId("use-fit");
    expect(button).toHaveTextContent("In use");
    expect(button).toBeDisabled();
    await userEvent.click(select);
    await userEvent.click(await screen.findByRole("option", { name: fitLabel(FITS[0] as any), hidden: true }, SLOW));
    expect(button).toHaveTextContent("Use this fit");
    expect(button).not.toBeDisabled();
    expect(posts(calls)).toHaveLength(0);
  });
});
