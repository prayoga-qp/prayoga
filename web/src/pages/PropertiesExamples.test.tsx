// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// "Properties - Illustrative Projects": the list (Properties ones only, "also in Materials"), one project's
// calculations, guide, link to its Materials counterpart, "Open" and "Try this", the banner in a project opened from one
// (or made by its "try this"), the textbook model source of the Model step, and the step buttons with their notes.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import type { Job, ProjectDetail } from "../lib/api";
import { defaultPropertiesMemory } from "../lib/properties";
import registry from "./properties/fixtures/registry.json";
import { PresetSteps } from "./properties/PropertiesStep";
import { changedParams, TextbookPanel } from "./properties/TextbookPanel";
import { PropertiesExampleBanner, PropertiesExampleDetail, PropertiesExamplesPage } from "./PropertiesExamples";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const HAL = { id: "props-haldane", order: 1, name: "Haldane model", material: "Haldane model - honeycomb (textbook)",
  speciality: ["Textbook model", "Chern insulator"], summary: "A Chern insulator.", code: "properties", files: [], textbook: "haldane",
  project_id: null, advanced: false, product: "properties", model_source: "Textbook: Haldane 1988", counterpart: null,
  expect: "C = −1; σ_xy = +1 e²/h", calculations: [{ calculator: "electronic.bands", note: "a 1.04 eV gap" },
    { calculator: "geometric.chern", note: "C = −1" }],
  tries: [{ id: "phi-minus", title: "φ = −90°", about: "C = +1" }], guide: "# Haldane model\n\nThe phase diagram." };
const HBN = { ...HAL, id: "props-hbn-valley", order: 4, name: "hBN: valley Berry curvature", textbook: null, files: ["hbn_model.json"],
  counterpart: "hbn-valley", tries: [] };
const MAT = { id: "hbn-valley", order: 3, name: "hBN-Valley", material: "BN", speciality: [], summary: "", code: "espresso", files: [],
  project_id: null, advanced: false, product: "skfitter" };
const ME = { id: 1, email: "a@b", name: "A", role: "user", status: "active", plan: "base", limits: { "properties.enabled": true } };
const CAT = { haldane: { title: "Haldane model", about: "A Chern insulator.", params: {
  t2: { label: "t2", default: 0.1, unit: "eV", min: -2, max: 2, kind: "number" }, M: { label: "Mass M", default: 0, unit: "eV", min: -5, max: 5, kind: "number" } } },
  mos2_three_band: { title: "MoS2", about: "", params: { soc: { label: "SOC", default: true, unit: "", min: null, max: null, kind: "bool" } } } };

function stub(calls: Call[]) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    if (path === "/examples") return json([MAT, HAL, HBN]);
    if (path === `/examples/${HAL.id}`) return json(HAL);
    if (path === `/examples/${HBN.id}`) return json(HBN);
    if (path === `/examples/${MAT.id}`) return json(MAT);
    if (path === "/me") return json(ME);
    if (path.startsWith("/properties/registry")) return json(registry);
    if (path === "/properties/textbook") return json(CAT);
    if (path === `/examples/${HAL.id}/open` || path === `/examples/${HBN.id}/open`) return json({ id: "p1" });
    if (path === `/examples/${HAL.id}/try/phi-minus`) return json({ id: "p2" }, 201);
    if (path === "/jobs" && init?.method === "POST") return json({ id: "j1", kind: body.kind, status: "queued" }, 201);
    return json({ detail: "not found" }, 404);
  }));
}
const wrap = (ui: React.ReactNode, at = "/") => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route path="/" element={ui} />
        <Route path="/properties-examples" element={<PropertiesExamplesPage />} />
        <Route path="/properties-examples/:id" element={<PropertiesExampleDetail />} />
        <Route path="/projects/:id" element={<div data-testid="project">project</div>} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("Properties illustrative projects", () => {
  it("lists only the Properties ones, marking those also in Materials", async () => {
    stub([]);
    wrap(null, "/properties-examples");
    const t = await screen.findByTestId("properties-examples-table");
    expect(within(t).getByText("Haldane model")).toBeInTheDocument();
    expect(within(t).queryByText("hBN-Valley")).toBeNull();
    const rows = within(t).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[2]).getByText("also in Tight Binding")).toBeInTheDocument();
    expect(within(rows[1]).queryByText("also in Tight Binding")).toBeNull();
  });

  it("shows one: its calculations with what to look for, the guide, Open and Try this", async () => {
    const calls: Call[] = [];
    stub(calls);
    wrap(null, "/properties-examples/props-haldane");
    const steps = await screen.findByTestId("properties-example-steps");
    expect(await within(steps).findByText("Chern and valley Chern numbers")).toBeInTheDocument();
    expect(within(steps).getByText("C = −1")).toBeInTheDocument();
    expect(screen.getByTestId("example-guide")).toHaveTextContent("The phase diagram.");
    expect(screen.getByTestId("properties-example-expect")).toHaveTextContent("σ_xy = +1 e²/h");
    await userEvent.click(screen.getByRole("button", { name: "try phi-minus" }));
    expect(await screen.findByTestId("project")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/examples/props-haldane/try/phi-minus")).toBe(true);
  });

  it("a fitted one links to the Materials project it continues", async () => {
    stub([]);
    wrap(null, "/properties-examples/props-hbn-valley");
    const c = await screen.findByTestId("properties-example-counterpart");
    await waitFor(() => expect(within(c).getByRole("link", { name: "hBN-Valley" })).toHaveAttribute("href", "/m/tight-binding/examples/hbn-valley"));
    await userEvent.click(await screen.findByTestId("open-properties-example"));
    expect(await screen.findByTestId("project")).toBeInTheDocument();
  });

  it("an opened project's banner: its guide and tries", async () => {
    stub([]);
    wrap(<PropertiesExampleBanner project={{ settings: { example: "props-haldane" } }} mem={defaultPropertiesMemory()} />);
    const b = await screen.findByTestId("properties-example-banner");
    await waitFor(() => expect(b).toHaveTextContent("Illustrative project: Haldane model"));
    expect(b).toHaveTextContent("Try this (1)");
  });

  it("a try's banner", async () => {
    stub([]);
    const mem = { ...defaultPropertiesMemory(), from_example: { id: "props-haldane", try: "phi-minus", title: "φ = −90°", about: "C = +1" } };
    wrap(<PropertiesExampleBanner project={{ settings: { continued_from: "props-haldane" } }} mem={mem} />);
    const b = await screen.findByTestId("properties-from-example");
    expect(b).toHaveTextContent("φ = −90° - C = +1");
    await waitFor(() => expect(b).toHaveTextContent("Haldane model"));
  });

  it("a project continuing a Materials one has no gallery banner", () => {
    stub([]);
    wrap(<PropertiesExampleBanner project={{ settings: { continued_from: "hbn-valley" } }} mem={defaultPropertiesMemory()} />);
    expect(screen.queryByTestId("properties-example-banner")).toBeNull();
    expect(screen.queryByTestId("properties-from-example")).toBeNull();
  });
});

describe("the step buttons", () => {
  const calcs = registry.calculators as any;
  it("an illustrative project's calculations show what to look for", async () => {
    const preset = { kind: "example" as const, example: "props-haldane", name: "Haldane model", what: "", calculations: [
      { calculator: "electronic.bands", inputs: {}, note: "a 1.04 eV gap" }, { calculator: "geometric.chern", inputs: {}, note: "C = −1" }] };
    const pick = vi.fn();
    render(<MantineProvider><MemoryRouter><PresetSteps preset={preset} calcs={calcs} current="geometric.chern" onPick={pick} /></MemoryRouter></MantineProvider>);
    expect(screen.getByTestId("preset")).toHaveTextContent("The calculations of Haldane model, in order");
    expect(screen.getByTestId("preset-note")).toHaveTextContent("Look for: C = −1");
    await userEvent.click(screen.getByRole("button", { name: "1. Band structure" }));
    expect(pick).toHaveBeenCalledWith("electronic.bands");
  });
  it("a continued Materials project links to its Properties illustrative project", () => {
    const preset = { example: "hbn-valley", name: "hBN-Valley", what: "the map", counterpart: "props-hbn-valley",
      calculations: [{ calculator: "geometric.chern", inputs: {} }] };
    render(<MantineProvider><MemoryRouter><PresetSteps preset={preset} calcs={calcs} onPick={() => undefined} /></MemoryRouter></MantineProvider>);
    expect(screen.getByTestId("preset")).toHaveTextContent("hBN-Valley continues here: the map.");
    expect(screen.getByRole("link", { name: "the Properties illustrative project" })).toHaveAttribute("href", "/m/properties/examples/props-hbn-valley");
  });
});

describe("the textbook model source", () => {
  it("sends only the changed parameters", () => {
    expect(changedParams(CAT.haldane as any, { t2: 0.1, M: 0.3 })).toEqual({ M: 0.3 });
    expect(changedParams(CAT.mos2_three_band as any, { soc: false })).toEqual({ soc: false });
  });
  it("builds a model with a properties.model job", async () => {
    const calls: Call[] = [];
    stub(calls);
    const started = vi.fn();
    const project = { id: "p1", name: "tb", product: "properties", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;
    render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <TextbookPanel project={project} mem={defaultPropertiesMemory()} started={started} /></QueryClientProvider></MantineProvider>);
    const mass = await screen.findByLabelText("Mass M (eV)");
    await userEvent.clear(mass);
    await userEvent.type(mass, "0.3");
    await userEvent.click(screen.getByTestId("textbook-build"));
    await waitFor(() => expect(started).toHaveBeenCalled());
    expect(calls.find((c) => c.path === "/jobs")!.body).toEqual({ kind: "properties.model", project_id: "p1",
      params: { textbook: { name: "haldane", params: { M: 0.3 } } } });
    expect(started.mock.calls[0][1]).toEqual({ kind: "textbook", name: "haldane", title: "Haldane model", params: { M: 0.3 } });
    expect((started.mock.calls[0][0] as Job).kind).toBe("properties.model");
  });
});
