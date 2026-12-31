// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactNode } from "react";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import { defaultPropertiesMemory, type PropertiesMemory } from "../../lib/properties";
import haldane from "./fixtures/haldane.json";
import registry from "./fixtures/registry.json";
import { PropertiesStep } from "./PropertiesStep";
import { PropertyResultView } from "./PropertyResultView";

vi.mock("../../components/Plot", () => ({ Plot: () => null }));          // Plotly needs a real browser

type Call = { method: string; path: string; body: any };
const job = (id: string, kind: string, extra: Record<string, unknown> = {}) => ({ id, kind, status: "queued", queue: "default", progress: 0,
  message: "", metric: null, error: "", time_limit_s: 600, cpu_seconds: 0, created_at: "", started_at: null, finished_at: null,
  owner_id: 1, product: "properties", project_id: "p1", ...extra });

function server(calls: Call[], reg: unknown = registry) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path.startsWith("/properties/registry")) return json(reg);
    if (path === "/properties/check") return json({ model: { formula: "C2" }, name: "haldane_model.json", eligible: haldane.eligible,
      calculations: (body.calculations ?? []).map((c: any) => ({ calculator: c.calculator, issues: [], refused: null,
        cost: { kpoints: 576, matrix: 2, seconds: 0.02 } })) });
    if (path === "/jobs" && init?.method === "POST") return json(job("j1", body.kind), 201);
    if (path.startsWith("/jobs/")) return json(job("j1", "properties.electronic"));
    return json({ detail: "not found" }, 404);
  });
}

function wrap(node: ReactNode) {
  render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}
  </QueryClientProvider></MantineProvider>);
}
const project = { id: "p1", name: "Haldane", product: "properties", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;

describe("Properties workspace", () => {
  it("lists the calculators, greys the ones the model does not suit, and runs one", async () => {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", server(calls));
    const remember = vi.fn();
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "electronic", calculator: "electronic.dos" };
    wrap(<PropertiesStep project={project} mem={mem} update={() => undefined} remember={remember} onBack={() => undefined} />);
    expect(await screen.findByText("Density of states")).toBeInTheDocument();
    expect(within(screen.getByTestId("calculators")).getByText("Effective masses")).toBeInTheDocument();
    expect(await screen.findByTestId("cost")).toHaveTextContent("576 k-points · 2 orbitals");
    const run = screen.getByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(remember).toHaveBeenCalledWith({ prop_jobs: { "electronic.dos": "j1" } }));
    const post = calls.find((c) => c.path === "/jobs" && c.method === "POST")!;
    expect(post.body).toEqual({ kind: "properties.electronic", project_id: "p1",
      params: { model_file: "mf1", calculations: [{ calculator: "electronic.dos", inputs: {} }] } });
  });

  it("shows every family in a narrow column (five families, 360 px): all there, whole, each one a click away", async () => {
    const reg = { ...registry, families: registry.families.map((f) => ({ ...f, installed: true, allowed: true })) };
    expect(reg.families).toHaveLength(5);
    vi.stubGlobal("fetch", server([], reg));
    const update = vi.fn();
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "electronic", calculator: "electronic.dos" };
    render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <div style={{ width: 360 }}><PropertiesStep project={project} mem={mem} update={update} remember={() => undefined}
        onBack={() => undefined} /></div></QueryClientProvider></MantineProvider>);
    const group = await screen.findByTestId("family", {}, { timeout: 5000 });
    await waitFor(() => expect(within(group).getAllByRole("radio")).toHaveLength(5), { timeout: 5000 });   // the registry loaded
    const radios = within(group).getAllByRole("radio");
    expect(radios.map((r) => r.textContent)).toEqual(reg.families.map((f) => f.title));
    expect(group.getAttribute("style") ?? "").toMatch(/--group-wrap:\s*wrap/);
    for (const f of reg.families) {
      const r = within(group).getByRole("radio", { name: f.title });
      expect(r).toBeVisible();
      await userEvent.click(r);
      expect(update.mock.calls.at(-1)![0]).toMatchObject({ family: f.id });
    }
    expect(screen.queryByText(/^Coming:/)).toBeNull();                       // nothing left out
  });

  it("refuses a family the plan does not include", async () => {
    vi.stubGlobal("fetch", server([]));
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric", calculator: "geometric.shc" };
    wrap(<PropertiesStep project={project} mem={mem} update={() => undefined} remember={() => undefined} onBack={() => undefined} />);
    expect(await screen.findByText("This family of properties is not included in your plan.")).toBeInTheDocument();
    await waitFor(() => expect(within(screen.getByTestId("calc-geometric.shc")).getByText("not for this model")).toBeInTheDocument());
    expect(within(screen.getByTestId("calc-geometric.chern")).queryByText("not for this model")).toBeNull();   // no spin, but 2D
    expect(screen.getByRole("button", { name: "Run" })).toBeDisabled();
  });

  it("shows and sends only the inputs the chosen engine uses", async () => {
    const calls: Call[] = [];
    const skips = { postw90: ["bands", "refine", "refine_threshold", "refine_levels", "degen_thresh"] };
    const reg = { ...registry, families: registry.families.map((f) => ({ ...f, allowed: f.installed })),
      engines: { ...registry.engines, postw90: { ok: true, title: "postw90.x", version: "3.1.0", message: "" } },
      calculators: registry.calculators.map((c) => c.id === "geometric.ahc"
        ? { ...c, engines: ["native", "wannierberri", "postw90"], engine_skips: skips } : c) };
    vi.stubGlobal("fetch", server(calls, reg));
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric", calculator: "geometric.ahc",
      engines: { "geometric.ahc": "postw90" }, inputs: { "geometric.ahc": { smearing: 0.05, refine_levels: 5, bands: "occupied" } } };
    wrap(<PropertiesStep project={project} mem={mem} update={vi.fn()} remember={() => undefined} onBack={() => undefined} />);
    const form = await screen.findByTestId("property-form");
    expect(within(form).getByText("kT")).toBeInTheDocument();
    expect(within(form).queryByText("Bands")).toBeNull();                       // postw90 does not use them
    expect(within(form).queryByText(/advanced inputs/)).toBeNull();
    await waitFor(() => expect(calls.some((c) => c.path === "/properties/check" && c.body.calculations[0].engine === "postw90")).toBe(true));
    expect(calls.filter((c) => c.path === "/properties/check").every((c) => !("refine_levels" in c.body.calculations[0].inputs))).toBe(true);
    const run = screen.getByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.path === "/jobs" && c.method === "POST")!.body.params.calculations)
      .toEqual([{ calculator: "geometric.ahc", inputs: { smearing: 0.05 }, engine: "postw90" }]);
  });

  it("keeps every input for the native engine", async () => {
    const calls: Call[] = [];
    const reg = { ...registry, families: registry.families.map((f) => ({ ...f, allowed: f.installed })),
      calculators: registry.calculators.map((c) => c.id === "geometric.ahc"
        ? { ...c, engine_skips: { postw90: ["bands", "refine", "refine_threshold", "refine_levels", "degen_thresh"] } } : c) };
    vi.stubGlobal("fetch", server(calls, reg));
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric", calculator: "geometric.ahc",
      inputs: { "geometric.ahc": { refine_levels: 5 } } };
    wrap(<PropertiesStep project={project} mem={mem} update={vi.fn()} remember={() => undefined} onBack={() => undefined} />);
    const form = await screen.findByTestId("property-form");
    expect(within(form).getByText("Bands")).toBeInTheDocument();
    expect(within(form).getByText("Show advanced inputs (4)")).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.path === "/properties/check" && c.body.calculations[0].inputs.refine_levels === 5)).toBe(true));
  });

  it("offers WannierBerri where a calculator has it, and sends the engine", async () => {
    const calls: Call[] = [];
    const reg = { ...registry, families: registry.families.map((f) => ({ ...f, allowed: f.installed })) };
    vi.stubGlobal("fetch", server(calls, reg));
    let mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric", calculator: "geometric.ahc" };
    const update = vi.fn((m: Partial<PropertiesMemory>) => { mem = { ...mem, ...m }; });
    wrap(<PropertiesStep project={project} mem={{ ...mem, engines: { "geometric.ahc": "wannierberri" } }} update={update}
      remember={() => undefined} onBack={() => undefined} />);
    const sel = await screen.findByTestId("engine");
    expect(sel).toHaveTextContent("WannierBerri 1.8.0");
    expect(screen.getByTestId("engine-note")).toHaveTextContent("cannot be stopped");
    await waitFor(() => expect(calls.some((c) => c.path === "/properties/check" && c.body.calculations[0].engine === "wannierberri")).toBe(true));
    const run = screen.getByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.path === "/jobs" && c.method === "POST")!.body.params.calculations)
      .toEqual([{ calculator: "geometric.ahc", inputs: {}, engine: "wannierberri" }]);
    await userEvent.click(within(sel).getByText("Native"));
    expect(update).toHaveBeenCalledWith({ engines: { "geometric.ahc": "native" } });
  });

  it("falls back to native when WannierBerri is missing", async () => {
    const calls: Call[] = [];
    const reg = { ...registry, engines: { ...registry.engines, wannierberri: { ok: false, title: "WannierBerri", message: "Properties needs WannierBerri 1.5 or later." } } };
    vi.stubGlobal("fetch", server(calls, reg));
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric", calculator: "geometric.berry_curvature",
      engines: { "geometric.berry_curvature": "wannierberri" } };
    wrap(<PropertiesStep project={project} mem={mem} update={() => undefined} remember={() => undefined} onBack={() => undefined} />);
    const sel = await screen.findByTestId("engine");
    expect(within(sel).getByRole("radio", { name: "WannierBerri" })).toBeDisabled();
    expect(screen.queryByTestId("engine-note")).toBeNull();
    await waitFor(() => expect(calls.some((c) => c.path === "/properties/check")).toBe(true));
    expect(calls.filter((c) => c.path === "/properties/check").every((c) => !("engine" in c.body.calculations[0]))).toBe(true);
  });

  it("continues an illustrative project: its calculations a click away, their inputs filled in", async () => {
    const calls: Call[] = [];
    const reg = { ...registry, families: registry.families.map((f) => ({ ...f, allowed: f.installed })) };
    vi.stubGlobal("fetch", server(calls, reg));
    const preset = { example: "hbn-valley", name: "hBN-Valley", what: "the Berry curvature map, Wilson loops and valley Chern numbers",
      calculations: [{ calculator: "geometric.berry_curvature", inputs: { mode: "map", nk: 120 } }, { calculator: "geometric.wilson", inputs: {} },
        { calculator: "geometric.chern", inputs: { nk: 120 } }] };
    const update = vi.fn();
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric", calculator: "geometric.berry_curvature",
      inputs: { "geometric.berry_curvature": { mode: "map", nk: 120 }, "geometric.chern": { nk: 120 } }, preset };
    wrap(<PropertiesStep project={project} mem={mem} update={update} remember={() => undefined} onBack={() => undefined} />);
    const banner = await screen.findByTestId("preset");
    expect(banner).toHaveTextContent("hBN-Valley continues here: the Berry curvature map");
    expect(await within(banner).findByRole("button", { name: "1. Berry curvature" })).toBeInTheDocument();
    await userEvent.click(within(banner).getByRole("button", { name: "3. Chern and valley Chern numbers" }));
    expect(update).toHaveBeenCalledWith({ family: "geometric", calculator: "geometric.chern" });
    await waitFor(() => expect(calls.some((c) => c.path === "/properties/check" &&
      JSON.stringify(c.body.calculations[0]) === JSON.stringify({ calculator: "geometric.berry_curvature", inputs: { mode: "map", nk: 120 } }))).toBe(true));
  });

  it("a run with several results (a recipe part: AHC and SHC in one job) shows each one, picked by the user", async () => {
    const reg = { ...registry, families: registry.families.map((f) => ({ ...f, allowed: f.installed })) };
    const as = (id: string, title: string, summary: [string, string][], note: string) =>
      ({ ...(haldane.dos as any), calculator: { id, title, version: 1, family: "geometric" }, engine: "wannierberri",
         summary, notes: [note], warnings: [] });
    const ahc = as("geometric.ahc", "Anomalous Hall conductivity", [["σ_yz at E_F", "-0.01208 S/cm"]], "AHC note");
    const shc = as("geometric.shc", "Spin Hall conductivity", [["σ^z_xy at E_F", "87.63 (ħ/e) S/cm"]], "SHC note");
    const params = { model_file: "mf1", calculations: [
      { calculator: "geometric.ahc", engine: "wannierberri", inputs: { mesh: [48, 48, 12] } },
      { calculator: "geometric.shc", engine: "wannierberri", inputs: { mesh: [48, 48, 12] } }] };
    const g1 = job("g1", "properties.geometric", { status: "succeeded", progress: 1, params,
      result: { results: [ahc, shc], export_file: "zip1" } });
    const base = server([], reg);
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) =>
      url.replace(/^\/api/, "").startsWith("/jobs/g1")
        ? new Response(JSON.stringify(g1), { status: 200, headers: { "Content-Type": "application/json" } })
        : base(url, init)));
    const remember = vi.fn();
    const withRun = { ...project, jobs: [g1] } as unknown as ProjectDetail;
    // the SHC calculator chosen on the left, the run remembered under it: the SHC result is shown, with its own badge
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric", calculator: "geometric.shc",
      prop_jobs: { "geometric.shc": "g1" } };
    wrap(<PropertiesStep project={withRun} mem={mem} update={vi.fn()} remember={remember} onBack={() => undefined} />);
    const pick = await screen.findByTestId("result-pick", {}, { timeout: 5000 });
    expect(within(pick).getAllByRole("radio").map((r) => r.closest("label")?.textContent ?? r.parentElement?.textContent))
      .toHaveLength(2);
    expect(screen.getByTestId("result-calculator")).toHaveTextContent("Spin Hall conductivity");
    expect(screen.getByTestId("result-summary")).toHaveTextContent("87.63");
    expect(screen.getByTestId("result-count")).toHaveTextContent("2 results");
    await userEvent.click(within(pick).getByRole("radio", { name: /1\. Anomalous Hall/ }));     // the other one
    expect(screen.getByTestId("result-calculator")).toHaveTextContent("Anomalous Hall conductivity");
    expect(screen.getByTestId("result-summary")).toHaveTextContent("-0.01208");
    expect(screen.getByTestId("result-summary")).not.toHaveTextContent("87.63");
    // "Show" on the run in the list: stays on SHC (the run has it) and remembers the run for both its calculators
    const runs = screen.getByText("Runs in this project").closest("div")!.parentElement!;
    await userEvent.click(await within(runs).findByRole("button", { name: /Show/ }));
    expect(remember).toHaveBeenLastCalledWith({ calculator: "geometric.shc",
      prop_jobs: { "geometric.ahc": "g1", "geometric.shc": "g1" } });
    expect(screen.getByTestId("result-calculator")).toHaveTextContent("Spin Hall conductivity");
  });

  it("shows a result with its summary", () => {
    wrap(<PropertyResultView r={haldane.dos as any} />);
    expect(screen.getByTestId("result-summary")).toHaveTextContent("electrons per cell below E_F");
    expect(screen.getByRole("tab", { name: /Electrons per cell/ })).toBeInTheDocument();
  });
});
// NumberField (21 Dec 2026): a number typed keystroke by keystroke reaches the request as typed (1e-12 stayed 0.12)
describe("Properties: kT typed as 2.5e-2", () => {
  it("reaches the job as 0.025", async () => {
    const calls: Call[] = [];
    const reg = { ...registry, families: registry.families.map((f) => ({ ...f, allowed: f.installed })) };
    vi.stubGlobal("fetch", server(calls, reg));
    function Harness() {
      const [mem, setMem] = useState<PropertiesMemory>({ ...defaultPropertiesMemory(), model_file: "mf1", family: "geometric",
        calculator: "geometric.ahc", inputs: { "geometric.ahc": { smearing: 0.05 } } });
      const merge = (m: Partial<PropertiesMemory>) => setMem((x) => ({ ...x, ...m }));
      return <PropertiesStep project={project} mem={mem} update={merge} remember={merge} onBack={() => undefined} />;
    }
    wrap(<Harness />);
    const form = await screen.findByTestId("property-form");
    const field = within(form).getByRole("textbox", { name: "kT" }) as HTMLInputElement;
    await userEvent.clear(field);
    await userEvent.type(field, "2.5e-2");
    expect(field.value).toBe("2.5e-2");
    const run = screen.getByRole("button", { name: "Run" });
    await waitFor(() => expect(run).not.toBeDisabled());
    await userEvent.click(run);
    await waitFor(() => expect(calls.some((c) => c.path === "/jobs" && c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.path === "/jobs" && c.method === "POST")!.body.params.calculations[0].inputs.smearing).toBe(0.025);
  });
});
