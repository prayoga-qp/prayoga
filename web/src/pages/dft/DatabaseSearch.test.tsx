// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// "Database" in the DFT module: the databases the server offers, a search, taking an entry (read like a structure file,
// with where it came from), a user's own Materials Project key for the project, and the admin's key in the Admin console.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { ServicesTab } from "../admin/ServicesTab";
import { StructureImport } from "./StructureTools";

const INFO = { format: "cif", filename: "cod-9009008.cif", formula: "CeO2", spacegroup: { symbol: "Fm-3m", number: 225 }, cell: "primitive",
  atoms: { file: 12, primitive: 3, conventional: 12, used: 3 }, abc: [3.826, 3.826, 3.826], angles: [60, 60, 60], vacuum_axes: [],
  vacuum_gap: null, dimensionality: "3D", path_labels: ["G", "X"], kmesh: [11, 11, 11], missing_pseudos: [], warnings: [], notes: [] };
const ROWS = [
  { id: "9009008", formula: "CeO2", name: "Cerianite-(Ce)", spacegroup: "F m -3 m (225)", abc: [5.411, 5.411, 5.411], angles: [90, 90, 90],
    nsites: null, detail: "Wyckoff, Crystal Structures, 2004", temperature_K: null, usable: true, problem: null,
    url: "https://www.crystallography.net/cod/9009008.html" },
  { id: "1000001", formula: "CeO2", name: "", spacegroup: "F m -3 m (225)", abc: null, angles: null, nsites: null, detail: "", usable: false,
    problem: "partial occupancies (disorder)", url: null },
];
type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });

function databases(mp: { available: boolean; key: string | null }, ownKey = false) {
  return { databases: [
    { id: "cod", name: "Crystallography Open Database", available: true, about: "Experimental crystal structures." },
    { id: "optimade", name: "OPTIMADE", available: true, providers: ["Alexandria (PBE)", "OQMD"], about: "Computed structures." },
    { id: "mp", name: "Materials Project", enabled: true, about: "Computed, with an API key.", ...mp },
  ], project_key: ownKey ? { stored: true, hint: "…cdef", readable: true } : { stored: false } };
}

function stub(calls: Call[], handle: (c: Call) => Response | null) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    return handle(c) ?? json({ detail: "not found" }, 404);
  }));
}

const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);

afterEach(() => vi.unstubAllGlobals());

describe("DFT module: structure databases", () => {
  it("searches the COD and takes an entry like a structure file", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path.startsWith("/dft/databases?")) return json(databases({ available: false, key: null }));
      if (c.path === "/dft/databases/search") return json({ total: 2, results: ROWS });
      if (c.path === "/dft/databases/fetch") return json({ filename: "cod-9009008.cif", text: "data_x\n_cell_length_a 5.4\n",
        source: { database: "cod", id: "9009008", url: "https://www.crystallography.net/cod/9009008.html", label: "COD 9009008" } });
      if (c.path === "/dft/structure/read") return json({ recipe: { name: "CeO2 (Fm-3m)" }, yaml: "", info: INFO });
      return null;
    });
    const onLoad = vi.fn();
    wrap(<StructureImport mode="database" projectId="d1" saved={undefined} onLoad={onLoad} onError={vi.fn()} />);
    const select = await screen.findByRole("textbox", { name: "Database" });
    await waitFor(() => expect(select).toHaveValue("Crystallography Open Database"));
    await userEvent.click(select);
    const options = screen.getAllByRole("option", { hidden: true }).map((o) => o.textContent);
    expect(options).toEqual(["Crystallography Open Database", "OPTIMADE"]);          // no Materials Project without a key
    await userEvent.keyboard("{Escape}");
    expect(screen.getByText(/Search the Materials Project with your own API key/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Name" })).toBeInTheDocument();             // a name: the COD only

    await userEvent.type(screen.getByLabelText("Search for"), "CeO2{Enter}");
    const results = await screen.findByTestId("db-results");
    expect(calls.find((c) => c.path === "/dft/databases/search")!.body).toEqual(
      { database: "cod", provider: null, project_id: "d1", kind: "formula", value: "CeO2", only: true });
    expect(results).toHaveTextContent("Cerianite-(Ce) · Wyckoff, Crystal Structures, 2004 · a, b, c = 5.411, 5.411, 5.411 Å");
    expect(within(results).getByRole("button", { name: "use 1000001" })).toBeDisabled();       // disorder
    await userEvent.click(within(results).getByRole("button", { name: "use 9009008" }));
    await waitFor(() => expect(onLoad).toHaveBeenCalledTimes(1));
    expect(calls.find((c) => c.path === "/dft/databases/fetch")!.body).toEqual(
      { database: "cod", provider: null, project_id: "d1", id: "9009008" });
    expect(calls.find((c) => c.path === "/dft/structure/read")!.body).toMatchObject(
      { filename: "cod-9009008.cif", cell: "primitive", source: "COD 9009008" });
    expect(onLoad.mock.calls[0][1]).toMatchObject({ name: "cod-9009008.cif", source: { database: "cod", label: "COD 9009008" } });
    expect(await screen.findByTestId("structure-source")).toHaveTextContent("Structure: COD 9009008");
    expect(screen.getByText("As in the database (12)")).toBeInTheDocument();
  });

  it("searches an OPTIMADE provider", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path.startsWith("/dft/databases?")) return json(databases({ available: false, key: null }));
      if (c.path === "/dft/databases/search") return json({ total: 0, results: [] });
      return null;
    });
    wrap(<StructureImport mode="database" projectId="d1" saved={undefined} onLoad={vi.fn()} onError={vi.fn()} />);
    const select = await screen.findByRole("textbox", { name: "Database" });
    await waitFor(() => expect(select).toHaveValue("Crystallography Open Database"));
    await userEvent.click(select);
    await userEvent.click(screen.getByRole("option", { name: "OPTIMADE", hidden: true }));
    expect(await screen.findByRole("textbox", { name: "Provider" })).toHaveValue("Alexandria (PBE)");
    await userEvent.click(screen.getByRole("radio", { name: "Elements" }));
    await userEvent.click(screen.getByLabelText(/Only these elements/));
    await userEvent.type(screen.getByLabelText("Search for"), "Bi, Se{Enter}");
    expect(await screen.findByText(/Nothing found/)).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/dft/databases/search")!.body).toEqual(
      { database: "optimade", provider: "Alexandria (PBE)", project_id: "d1", kind: "elements", value: "Bi, Se", only: false });
  });

  it("a user's own Materials Project key for the project", async () => {
    const calls: Call[] = [];
    let own = false;
    stub(calls, (c) => {
      if (c.path.startsWith("/dft/databases?")) return json(databases(own ? { available: true, key: "project" } : { available: false, key: null }, own));
      if (c.path === "/dft/projects/d1/mp_key" && c.method === "PUT") { own = true; return json({ stored: true, hint: "…cdef" }); }
      return null;
    });
    wrap(<StructureImport mode="database" projectId="d1" saved={undefined} onLoad={vi.fn()} onError={vi.fn()} />);
    await userEvent.click(await screen.findByText(/Search the Materials Project with your own API key/));
    await userEvent.type(screen.getByLabelText("Materials Project API key"), "goodkey1234567890abcdef");
    await userEvent.click(screen.getByRole("button", { name: "Save the key" }));
    expect(await screen.findByText(/your own API key \(…cdef\) for this project/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")!.body).toEqual({ key: "goodkey1234567890abcdef" });
    await userEvent.click(screen.getByRole("textbox", { name: "Database" }));
    expect(screen.getAllByRole("option", { hidden: true }).map((o) => o.textContent)).toContain("Materials Project");
  });
});

describe("Admin: structure databases", () => {
  it("shows the site's key by its last characters and saves a new one", async () => {
    const calls: Call[] = [];
    const state = (stored: boolean) => ({ databases: [{ id: "cod", name: "Crystallography Open Database", enabled: true },
      { id: "optimade", name: "OPTIMADE", enabled: true }, { id: "mp", name: "Materials Project", enabled: true }],
    cod_url: "https://www.crystallography.net/cod", mp_api_url: "https://api.materialsproject.org",
    optimade_providers: [{ name: "OQMD", url: "https://oqmd.org/optimade" }],
    materials_project_key: stored ? { stored: true, hint: "…9xyz", readable: true, updated_at: "2026-10-04T10:00:00", updated_by: "admin@example.org" }
      : { stored: false }, project_keys: 1, cache_hours: 24, searches_per_minute: 20 });
    stub(calls, (c) => {
      if (c.path === "/admin/services") return json(state(false));
      if (c.path === "/admin/services/materials_project" && c.method === "PUT") return json(state(true));
      return null;
    });
    wrap(<ServicesTab />);
    expect(await screen.findByText(/No site key/)).toBeInTheDocument();
    expect(screen.getByText("1 project has a user's own key.")).toBeInTheDocument();
    expect(screen.getByText("https://oqmd.org/optimade")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("API key"), "abc123456789xyz");
    await userEvent.click(screen.getByRole("button", { name: "Check and save" }));
    expect(await screen.findByText("…9xyz")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")!.body).toEqual({ key: "abc123456789xyz" });
    expect(screen.getByRole("button", { name: "Test the key" })).toBeInTheDocument();
  });
});
