// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// "NEGF - Illustrative Projects": the list (NEGF ones only), one project's guide, step hints and "Open", "Try this", the
// banner in a project opened from one (or made by its "try this"), and the admin tab grouping the three kinds.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import { defaultMemory } from "../lib/negf";
import { ExamplesAccessTab } from "./admin/ExamplesTab";
import { NegfExampleBanner, NegfExampleDetail, NegfExamplesPage, stepRows } from "./NegfExamples";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const AC = { id: "negf-armchair-ribbon", order: 2, name: "Armchair-Ribbon", material: "Armchair graphene ribbon, 8 dimer lines",
  speciality: ["Width rule 3p + 2"], summary: "Metallic every third width.", code: "negf", files: ["graphene_pz_model.json"],
  project_id: null, advanced: false, product: "negf", calc: "transmission", model_source: "Textbook p_z graphene",
  expect: "8 dimer lines: T = 1 at E_F", steps: { device: "The cell is re-chosen.", calc: "Run T(E)." },
  tries: [{ id: "w6", title: "6 dimer lines", about: "a gap" }], guide: "# Armchair graphene ribbon\n\nThe rule." };
const DFT = { id: "dft-c", order: 2, name: "Diamond", material: "C", speciality: [], summary: "", code: "espresso", files: [],
  project_id: null, advanced: false, product: "dft" };
const ME = { id: 1, email: "a@b", name: "A", role: "user", status: "active", plan: "base", limits: { "negf.enabled": true } };
const ROWS = [
  { id: "graphene-basic", order: 1, name: "Graphene-Basic", material: "Graphene", all_users: true, advanced: false, users: [], projects: 2, product: "skfitter" },
  { id: "dft-c", order: 2, name: "Diamond", material: "C", all_users: true, advanced: false, users: [], projects: 0, product: "dft" },
  { id: "negf-armchair-ribbon", order: 2, name: "Armchair-Ribbon", material: "ribbon", all_users: true, advanced: false, users: [], projects: 1, product: "negf" },
  { id: "wannier-iron-soc", order: 7, name: "Iron-spin-orbit-Wannier", material: "Iron", all_users: true, advanced: false, users: [], projects: 0, product: "wannier" },
];

function stub(calls: Call[]) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    calls.push({ method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (path === "/examples") return json([DFT, AC]);
    if (path === `/examples/${AC.id}`) return json(AC);
    if (path === "/me") return json(ME);
    if (path === `/examples/${AC.id}/open`) return json({ id: "p1" });
    if (path === `/examples/${AC.id}/try/w6`) return json({ id: "p2" }, 201);
    if (path === "/admin/examples") return json(ROWS);
    return json({ detail: "not found" }, 404);
  }));
}
const wrap = (ui: React.ReactNode, at = "/") => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route path="/" element={ui} />
        <Route path="/negf-examples" element={<NegfExamplesPage />} />
        <Route path="/negf-examples/:id" element={<NegfExampleDetail />} />
        <Route path="/projects/:id" element={<div data-testid="project">project</div>} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("NEGF illustrative projects", () => {
  it("lists only the NEGF ones, with their calculation and model", async () => {
    stub([]);
    wrap(null, "/negf-examples");
    const t = await screen.findByTestId("negf-examples-table");
    expect(within(t).getByText("Armchair-Ribbon")).toBeInTheDocument();
    expect(within(t).queryByText("Diamond")).toBeNull();
    expect(within(t).getByText("T(E)")).toBeInTheDocument();
    expect(within(t).getByText("Textbook p_z graphene")).toBeInTheDocument();
  });

  it("shows the guide, what it shows and the steps; opens it as my project", async () => {
    const calls: Call[] = [];
    stub(calls);
    wrap(null, `/negf-examples/${AC.id}`);
    expect(await screen.findByTestId("negf-example-expect")).toHaveTextContent("T = 1 at E_F");
    expect(screen.getByTestId("example-guide")).toHaveTextContent("The rule.");
    expect(screen.getByTestId("negf-example-steps")).toHaveTextContent("The cell is re-chosen.");
    await waitFor(() => expect(screen.getByTestId("open-negf-example")).not.toBeDisabled());
    await userEvent.click(screen.getByTestId("open-negf-example"));
    expect(await screen.findByTestId("project")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === `/examples/${AC.id}/open`)).toBe(true);
  });

  it("try this makes a new project", async () => {
    const calls: Call[] = [];
    stub(calls);
    wrap(null, `/negf-examples/${AC.id}`);
    await userEvent.click(await screen.findByRole("button", { name: "try w6" }));
    expect(await screen.findByTestId("project")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === `/examples/${AC.id}/try/w6`)).toBe(true);
  });

  it("step hints in workspace order", () => {
    expect(stepRows({ ...AC, steps: { calc: "c", model: "m" } } as never)).toEqual([["1 Model", "m"], ["5 Calculation", "c"]]);
  });

  it("the banner of an opened project and of a try", async () => {
    stub([]);
    wrap(<NegfExampleBanner project={{ settings: { example: AC.id } }} mem={defaultMemory()} />);
    await waitFor(() => expect(screen.getByTestId("negf-example-banner")).toHaveTextContent("Illustrative project: Armchair-Ribbon"));
    vi.unstubAllGlobals();
    stub([]);
    wrap(<NegfExampleBanner project={{ settings: {} }}
      mem={{ ...defaultMemory(), from_example: { id: AC.id, try: "w6", title: "6 dimer lines", about: "a gap" } }} />);
    await waitFor(() => expect(screen.getByTestId("negf-from-example")).toHaveTextContent("Armchair-Ribbon: 6 dimer lines - a gap"));
  });

  it("the admin tab groups Materials, DFT and NEGF projects", async () => {
    stub([]);
    wrap(<ExamplesAccessTab />);
    const g = await screen.findByTestId("example-group-negf");
    expect(g).toHaveTextContent("NEGF - Illustrative Projects");
    expect(within(g).getByTestId("example-access-negf-armchair-ribbon")).toHaveTextContent("· NEGF");
    expect(within(g).getByLabelText("Allow Advanced plan for Armchair-Ribbon")).toBeInTheDocument();
    expect(screen.getByTestId("example-group-dft")).toHaveTextContent("DFT - Illustrative Projects");
    expect(screen.getByTestId("example-group-skfitter")).toHaveTextContent("Tight Binding - Illustrative Projects");
    const w = screen.getByTestId("example-group-wannier");                // the Wannier projects have their own group
    expect(w).toHaveTextContent("Tight Binding · Wannier functions - Illustrative Projects");
    expect(within(w).getByTestId("example-access-wannier-iron-soc")).toHaveTextContent("· Wannier");
    expect(within(w).getByLabelText("Allow Advanced plan for Iron-spin-orbit-Wannier")).toBeInTheDocument();
  });
});
