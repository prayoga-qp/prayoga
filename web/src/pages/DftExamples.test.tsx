// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// "DFT - Illustrative Projects": the list (DFT ones only), one project's result and guide, "Open", and "Try this".
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import { resultLine } from "../lib/examples";
import { DftExampleDetail, DftExamplesPage } from "./DftExamples";
import { ExamplesPage } from "./Examples";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const NIO = { id: "dft-nio", order: 8, name: "NiO - DFT+U", material: "NiO, antiferromagnetic", speciality: ["DFT+U", "AFM"], summary: "s",
  code: "espresso", files: ["qe_bands.xml"], project_id: null, advanced: false, product: "dft",
  result: { gap_eV: 3.124, gap_direct: false, site_moments: [1.68, -1.68, 0, 0], total_magnetization: 0, qe_version: "7.5", seconds: 472, nprocs: 4 },
  reference: "PBE+U: 2.5-3.5 eV", check: "OK", tries: [{ id: "no-u", title: "Without U", about: "the gap nearly closes" }],
  guide: "# NiO\n\nWhy U." };
const SK = { id: "graphene-basic", order: 1, name: "Graphene-Basic", material: "Graphene", speciality: ["pz"], summary: "", code: "espresso",
  files: [], project_id: null, advanced: false, product: "skfitter" };
const ME = { id: 1, email: "a@b", name: "A", role: "user", status: "active", plan: "base", limits: { "dft.enabled": true, "dft.qe_run": false } };

function stub(calls: Call[]) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const c = { method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    if (path === "/examples") return json([SK, NIO]);
    if (path === "/examples/dft-nio") return json(NIO);
    if (path === "/me") return json(ME);
    if (path === "/examples/dft-nio/open") return json({ id: "p1" });
    if (path === "/examples/dft-nio/try/no-u") return json({ id: "p2" }, 201);
    return json({ detail: "not found" }, 404);
  }));
}
const wrap = (at: string) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route path="/examples" element={<ExamplesPage />} />
        <Route path="/dft-examples" element={<DftExamplesPage />} />
        <Route path="/dft-examples/:id" element={<DftExampleDetail />} />
        <Route path="/projects/:id" element={<div data-testid="project">project</div>} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("DFT illustrative projects", () => {
  it("result lines", () => {
    expect(resultLine(NIO.result)).toBe("gap 3.124 eV (indirect), 1.68 μB per magnetic atom");
    expect(resultLine({ gap_eV: 0, total_magnetization: 2.25 })).toBe("metal, 2.25 μB/cell");
  });

  it("each list shows its own kind", async () => {
    stub([]);
    wrap("/dft-examples");
    const t = await screen.findByTestId("dft-examples-table");
    expect(within(t).getByText("NiO - DFT+U")).toBeInTheDocument();
    expect(within(t).queryByText("Graphene-Basic")).toBeNull();
    expect(within(t).getByText(/gap 3.124 eV/)).toBeInTheDocument();
  });

  it("the Materials list leaves the DFT ones out", async () => {
    stub([]);
    wrap("/examples");
    const t = await screen.findByTestId("examples-table");
    expect(within(t).getByText("Graphene-Basic")).toBeInTheDocument();
    expect(within(t).queryByText("NiO - DFT+U")).toBeNull();
  });

  it("one project: result, guide, open, try", async () => {
    const calls: Call[] = [];
    stub(calls);
    wrap("/dft-examples/dft-nio");
    expect(await screen.findByTestId("dft-example-result")).toHaveTextContent("Reference: PBE+U: 2.5-3.5 eV · OK");
    expect(screen.getByTestId("example-guide")).toHaveTextContent("Why U.");
    expect(await screen.findByText(/running needs the Advanced plan/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "try no-u" }));
    await screen.findByTestId("project");
    expect(calls.some((c) => c.method === "POST" && c.path === "/examples/dft-nio/try/no-u")).toBe(true);
  });

  it("open as my project", async () => {
    const calls: Call[] = [];
    stub(calls);
    wrap("/dft-examples/dft-nio");
    await userEvent.click(await screen.findByTestId("open-dft-example"));
    await waitFor(() => expect(calls.some((c) => c.path === "/examples/dft-nio/open")).toBe(true));
    await screen.findByTestId("project");
  });
});
