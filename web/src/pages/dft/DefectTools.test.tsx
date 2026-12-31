// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's defects (D-1): the builder (supercells, sites, empty places, the defect's operations, the
// relaxation), the summary of a defect supercell, the relaxation settings of any recipe and a run's relaxation.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { opLabel, relaxOf, withRelax } from "../../lib/qe";
import { DefectsPanel, parseAtoms, RelaxPanel, RelaxResult } from "./DefectTools";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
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

const GAAS = {
  name: "GaAs", spin: "none",
  structure: { lattice: { ibrav: 0, vectors: [[0, 2.83, 2.83], [2.83, 0, 2.83], [2.83, 2.83, 0]] }, positions: "crystal",
    atoms: [["Ga", 0, 0, 0], ["As", 0.25, 0.25, 0.25]] },
  species: { Ga: { pseudo: "Ga.upf" }, As: { pseudo: "As.upf" } },
  bands: { nbnd: "auto", path: { units: "crystal_b", points: [[0, 0, 0, 20, "G"], [0.5, 0, 0.5, 1, "X"]] } },
};
const SITES = {
  sites: { spacegroup: "F-43m", number: 216, atoms: 2, dimensionality: "3D", classes: [
    { id: "Ga-a-1", species: "Ga", element: "Ga", wyckoff: "a", count: 1, atoms: [1], representative: 1, frac: [0, 0, 0],
      neighbours: { distance_A: 2.448, species: { As: 4 } } },
    { id: "As-c-2", species: "As", element: "As", wyckoff: "c", count: 1, atoms: [2], representative: 2, frac: [0.25, 0.25, 0.25],
      neighbours: { distance_A: 2.448, species: { Ga: 4 } } }] },
  interstitials: [{ id: "i1", frac: [0.5, 0.5, 0.5], radius_A: 2.448, count: 1, neighbours: { Ga: 4 }, kind: "tetrahedral", saddle: false }],
  supercells: { recommended: { matrix: [[3, 0, 0], [0, 3, 0], [0, 0, 3]], cells: 27, atoms: 54, image_distance_A: 12.0, lengths_A: [12, 12, 12],
    diagonal: true, label: "3 x 3 x 3 (smallest)", recommended: true, over_limit: false },
    options: [
      { matrix: [[2, 0, 0], [0, 2, 0], [0, 0, 2]], cells: 8, atoms: 16, image_distance_A: 8.0, lengths_A: [8, 8, 8], diagonal: true, label: "2 x 2 x 2", recommended: false, over_limit: false },
      { matrix: [[3, 0, 0], [0, 3, 0], [0, 0, 3]], cells: 27, atoms: 54, image_distance_A: 12.0, lengths_A: [12, 12, 12], diagonal: true, label: "3 x 3 x 3 (smallest)", recommended: true, over_limit: false },
      { matrix: [[5, 0, 0], [0, 5, 0], [0, 0, 5]], cells: 125, atoms: 250, image_distance_A: 20.0, lengths_A: [20, 20, 20], diagonal: true, label: "5 x 5 x 5", recommended: false, over_limit: true }],
    host_atoms: 2, host_image_distance_A: 4.0, dimensionality: "3D", min_distance_A: 10, max_atoms: 128 },
};

describe("lib: defect helpers", () => {
  it("labels, relaxation fields and atom lists", () => {
    expect(opLabel({ kind: "vacancy", site: 1 }, "Si")).toBe("V_Si");
    expect(opLabel({ kind: "substitution", element: "C" }, "B")).toBe("C_B");
    expect(opLabel({ kind: "interstitial", element: "H" })).toBe("H_i");
    expect(relaxOf(GAAS)).toBeNull();
    expect(relaxOf(withRelax(GAAS, {}))).toEqual({});
    expect(withRelax(GAAS, {}).relax).toBe(true);
    expect(withRelax(GAAS, { nstep: 20 }).relax).toEqual({ nstep: 20 });
    expect("relax" in withRelax({ ...GAAS, relax: true }, null)).toBe(false);
    expect(parseAtoms("1, 3-5 7", 8)).toEqual([1, 3, 4, 5, 7]);
    expect(parseAtoms("", 8)).toEqual([]);
    expect(parseAtoms("9", 8)).toBeNull();
    expect(parseAtoms("a", 8)).toBeNull();
  });
});

describe("DFT module: defect builder", () => {
  it("chooses a supercell, adds a vacancy and an antisite, makes the defect supercell", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/defects/sites") return json(SITES);
      if (c.path === "/dft/defects/build") return json({ recipe: { ...GAAS, name: "GaAs: V_Ga+As_Ga", defect: { label: "V_Ga+As_Ga" } },
        notes: ["V_Ga+As_Ga: 53 atoms in a 27-fold supercell of GaAs"], defect: {} });
      if (c.path === "/dft/structure/view") return json({ detail: "no view in this test" }, 422);
      return null;
    });
    const onChange = vi.fn();
    wrap(<DefectsPanel recipe={GAAS} onChange={onChange} projectId="p1" />);
    const cells = await screen.findByTestId("supercells");
    expect(within(cells).getByText("recommended")).toBeTruthy();
    expect(within(cells).getByText("over the plan")).toBeTruthy();
    expect((within(cells).getByLabelText("supercell 5 x 5 x 5") as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(within(cells).getByLabelText("supercell 2 x 2 x 2"));
    fireEvent.click(screen.getByLabelText("vacancy on Ga-a-1"));
    fireEvent.click(screen.getByLabelText("antisite As on Ga-a-1"));
    const ops = screen.getByTestId("defect-ops");
    expect(within(ops).getByText("V_Ga")).toBeTruthy();
    expect(within(ops).getByText("As_Ga")).toBeTruthy();
    expect(screen.getByTestId("make-defect").textContent).toContain("15 atoms");
    // an interstitial: the element first
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("element at i1"), "H");
    fireEvent.click(within(screen.getByTestId("interstitials")).getByRole("button", { name: "Add" }));
    expect(within(ops).getByText("H_i")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("remove H_i"));
    await user.type(screen.getByLabelText("Hold atoms fixed beyond (Å, optional)"), "6");
    fireEvent.click(screen.getByTestId("make-defect"));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    const b = calls.find((c) => c.path === "/dft/defects/build")!.body;
    expect(b.matrix).toEqual([[2, 0, 0], [0, 2, 0], [0, 0, 2]]);
    expect(b.operations).toEqual([{ kind: "vacancy", site: 1 }, { kind: "antisite", site: 1, element: "As" }]);
    expect(b.relax).toEqual({ free_radius: 6 });
    expect(b.project_id).toBe("p1");
    expect(onChange.mock.calls[0][0].defect.label).toBe("V_Ga+As_Ga");
    expect(await screen.findByText(/53 atoms in a 27-fold supercell/)).toBeTruthy();
    expect(calls.find((c) => c.path === "/dft/defects/sites")!.body.min_distance).toBe(10);
  });

  it("a substitution by another element; the server's refusal is shown", async () => {
    stub([], (c) => {
      if (c.path === "/dft/defects/sites") return json(SITES);
      if (c.path === "/dft/defects/build") return json({ detail: "Operation 1: no free atom of site 1 left" }, 422);
      if (c.path === "/dft/structure/view") return json({ detail: "none" }, 422);
      return null;
    });
    wrap(<DefectsPanel recipe={GAAS} onChange={vi.fn()} />);
    await screen.findByTestId("supercells");
    const user = userEvent.setup();
    const sub = screen.getByLabelText("substitute on As-c-2") as HTMLButtonElement;
    expect(sub.disabled).toBe(true);
    await user.type(screen.getByLabelText("element for As-c-2"), "Si");
    fireEvent.click(sub);
    expect(within(screen.getByTestId("defect-ops")).getByText("Si_As")).toBeTruthy();
    fireEvent.click(screen.getByTestId("make-defect"));
    expect(await screen.findByText(/no free atom of site 1 left/)).toBeTruthy();
  });

  it("a defect supercell: its summary and the relaxation settings", () => {
    const r = { ...GAAS, defect: { label: "V_Ga", host: "GaAs", host_atoms: 2, supercell: [], cells: 27, image_distance_A: 12,
      operations: [], center: [0.5, 0.5, 0.5], atoms: [], vacancies: [[0.5, 0.5, 0.5]], atoms_total: 53 }, relax: true };
    const onChange = vi.fn();
    wrap(<DefectsPanel recipe={r} onChange={onChange} />);
    expect(screen.getByTestId("defect-summary").textContent).toContain("Defect V_Ga");
    expect(screen.queryByTestId("defect-builder")).toBeNull();
    fireEvent.change(screen.getByLabelText("Hold atoms beyond (Å)"), { target: { value: "7" } });
    expect(onChange.mock.calls.at(-1)![0].relax).toEqual({ free_radius: 7, center: [0.5, 0.5, 0.5] });
  });
});


describe("DFT module: defect states and magnetism (D-2)", () => {
  it("builds with spins on the defect and the symmetry broken", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/defects/sites") return json(SITES);
      if (c.path === "/dft/defects/build") return json({ recipe: { ...GAAS, defect: { label: "V_Ga" } }, notes: [], defect: {} });
      if (c.path === "/dft/structure/view") return json({ detail: "none" }, 422);
      return null;
    });
    wrap(<DefectsPanel recipe={GAAS} onChange={vi.fn()} />);
    await screen.findByTestId("supercells");
    fireEvent.click(screen.getByLabelText("vacancy on Ga-a-1"));
    fireEvent.click(screen.getByLabelText(/Spin-polarised/));
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Total moment (μB, optional)"), "2");
    fireEvent.click(screen.getByLabelText(/Break the symmetry/));
    fireEvent.click(screen.getByTestId("make-defect"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/defects/build")).toBe(true));
    const b = calls.find((c) => c.path === "/dft/defects/build")!.body;
    expect(b.spin).toEqual({ on: "shell", moment: 2 });
    expect("charge" in b).toBe(false);
    expect(b.distort).toEqual({ amplitude: 0.1 });
    expect(b.relax).toEqual({});
  });

  it("no symmetry breaking without the relaxation; none sent by default", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/defects/sites") return json(SITES);
      if (c.path === "/dft/defects/build") return json({ recipe: { ...GAAS, defect: { label: "V_Ga" } }, notes: [], defect: {} });
      if (c.path === "/dft/structure/view") return json({ detail: "none" }, 422);
      return null;
    });
    wrap(<DefectsPanel recipe={GAAS} onChange={vi.fn()} />);
    await screen.findByTestId("supercells");
    fireEvent.click(screen.getByLabelText("vacancy on Ga-a-1"));
    fireEvent.click(screen.getByLabelText(/Relax the atoms around it/));
    expect((screen.getByLabelText(/Break the symmetry/) as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByTestId("make-defect"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/defects/build")).toBe(true));
    const b = calls.find((c) => c.path === "/dft/defects/build")!.body;
    expect("spin" in b || "distort" in b).toBe(false);
    expect(b.relax).toBeNull();
  });

  it("a defect's summary: spins, distortion, neighbours and the host reference", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => c.path === "/dft/defects/charge" || c.path === "/dft/defects/element" ? json({ recipe: GAAS, notes: [] })
      : c.path === "/dft/defects/reference" ? json({ recipe: { ...GAAS, name: "GaAs: host reference",
      defect: { label: "host", reference: true, host: "GaAs", cells: 27, atoms_total: 54, atoms: [], vacancies: [], center: null } },
    notes: ["host reference: 54 atoms"], defect: {} }) : null);
    const r = { ...GAAS, defect: { label: "V_Ga", host: "GaAs", host_atoms: 2, supercell: [[3, 0, 0], [0, 3, 0], [0, 0, 3]], cells: 27,
      image_distance_A: 12, operations: [], center: [0.5, 0.5, 0.5], atoms: [], vacancies: [[0.5, 0.5, 0.5]], atoms_total: 53,
      shells: [[10, 11, 12, 13], [1, 2, 3]], host_recipe: GAAS,
      spin: { on: "shell", start: 0.5, moment: 1, atoms: [10, 11, 12, 13], species: { As: "As1" } },
      distortion: { amplitude_A: 0.1, seed: 1, atoms: [10, 11, 12, 13] } } };
    const onChange = vi.fn();
    wrap(<DefectsPanel recipe={r} onChange={onChange} projectId="p1" />);
    const s = screen.getByTestId("defect-summary").textContent!;
    expect(s).toContain("nearest neighbours 10, 11, 12, 13 (then 3 more)");
    expect(s).toContain("As → As1");
    expect(s).toContain("total moment fixed at 1 μB");
    expect(s).toContain("Symmetry broken");
    fireEvent.click(screen.getByTestId("make-reference"));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect(calls.find((c) => c.body?.project_id === "p1")!.body).toEqual({ recipe: r, project_id: "p1" });
    expect(onChange.mock.calls[0][0].defect.reference).toBe(true);
    // D-3: a charge state and the elements' references
    expect(within(screen.getByTestId("element-refs")).getByLabelText("reference for As")).toBeTruthy();
    expect(within(screen.getByTestId("element-refs")).getByLabelText("reference for Ga")).toBeTruthy();
    fireEvent.change(screen.getByTestId("charge-input"), { target: { value: "-2" } });
    fireEvent.click(screen.getByTestId("make-charge"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/defects/charge")).toBe(true));
    expect(calls.find((c) => c.path === "/dft/defects/charge")!.body).toEqual({ recipe: r, charge: -2, project_id: "p1" });
    fireEvent.click(screen.getByLabelText("reference for As"));
    await waitFor(() => expect(calls.some((c) => c.path === "/dft/defects/element")).toBe(true));
    expect(calls.find((c) => c.path === "/dft/defects/element")!.body).toEqual({ recipe: r, element: "As", project_id: "p1" });
  });

  it("a host reference's summary; an old defect without its host recipe", () => {
    const ref = { ...GAAS, defect: { label: "host", reference: true, host: "GaAs", host_atoms: 2, supercell: [], cells: 27,
      image_distance_A: 12, operations: [], center: null, atoms: [], vacancies: [], atoms_total: 54 } };
    const { unmount } = wrap(<DefectsPanel recipe={ref} onChange={vi.fn()} />);
    expect(screen.getByTestId("defect-summary").textContent).toContain("Host reference");
    unmount();
    const old = { ...GAAS, defect: { label: "V_Ga", host: "GaAs", host_atoms: 2, supercell: [], cells: 27, image_distance_A: 12,
      operations: [], center: [0.5, 0.5, 0.5], atoms: [], vacancies: [[0.5, 0.5, 0.5]], atoms_total: 53 } };
    wrap(<DefectsPanel recipe={old} onChange={vi.fn()} />);
    expect((screen.getByTestId("make-reference") as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("DFT module: relaxation", () => {
  it("switches the relaxation on and off, holds atoms", () => {
    const onChange = vi.fn();
    const { rerender } = wrap(<RelaxPanel recipe={GAAS} onChange={onChange} />);
    fireEvent.click(screen.getByLabelText(/Relax the atoms before the SCF/));
    expect(onChange.mock.calls[0][0].relax).toBe(true);
    rerender(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <RelaxPanel recipe={{ ...GAAS, relax: true }} onChange={onChange} /></QueryClientProvider></MantineProvider>);
    expect((screen.getByLabelText("Hold atoms beyond (Å)") as HTMLInputElement).disabled).toBe(true);   // no centre
    const fixed = screen.getByLabelText("Hold these atoms (numbers)");
    fireEvent.change(fixed, { target: { value: "1" } });
    fireEvent.blur(fixed);
    expect(onChange.mock.calls.at(-1)![0].relax).toEqual({ fixed: [1] });
    fireEvent.change(fixed, { target: { value: "5" } });
    expect(screen.getByText("atom numbers 1 … 2")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Relax the atoms before the SCF/));
    expect("relax" in onChange.mock.calls.at(-1)![0]).toBe(false);
  });

  it("shows a run's relaxation and continues from it", () => {
    const go = vi.fn();
    wrap(<RelaxResult relax={{ converged: false, bfgs_steps: 50, scf_cycles: 51, energy_start_eV: -10, energy_final_eV: -10.5,
      energy_change_eV: -0.5, total_force_Ry_bohr: 0.004, forc_conv_thr: 0.001, atoms: 53, fixed_atoms: 10, max_displacement_A: 0.21,
      displacements: [{ atom: 7, species: "As", d_A: 0.21 }, { atom: 3, species: "Ga", d_A: 0.05 }] }} onContinue={go} />);
    const r = screen.getByTestId("relax-result");
    expect(r.textContent).toContain("not converged");
    expect(r.textContent).toContain("-0.5000 eV");
    expect(r.textContent).toContain("10 held fixed");
    expect(within(screen.getByTestId("displacements")).getAllByRole("row")).toHaveLength(3);
    fireEvent.click(screen.getByTestId("continue-relaxed"));
    expect(go).toHaveBeenCalled();
    expect(screen.queryByTestId("relax-cell")).toBeNull();                         // positions only
  });

  it("a variable-cell relaxation shows the cell before and after", () => {
    const p0 = { a: 5.3, b: 5.3, c: 5.3, alpha: 60, beta: 60, gamma: 60, volume_A3: 105.26 };
    const p1 = { ...p0, a: 5.469, b: 5.469, c: 5.469, volume_A3: 115.66 };
    wrap(<RelaxResult relax={{ converged: true, bfgs_steps: 4, scf_cycles: 6, energy_start_eV: -10, energy_final_eV: -10.1,
      energy_change_eV: -0.1, total_force_Ry_bohr: 0, forc_conv_thr: 0.001, atoms: 2, fixed_atoms: 0, max_displacement_A: 0,
      displacements: [], cell: { cell_dofree: "ibrav", press_target_kbar: 0, press_conv_thr_kbar: 0.5, initial: p0, final: p1,
        volume_change_pct: 9.88, length_change_pct: { a: 3.19, b: 3.19, c: 3.19 }, pressure_kbar: 0.08, lattice_A: [] } }} />);
    const c = screen.getByTestId("relax-cell");
    expect(c.textContent).toContain("volume +9.88 %");
    expect(c.textContent).toContain("0.08 kbar");
    expect(c.textContent).toContain("5.3000 Å");
    expect(c.textContent).toContain("5.4690 Å");
    expect(c.textContent).toContain("+3.189 %");
  });
});
