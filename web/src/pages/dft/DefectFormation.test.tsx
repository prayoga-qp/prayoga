// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The formation energy view (D-3): the default choice of runs, the figure (lines, the lowest, transition levels), the
// request it sends and the table.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { vi } from "vitest";
import type { FormationResult, FormationSetup } from "../../lib/qe";
import { DefectFormationView, defaults, formationFigure } from "./DefectFormation";
import { SLOW_TEST } from "../../testing";

vi.mock("../../components/Plot", () => ({ Plot: () => <div data-testid="plot" />, PALETTE: ["#111", "#222", "#333"] }));

const SETUP: FormationSetup = {
  label: "V_S", host: "MoS2", supercell: [[4, 0, 0], [0, 4, 0], [0, 0, 1]], dimensionality: "3D",
  charges: [{ job_id: "d0", name: "V_S", created_at: null, atoms: 47, q: 0 }, { job_id: "d1", name: "V_S (q = +1)", created_at: null, atoms: 47, q: 1 },
    { job_id: "d1old", name: "V_S (q = +1) old", created_at: null, atoms: 47, q: 1 }],
  hosts: [{ job_id: "h", name: "MoS2 host", created_at: null, atoms: 48 }],
  elements: { Mo: [{ job_id: "mo", name: "Mo reference (bcc)", created_at: null, atoms: 1 }] },
  needed: ["Mo", "S"], host_composition: { Mo: 1, S: 2 }, impurities: [],
};
const corr0 = { e_pc_eV: 0, alignment_V: 0, e_corr_eV: 0, sampled: 0 };
const RESULT: FormationResult = {
  label: "V_S", gap_eV: 1.8, vbm_eV: -1.0, mu: { S: -5.5 }, epsilon: 7, dimensionality: "3D", warnings: [], host_job: "h",
  charges: [
    { q: 1, label: "V_S", job_id: "d1", name: "V_S (q = +1)", added: { S: -1 }, e_defect_eV: -100, e_host_eV: -105, chemical_eV: -5.5,
      q_vbm_eV: -1, correction: { e_pc_eV: 0.2, alignment_V: 0.05, e_corr_eV: 0.15, sampled: 12 }, formation_at_vbm_eV: 1.0, formation_at_cbm_eV: 2.8 },
    { q: 0, label: "V_S", job_id: "d0", name: "V_S", added: { S: -1 }, e_defect_eV: -99, e_host_eV: -105, chemical_eV: -5.5, q_vbm_eV: 0,
      correction: corr0, formation_at_vbm_eV: 1.5, formation_at_cbm_eV: 1.5 }],
  segments: [{ q: 1, from_eV: 0, to_eV: 0.5 }, { q: 0, from_eV: 0.5, to_eV: 1.8 }],
  transition_levels: [{ from_q: 1, to_q: 0, energy_eV: 0.5, below_cbm_eV: 1.3, label: "(+1/+0)" }],
  all_pairs: [{ from_q: 1, to_q: 0, energy_eV: 0.5, in_gap: true }],
  chemical_potentials: { Mo: { mu: -10, delta: 0, ref: -10, from: "its reference" }, S: { mu: -5.5, delta: null, ref: null, from: "the host's energy" } },
  formation_enthalpy_eV: null, references: [{ element: "Mo", job_id: "mo", name: "Mo", energy_per_atom_eV: -10 }], host_cell: { Mo: 1, S: 2 }, rich: "Mo",
};
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("formation energy: helpers", () => {
  it("chooses the newest run of each charge state and the references", () => {
    const d = defaults(SETUP);
    expect(d.jobs.sort()).toEqual(["d0", "d1"]);
    expect(d.refs).toEqual({ Mo: "mo" });
    expect(d.rich).toBe("Mo");
  });
  it("draws a line per charge state, the lowest and the levels", () => {
    const f = formationFigure(RESULT);
    expect(f.data.filter((t: any) => t.name.startsWith("q =")).map((t: any) => t.y)).toEqual([[1.0, 2.8], [1.5, 1.5]]);
    const low = f.data.find((t: any) => t.name === "lowest");
    expect(low.x).toEqual([0, 0.5, 0.5, 1.8]);
    expect(low.y).toEqual([1.0, 1.5, 1.5, 1.5]);
    const lv = f.data.find((t: any) => t.name === "transition levels");
    expect(lv.text).toEqual(["(+1/+0)"]);
    expect(f.layout.xaxis.range).toEqual([0, 1.8]);
  });
});

describe("formation energy: the view", () => {
  it("sends the choice and shows the result", SLOW_TEST, async () => {
    const bodies: any[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (url.includes("/formation_setup")) return json(SETUP);
      if (url.endsWith("/dft/defects/formation")) { bodies.push(JSON.parse(String(init!.body))); return json(RESULT); }
      return json({ detail: "no" }, 404);
    }));
    wrap(<DefectFormationView jobId="d0" />);
    const table = await screen.findByTestId("formation-table", {}, { timeout: 3000 });
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table.textContent).toContain("0.150 (0.200, +0.050 V on 12 atoms)");
    expect(bodies[0]).toMatchObject({ host_job: "h", references: { Mo: "mo" }, rich: "Mo", epsilon: null });
    expect(bodies[0].job_ids.sort()).toEqual(["d0", "d1"]);
    expect(screen.getByText("(+1/+0) at E_VBM + 0.50 eV")).toBeTruthy();
    fireEvent.change(screen.getByTestId("formation-eps"), { target: { value: "7" } });
    fireEvent.click(screen.getByLabelText("S-rich"));
    await waitFor(() => expect(bodies.at(-1)).toMatchObject({ epsilon: 7, rich: "S" }), { timeout: 3000 });
  });
});
