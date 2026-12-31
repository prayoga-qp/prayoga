// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The defect levels view (D-2): the level diagram, the table of localised states, the moments, the choice of the band edges.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { vi } from "vitest";
import { dosCurves, type DefectLevels, type QeDos } from "../../lib/qe";
import { DefectLevelsView, EdgesTable, foundBy, levelFigure, occupationText } from "./DefectLevels";

vi.mock("../../components/Plot", () => ({ Plot: () => <div data-testid="plot" />, PALETTE: ["#000"] }));

const LEVELS: DefectLevels = {
  label: "V_N", edges_from: "host reference", shift_eV: 0.3, vbm_eV: 0, cbm_eV: 4.0, gap_eV: 4.0,
  fermi: { fermi: 2.51, fermi_up: 2.0, fermi_down: 1.0 }, in_gap: 2, spin: true,
  levels: [
    { band: 6, channel: "up", energy_eV: 1.5, mean_eV: 1.2, min_rel_eV: 1.48, max_rel_eV: 1.52, width_eV: 0.04, occupation: 1,
      electrons: 1, localisation: 0.8, localisation_2: 0.9, participation: 3.1, projected: 0.9, where: "gap", to_cbm_eV: 2.5,
      character: [{ element: "B", l: "p", share: 0.62 }], atoms: [{ atom: 3, element: "B", share: 0.27 }] },
    { band: 6, channel: "down", energy_eV: 2.5, mean_eV: 2.2, min_rel_eV: 2.48, max_rel_eV: 2.52, width_eV: 0.04, occupation: 0,
      electrons: 0, localisation: 0.8, localisation_2: 0.9, participation: 3.1, projected: 0.9, where: "gap", to_cbm_eV: 1.5,
      character: [], atoms: [], enrichment: 1.62, criteria: ["localised", "host gap"] }],
  frontier: { homo_eV: 1.80, lumo_eV: 3.30, gap_eV: 1.50, homo: { band: 6, channel: "up" }, lumo: { band: 6, channel: "down" } },
  states: {
    up: [{ band: 5, energy_eV: 0, min_rel_eV: -0.9, max_rel_eV: 0, occupation: 1, localisation: 0.1, localised: false },
      { band: 6, energy_eV: 1.5, min_rel_eV: 1.48, max_rel_eV: 1.52, occupation: 1, localisation: 0.8, localised: true }],
    down: [{ band: 6, energy_eV: 2.5, min_rel_eV: 2.48, max_rel_eV: 2.52, occupation: 0, localisation: 0.8, localised: true }] },
  moments: { total: 1, absolute: 1.2, region: 0.9, region_2: 0.97, per_atom_sum: 1.0, method: "lowdin", region_spheres: 0.3,
    sites: [{ atom: 3, element: "B", moment: 0.3, sphere: 0.1, where: "shell 1" }] },
  region: { defect: [], shell1: [3, 4, 5], shell2: [] }, warnings: [], notes: [],
  alignment: { method: "the occupied states of the atoms far from the defect", per_element_eV: { B: 0.0 },
    edge_check_eV: { vbm_eV: -0.08, cbm_eV: -0.04 } },
  host_job: "h1", host_candidates: [{ job_id: "h1", name: "hBN: host reference (18 atoms)", created_at: null }],
};

const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("defect levels: helpers", () => {
  it("occupation words and the figure", () => {
    expect(occupationText(1, 2)).toBe("filled");
    expect(occupationText(0, 0)).toBe("empty");
    expect(occupationText(0.5, 1)).toBe("1.00 e");
    expect(occupationText(null, null)).toBe("?");
    const f = levelFigure({ ...LEVELS, fermi: { fermi_up: 2.0, fermi_down: 1.0 } }, 2);
    expect(foundBy(undefined)).toBe("localised");
    expect(foundBy(["host gap"])).toBe("in the host gap");
    expect(foundBy(["localised", "host gap"])).toBe("localised + in the host gap");
    expect(f.layout.xaxis.ticktext).toEqual(["spin ↑", "spin ↓"]);
    expect(f.layout.yaxis.range).toEqual([-2, 6]);
    const lines = f.layout.shapes.filter((s: any) => s.type === "line");
    expect(lines.filter((s: any) => s.line.width === 3)).toHaveLength(2);           // the two localised levels
    expect(lines.find((s: any) => s.line.width === 3 && s.x0 > 0.5).line.dash).toBe("dash");   // the empty spin-down one
    expect(lines.filter((s: any) => s.line.dash === "dot").map((s: any) => s.y0)).toEqual([2.0, 1.0]);   // Fermi levels
    expect(f.data[0].hovertext[0]).toContain("80 % on the defect");
  });

  it("the DOS on the defect and its shells", () => {
    const d: QeDos = { energies: [0, 1], spin: false, fermi_eV: 0, total: { dos: [1, 1] }, projected: [],
      groups: [{ name: "shell 1", atoms: [3, 4, 5], dos: [0.5, 0.2] }] };
    expect(dosCurves(d, "defect").map((c) => c.name)).toEqual(["Total", "Shell 1 (3 atoms)"]);
  });
});

describe("defect levels: the view", () => {
  it("shows the levels, the moments, and switches the band edges", async () => {
    const paths: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      paths.push(url.replace(/^\/api/, ""));
      return url.includes("host=none") ? json({ ...LEVELS, edges_from: "the defect cell's own bulk-like bands", host_job: null,
        warnings: ["no host reference: the band edges are the defect cell's own bulk-like bands"] }) : json(LEVELS);
    }));
    wrap(<DefectLevelsView jobId="j1" />);
    const table = await screen.findByTestId("levels-table");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table.textContent).toContain("B-p 62 %");
    expect(table.textContent).toContain("filled");
    expect(table.textContent).toContain("empty");
    const rows = within(table).getAllByRole("row");
    expect(rows[1].textContent).toContain("–localised");                  // no enrichment (not a vacancy), localised
    expect(rows[2].textContent).toContain("1.62×localised + in the host gap");
    // the host's edges beside the highest occupied / lowest empty states, both from the host valence top and E_F
    const edges = within(screen.getByTestId("edges-table")).getAllByRole("row").map((r) => r.textContent);
    expect(edges[1]).toBe("Host valence-band top+0.00-2.51");
    expect(edges[2]).toBe("Host conduction-band bottom+4.00+1.49");
    expect(edges[3]).toBe("Highest occupied state (band 6 ↑)+1.80-0.71");
    expect(edges[4]).toBe("Lowest empty state (band 6 ↓)+3.30+0.79");
    expect(edges[5]).toBe("Gap: host edges / occupied to empty4.00 / 1.50 eV");
    expect(edges).toHaveLength(6);                                        // a gap: no partly filled note
    expect(screen.getByText("2 levels in the gap")).toBeTruthy();
    const mom = screen.getByTestId("defect-moments").textContent!;
    expect(mom).toContain("on the defect and its nearest neighbours 0.90 μB, with the next shell 0.97 μB");
    expect(mom).toContain("Löwdin populations");
    expect(within(screen.getByTestId("moments-table")).getAllByRole("row")[1].textContent).toBe("B3shell 1+0.30+0.10");
    expect(screen.getByText(/far from the defect \(shift \+0.300 eV; the cell's own edges -0.08 \/ -0.04 eV/)).toBeTruthy();
    expect(paths[0]).toBe("/dft/runs/j1/defect_levels");
    fireEvent.click(screen.getByTestId("levels-host"));
    fireEvent.click(await screen.findByText("the defect cell's own bands"));
    await waitFor(() => expect(paths.at(-1)).toBe("/dft/runs/j1/defect_levels?host=none"));
    expect(await screen.findByText(/no host reference: the band edges/)).toBeTruthy();
  });
});

describe("the edges table without a gap", () => {
  it("says which band is partly filled instead of a negative gap (silicon vacancy, q = 0)", () => {
    const d: DefectLevels = { ...LEVELS, gap_eV: 0.57, fermi: { fermi: 0.2 }, frontier: {
      homo_eV: 0.0, lumo_eV: 0.2, gap_eV: 0, no_gap: true, homo: { band: 125, channel: "none" },
      lumo: { band: 127, channel: "none" }, partly_filled: [{ band: 126, channel: "none", occupation: 0.69 }] } };
    render(<MantineProvider><EdgesTable d={d} /></MantineProvider>);
    const edges = within(screen.getByTestId("edges-table")).getAllByRole("row").map((r) => r.textContent);
    expect(edges[5]).toBe("Gap: host edges / occupied to empty0.57 / none");
    expect(edges[6]).toBe("no gap in this cell: band 126 (occupation 0.69) is partly filled - the Fermi level lies in it");
  });

  it("says why a band below E_F at a partial occupation is filled (a vacancy band just below E_F)", () => {
    const d: DefectLevels = { ...LEVELS, gap_eV: 0.53, fermi: { fermi: 0.17 }, frontier: {
      homo_eV: 0.145, lumo_eV: 0.455, gap_eV: 0.31, homo: { band: 316, channel: "up" }, lumo: { band: 317, channel: "up" },
      smeared: [{ band: 316, channel: "up", occupation: 0.719, side: "below" },
        { band: 316, channel: "down", occupation: 0.718, side: "below" }] } };
    render(<MantineProvider><EdgesTable d={d} /></MantineProvider>);
    const edges = within(screen.getByTestId("edges-table")).getAllByRole("row").map((r) => r.textContent);
    expect(edges[5]).toBe("Gap: host edges / occupied to empty0.53 / 0.31 eV");
    expect(edges[6]).toBe("band 316 (occupation 0.72) counted filled: it lies below E_F along the band path, the smearing "
      + "leaves it partly occupied");
    expect(edges).toHaveLength(7);
  });
});
