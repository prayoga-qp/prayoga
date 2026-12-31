// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The module pages: the left menu (modules instead of the illustrative-project pages), Home's module cards in the
// workflow order, a module's home page (its projects, "New project" for that module, illustrative projects, the
// families of Properties from the registry), the galleries under their module and the old addresses; the modules that
// left PRAYOGA (Spin-Valley Qubits, QTetris) go to Home.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { vi } from "vitest";
import { ModuleExamples, OldExample } from "../App";
import { navSections } from "../components/Layout";
import { displayProductName, exampleLink, MODULES, retiredModule } from "../lib/modules";
import { Home } from "./Home";
import { ModuleHome } from "./ModuleHome";
import registry from "./properties/fixtures/registry.json";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const ME = { id: 1, email: "a@b", name: "Asha Rao", role: "user", status: "active", plan: "base", plan_name: "Base",
  limits: { "properties.enabled": true, "skfitter.enabled": true, "negf.enabled": false, "storage.max_projects": 20 },
  usage: { projects: 3, files: 4, storage_mb: 1, jobs_active: 0, jobs_today: 1, cpu_hours_month: 2.1 } };
const PROJECTS = [
  { id: "p1", product: "properties", name: "Graphene QAH", settings: {}, created_at: "2026-10-01T10:00:00Z", updated_at: "2026-10-08T10:00:00Z" },
  { id: "p2", product: "skfitter", name: "Graphene fit", settings: {}, created_at: "2026-10-01T10:00:00Z", updated_at: "2026-10-07T10:00:00Z" },
  { id: "p3", product: "properties", name: "Haldane", settings: {}, created_at: "2026-10-01T10:00:00Z", updated_at: "2026-10-06T10:00:00Z" },
];
const JOBS = [{ id: "j1", kind: "properties.geometric", product: "properties", project_id: "p1", status: "done", progress: 1,
  message: "", metric: null, error: "", queue: "", time_limit_s: 60, cpu_seconds: 3, created_at: "2026-10-08T10:00:00Z" }];
const EXAMPLES = [
  { id: "graphene-basic", order: 1, name: "Graphene-Basic", material: "Graphene", speciality: ["VASP"], summary: "", code: "vasp", files: [], project_id: null, advanced: false, product: "skfitter" },
  { id: "props-haldane", order: 1, name: "Haldane model", material: "Haldane (textbook)", speciality: ["Chern insulator"], summary: "", code: "properties", files: [], project_id: null, advanced: false, product: "properties" },
  { id: "props-kane-mele", order: 2, name: "Kane-Mele model", material: "Kane-Mele (textbook)", speciality: ["QSH"], summary: "", code: "properties", files: [], project_id: null, advanced: false, product: "properties" },
  { id: "dft-si", order: 1, name: "Silicon", material: "Si", speciality: [], summary: "", code: "espresso", files: [], project_id: null, advanced: false, product: "dft" },
];
const REG = { products: [{ key: "properties", name: "Properties" }, { key: "skfitter", name: "Tight Binding" }],
  job_kinds: [{ key: "properties.geometric", product: "properties", label: "Properties: Berry phase" }], limits: [] };

function stub(calls: Call[]) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    if (path === "/me") return json(ME);
    if (path === "/registry") return json(REG);
    if (path === "/projects" && init?.method === "POST") return json({ id: "p9", ...body }, 201);
    if (path === "/projects") return json(PROJECTS);
    if (path.startsWith("/jobs")) return json(JOBS);
    if (path === "/examples") return json(EXAMPLES);
    if (path.startsWith("/properties/registry")) return json(registry);
    return json({ detail: "not found" }, 404);
  }));
}
function Where() { return <div data-testid="where">{useLocation().pathname}</div>; }
const wrap = (at: string) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/m/:slug" element={<ModuleHome />} />
        <Route path="/m/:slug/examples" element={<><ModuleExamples /><Where /></>} />
        <Route path="/m/:slug/examples/:id" element={<Where />} />
        <Route path="/examples/:id" element={<OldExample slug="tight-binding" />} />
        <Route path="/projects/:id" element={<div data-testid="project">project</div>} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("the module registry", () => {
  it("shows the modules in the workflow order with their display names, colours in rainbow order", () => {
    expect(MODULES.map((m) => m.name)).toEqual(["DFT", "Tight Binding", "Properties", "NEGF Transport"]);
    expect(MODULES.map((m) => m.color)).toEqual(["#862e9c", "#4c3fd6", "#1c7ed6", "#2f9e44"]);
    expect(displayProductName("skfitter")).toBe("Tight Binding");          // display only: the product key stays
    expect(displayProductName("transport")).toBe("Spin-Valley Qubits (Quantum Transport)");   // retired: still named
    expect(retiredModule("transport.compute")).toBe("Spin-Valley Qubits (Quantum Transport)");
    expect(retiredModule("skfitter.fit")).toBeUndefined();
    expect(exampleLink("skfitter", "hbn-valley")).toBe("/m/tight-binding/examples/hbn-valley");
    expect(exampleLink("properties")).toBe("/m/properties/examples");
  });

  it("the left menu lists the modules (with project counts), not the illustrative-project pages", () => {
    const secs = navSections(PROJECTS as any, false);
    expect(secs.map((s) => s.title)).toEqual([undefined, "Modules", "My work", "Help"]);
    const mods = secs[1].items;
    expect(mods.map((i) => i.to)).toEqual(["/m/dft", "/m/tight-binding", "/m/properties", "/m/negf"]);
    expect(mods.find((i) => i.label === "Properties")?.count).toBe(2);
    expect(secs.flatMap((s) => s.items).some((i) => /Illustrative/.test(i.label))).toBe(false);
    expect(secs[2].items[0]).toMatchObject({ to: "/projects", count: 3 });
    expect(navSections(undefined, true)[3].items.map((i) => i.label)).toContain("Admin");
  });
});

describe("Home", () => {
  it("has a card per module, each opening its home page, and the projects to continue", async () => {
    stub([]);
    wrap("/");
    expect(await screen.findByText("Welcome, Asha")).toBeInTheDocument();
    for (const m of MODULES) expect(screen.getByTestId(`module-card-${m.slug}`)).toHaveAttribute("href", `/m/${m.slug}`);
    await waitFor(() => expect(screen.getByTestId("module-card-properties")).toHaveTextContent("2 projects · 2 illustrative"));
    expect(screen.getByTestId("module-card-tight-binding")).toHaveTextContent("Wannier functions");
    expect(screen.getByTestId("module-card-tight-binding")).not.toHaveTextContent("Wannier functions · coming");
    expect(screen.queryByTestId("module-card-spin-valley-qubits")).toBeNull();
    expect(screen.queryByTestId("module-card-qtetris")).toBeNull();
    const recent = await screen.findByTestId("recent-projects");
    const rows = within(recent).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("Graphene QAH");
    expect(within(rows[0]).getByRole("link", { name: "Properties" })).toHaveAttribute("href", "/m/properties");
    await waitFor(() => expect(rows[0]).toHaveTextContent("Properties: Berry phase"));
    expect(within(rows[1]).getByRole("link", { name: "Tight Binding" })).toHaveAttribute("href", "/m/tight-binding");
    expect(screen.getByRole("link", { name: "Haldane model" })).toHaveAttribute("href", "/m/properties/examples/props-haldane");
  });
});

describe("a module's home page", () => {
  it("Properties: my projects first, New project for this module, the families from the registry, the gallery", async () => {
    const calls: Call[] = [];
    stub(calls);
    wrap("/m/properties");
    const page = await screen.findByTestId("module-home-properties");
    expect(within(page).getByRole("heading", { name: "Properties" })).toBeInTheDocument();
    const table = await screen.findByTestId("module-projects");
    expect(within(table).getAllByRole("row").slice(1).map((r) => r.textContent)).toEqual([
      expect.stringContaining("Graphene QAH"), expect.stringContaining("Haldane")]);
    expect(within(page).queryByText("Graphene fit")).toBeNull();                       // a Tight Binding project
    await waitFor(() => expect(screen.getAllByTestId("submodule")).toHaveLength(5));
    const subs = screen.getAllByTestId("submodule");
    expect(subs[1]).toHaveTextContent("Berry phase and topology");
    expect(subs[1]).toHaveTextContent("available");
    expect(subs[1]).toHaveTextContent("Anomalous Hall conductivity");
    expect(subs[2]).toHaveTextContent("coming");
    expect(screen.getByTestId("module-questions")).toHaveTextContent("Chern");
    expect(screen.getByRole("link", { name: "Illustrative projects (2)" })).toHaveAttribute("href", "/m/properties/examples");
    expect(screen.getAllByTestId("module-example")[0]).toHaveAttribute("href", "/m/properties/examples/props-haldane");
    expect(screen.getByRole("link", { name: "Tight Binding" })).toHaveAttribute("href", "/m/tight-binding");   // works with

    await userEvent.click(screen.getByRole("button", { name: "+ New Properties project" }));
    expect(await screen.findByText("New Properties project")).toBeInTheDocument();
    expect(screen.queryByLabelText("Module")).toBeNull();                                // no module to choose
    await userEvent.type(screen.getByLabelText(/Name/), "My Chern");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/projects"
      && c.body.product === "properties" && c.body.name === "My Chern")).toBe(true));
    expect(await screen.findByTestId("project")).toBeInTheDocument();
  });

  it("Tight Binding shows its two sub-modules, Slater-Koster and Wannier functions, each with its New project", async () => {
    stub([]);
    wrap("/m/tight-binding");
    await screen.findByTestId("module-home-tight-binding");
    const subs = screen.getAllByTestId("submodule");
    expect(subs.map((s) => s.textContent)).toEqual([expect.stringMatching(/^Slater-Koster.*available/), expect.stringMatching(/^Wannier functions.*available/)]);
    expect(screen.getByRole("button", { name: "+ New Slater-Koster project" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ New Wannier functions project" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Tight Binding" }).parentElement).toHaveTextContent("Slater-Koster");
  });

  it("NEGF off the plan: New project is disabled", async () => {
    stub([]);
    wrap("/m/negf");
    await screen.findByTestId("module-home-negf");
    await waitFor(() => expect(screen.getByRole("button", { name: "+ New NEGF Transport project" })).toBeDisabled());
  });

  it("the modules that left PRAYOGA go to Home", async () => {
    for (const at of ["/m/qtetris", "/m/spin-valley-qubits/examples"]) {
      stub([]);
      const { unmount } = wrap(at);
      expect(await screen.findByText("Welcome, Asha")).toBeInTheDocument();
      unmount();
    }
  });

  it("an old illustrative-project address goes to the project under its module", async () => {
    stub([]);
    wrap("/examples/hbn-valley");
    expect(await screen.findByTestId("where")).toHaveTextContent("/m/tight-binding/examples/hbn-valley");
  });

  it("the gallery sits under the module's trail", async () => {
    stub([]);
    wrap("/m/properties/examples");
    const crumbs = await screen.findByTestId("crumbs");
    expect(within(crumbs).getByRole("link", { name: "Properties" })).toHaveAttribute("href", "/m/properties");
    expect(crumbs).toHaveTextContent("Illustrative projects");
  });
});
