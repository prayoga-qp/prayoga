// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Freeze & attach on the result pages of the other products (the pilot's device-physics assignments): the DFT band
// plot (plain or one orbital's weight), the density of states (per element, the curves shown), the spin texture (σz);
// and a Properties band structure with its Weights / ⟨σz⟩ colouring and the bands chosen. Only the run, the view and its
// state are sent; the server redraws.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Question } from "../../lib/api";
import type { PropertyResult } from "../../lib/properties";
import type { DftResult } from "../../lib/skfitter";
import { DosView } from "../dft/RunResults";
import { SpinTextureView } from "../dft/SpinTexture";
import { PropertyResultView } from "../properties/PropertyResultView";
import { DftViews } from "../skfitter/DftStep";
import { FreezeContext, FreezeRun } from "./FreezeHere";

vi.mock("../../components/Plot", () => ({
  PALETTE: ["#111", "#222"],
  // a legend click: hide the first curve (with its spin-down twin)
  Plot: ({ data, onVisible }: { data: { name?: string }[]; onVisible?: (n: string[]) => void }) => (
    <button type="button" data-testid="plot" onClick={() => onVisible?.(data.filter((t) => t.name !== data[0].name).map((t) => t.name ?? ""))}>plot</button>),
}));
vi.mock("../skfitter/LatticeViews", () => ({ StructureTab: () => <div /> }));

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());
function serve(routes: Record<string, (c: Call) => unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    const key = Object.keys(routes).find((k) => k === `${c.method} ${c.path}` || c.path.startsWith(k));
    return key ? json(routes[key](c)) : json({ detail: "not found" }, 404);
  }));
  return calls;
}
const Q: Question[] = [{ id: "q1", number: 1, position: 1, text: "Plot it", kinds: ["figure"], marks: null, version: 1, updated_at: "" }];
const inClass = (jobId: string | null, el: React.ReactNode) => render(<MantineProvider><Notifications />
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <FreezeContext.Provider value={{ assignmentId: "a1", questions: Q }}><FreezeRun jobId={jobId} prefix="results[0]">{el}</FreezeRun>
    </FreezeContext.Provider></MemoryRouter></QueryClientProvider></MantineProvider>);
const ATTACH = { "POST /questions/q1/attachments": () => ({ id: "f1", kind: "figure" }) };
async function freeze(calls: Call[]) {
  await userEvent.click(screen.getByTestId("freeze-plot"));
  await userEvent.click(await screen.findByTestId("freeze-to-1"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/attachments"))).toBe(true));
  const body = calls.filter((c) => c.method === "POST" && c.path.endsWith("/attachments")).at(-1)!.body;
  calls.length = 0;
  return body;
}

const DOS = { energies: [-1, 0, 1], spin: true, fermi_eV: 0, total: { up: [1, 2, 3], down: [1, 2, 3] },
  projected: [{ element: "Mo", species: ["Mo"], l: "d", up: [1, 1, 1], down: [1, 1, 1] },
    { element: "S", species: ["S"], l: "p", up: [1, 1, 1], down: [1, 1, 1] }] };

it("DFT density of states: the run's per-element view, its range and the curves shown (both spins)", async () => {
  const calls = serve({ "/dft/runs/j1/dos": () => DOS, ...ATTACH });
  inClass(null, <DosView jobId="j1" seed="mos2" />);
  await userEvent.click(await screen.findByTestId("plot"));                    // the legend: hide "Total"
  expect(await freeze(calls)).toEqual({ job_id: "j1", view_id: "fig:mos2_2_density_of_states",
    view_state: { x_range: [-8, 6], series: ["Mo up", "Mo down", "S up", "S down"] } });
  await userEvent.click(screen.getByText("Per element and orbital"));
  expect(await screen.findByTestId("freeze-plot-off")).toHaveTextContent("the per-element plot");
});

it("no seed (an old run): no freeze menu on the DOS", async () => {
  serve({ "/dft/runs/j1/dos": () => DOS });
  inClass(null, <DosView jobId="j1" />);
  await screen.findByTestId("plot");
  expect(screen.queryByTestId("freeze-plot")).toBeNull();
});

const TEX = { format: "x", version: 1, layout: "path", frame: {}, x: [0, 1], ticks: [[0, "Γ"], [1, "K"]], k_frac: [[0, 0, 0], [0.3, 0.3, 0]],
  band_index: [1], bands_total: 2, energy_reference: "absolute", energies_eV: [[-1], [-0.5]], fermi_eV: 0,
  sx: [[0], [0]], sy: [[0], [0]], sz: [[1], [-1]], window_eV: [-3, 3],
  pairs: { rule: "threshold", pair_tol_meV: 5, by_k: [[], []], max_split_meV: 0, marked_states: 0, kramers_at_trim: false, symmetry: {} } };

it("DFT spin texture: σz along the path with the energy window; the other components are not the run's figure", async () => {
  const calls = serve({ "/dft/runs/j2/spin_texture": () => TEX, ...ATTACH });
  inClass(null, <SpinTextureView jobId="j2" seed="bi" />);
  await screen.findByTestId("plot");
  expect(await freeze(calls)).toEqual({ job_id: "j2", view_id: "fig:bi_3_spin_texture_sz", view_state: { y_range: [-3, 3] } });
  await userEvent.click(screen.getByText("σx"));
  expect(await screen.findByTestId("freeze-plot-off")).toHaveTextContent("σz only");
});

const META = { formula: "C2", spacegroup: "P6/mmm", efermi: -2, nelect: 8, soc: false, magnetic: false, elements: ["C"], nk: 30, nbands: 8,
  orbital_names: ["s", "pz"], family_cols: { s: [0], p: [1] }, has_projection: true, dft_code: "vasp", lattice: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] };
const DFT = { meta: META, code_label: "VASP", kpath_mode: "line", warnings: [], elements: [], seed: "graphene", dft: {} } as unknown as DftResult;
const BV = { panels: [{ title: "Bands", traces: [{ color: "#000", width: 1, x: [0, 1, null], y: [0, 1, null] }] }], legend: [], colorbar: null,
  note: "", window: [-6, 6], x_range: [0, 1], ticks: [0, 1], tick_labels: ["Γ", "K"] };

it("DFT band plot: plain or one orbital's weight; blended colours are not frozen", async () => {
  const calls = serve({ "POST /skfitter/bands": () => BV, ...ATTACH });
  inClass(null, <DftViews jobId="d1" dft={DFT} />);
  expect(await screen.findByTestId("freeze-plot-off")).toHaveTextContent("single orbital");   // the family colours
  await userEvent.click(screen.getByRole("textbox", { name: "Colour by" }));
  await userEvent.click(await screen.findByRole("option", { name: "Single orbital", hidden: true }));
  await userEvent.click(screen.getByRole("textbox", { name: "Orbital" }));
  await userEvent.click(await screen.findByRole("option", { name: "pz", hidden: true }));
  await waitFor(() => expect(screen.queryByTestId("freeze-plot-off")).toBeNull());
  expect(await freeze(calls)).toEqual({ job_id: "d1", view_id: "fig:dft_bands",
    view_state: { y_range: [-6, 6], mode: "weights", group: "All pz" } });
  await userEvent.click(screen.getByRole("textbox", { name: "Colour by" }));
  await userEvent.click(await screen.findByRole("option", { name: "No colouring", hidden: true }));
  expect(await freeze(calls)).toEqual({ job_id: "d1", view_id: "fig:dft_bands", view_state: { y_range: [-6, 6] } });
});

const BANDS = { type: "bands", title: "Bands", x: [0, 1], ticks: [[0, "Γ"], [1, "K"]], y_label: "E", band_index: [5, 6, 7],
  energies: [[-1, 0, 1], [-0.5, 0.2, 1.2]], weights: { "Mo d": [[0.9, 0.1, 0.2], [0.8, 0.2, 0.3]] }, spin_z: [[1, -1, 0], [0.5, -0.5, 0]] };
const R = { format: "x", calculator: { id: "electronic.bands", title: "Bands", version: 1, family: "electronic" }, engine: "native",
  inputs: {}, model: {}, conventions: {}, seconds: 1, warnings: [], notes: [], data: {}, summary: [], views: [BANDS] } as unknown as PropertyResult;

it("Properties bands: the ⟨σz⟩ or Weights colouring and the bands chosen go with the freeze", async () => {
  const calls = serve(ATTACH);
  inClass("runB", <PropertyResultView r={R} />);
  await userEvent.click(screen.getByText("⟨σz⟩"));
  await userEvent.click(screen.getByTestId("bands-shown"));
  await userEvent.click(await screen.findByRole("option", { name: "band 6", hidden: true }));
  expect(await freeze(calls)).toEqual({ job_id: "runB", view_id: "view:results[0]:0", view_state: { bands: [1], mode: "spin" } });
  await userEvent.click(screen.getByText("Weights"));
  expect(await freeze(calls)).toEqual({ job_id: "runB", view_id: "view:results[0]:0",
    view_state: { bands: [1], mode: "weights", group: "Mo d" } });
});
