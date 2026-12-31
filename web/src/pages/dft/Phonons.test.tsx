// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Phonons (P3 part 4): the form's Phonons tab writes the recipe's phonons block and shows the server's plan; the result
// view shows the dispersion, Gamma with the acoustic sum rule (ph.x's own on request), epsilon_inf, the Born charges.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { vi } from "vitest";
import { fmtPhononPlan, fromCm1, notesBySection, withPhononMethod, withPhonons, type PhononPlan, type QePhonons,
  type Recipe } from "../../lib/qe";
import { dispersionFigure, fdSpan, PhononsPanel, PhononsView } from "./Phonons";

vi.mock("../../components/Plot", () => ({
  PALETTE: ["#111"],
  Plot: ({ data }: { data: any[] }) => <div data-testid="plot">{data.length} traces</div>,
}));

const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

// the Si stack run (21 Dec 2026): q 2x2x2, Gamma 3 x -14.37 raw, 0 after the sum rule, optical 514
const SI: QePhonons = {
  format: "prayoga-qe-phonons", version: 1, qmesh: [2, 2, 2], q_irreducible: 3, asr: "crystal", dielectric: false,
  dispersion: { x: [0, 0.5, 1], ticks: [{ x: 0, label: "G" }, { x: 1, label: "X" }],
    branches: [[0, 80, 140], [0, 80, 140], [0, 200, 410], [514, 480, 410], [514, 470, 460], [514, 470, 460]] },
  dos: { frequencies_cm1: [0, 100, 200], total: [0, 0.1, 0.2], atoms: [] },
  gamma: { frequencies_cm1: [0, 0, 0, 514, 514, 514], raw_frequencies_cm1: [-14.37, -14.37, -14.37, 514, 514, 514], asr_applied: true,
    epsilon: [[12.1, 0, 0], [0, 12.1, 0], [0, 0, 12.1]], born: [{ atom: 1, Z: [[0.05, 0, 0], [0, 0.05, 0], [0, 0, 0.05]] }] },
  imaginary: null,
};
const PLAN: PhononPlan = { qmesh: [4, 4, 4], q_irreducible: 8, perturbations: 48, dielectric: false, seconds: 160, seconds_rest: 10,
  nprocs: 4, time_limit_s: 900, parts: [[1, 4], [5, 8]], relax: false };

function Harness({ start, plan }: { start: Recipe; plan?: PhononPlan }) {
  const [r, setR] = useState<Recipe>(start);
  return <><PhononsPanel recipe={r} onChange={setR} plan={plan} issues={[]} /><pre data-testid="recipe">{JSON.stringify(r.phonons ?? null)}</pre></>;
}

describe("phonons: helpers", () => {
  it("the block, the units, the plan line, the notes by section", () => {
    expect(withPhonons({ name: "x" }, true)).toEqual({ name: "x", phonons: {} });
    expect(withPhonons({ name: "x", phonons: { qmesh: [2, 2, 2] } }, true, { qmesh: undefined, qspacing: 0.4 })).toEqual(
      { name: "x", phonons: { qspacing: 0.4 } });
    expect("phonons" in withPhonons({ name: "x", phonons: {} }, false)).toBe(false);
    expect(fromCm1(514, "THz")).toBeCloseTo(15.41, 2);
    expect(fromCm1(80.65544, "meV")).toBeCloseTo(10, 4);
    expect(fmtPhononPlan(PLAN)).toBe("8 q-points · ≤ 48 perturbations · ph.x about 3 min · 2 jobs one after another");
    const g = notesBySection([{ level: "note", code: "phonons.parts", where: "phonons", message: "a" },
      { level: "note", code: "bands.x", where: "bands.path", message: "b" }, { level: "note", code: "phonons.y", where: "phonons", message: "c" }]);
    expect(g.map((x) => [x.section, x.notes.length])).toEqual([["Phonons", 2], ["Bands", 1]]);
  });

  it("a jump of the path (K|U): one label, the curves not joined", () => {
    const p: QePhonons = { ...SI, dispersion: { x: [0, 1, 2, 2, 3], ticks: [{ x: 0, label: "G" }, { x: 2, label: "K|U" }, { x: 3, label: "X" }],
      breaks: [3], branches: [[0, 1, 2, 5, 6]] } };
    const f = dispersionFigure(p, "cm-1");
    expect(f.data[0].x).toEqual([0, 1, 2, null, 2, 3]);
    expect(f.data[0].y).toEqual([0, 1, 2, null, 5, 6]);
    expect(f.layout.xaxis.ticktext).toEqual(["Γ", "K|U", "X"]);
  });

  it("the dispersion figure: one trace a branch, Γ as the label, units", () => {
    const f = dispersionFigure(SI, "THz");
    expect(f.data).toHaveLength(6);
    expect(f.layout.xaxis.ticktext).toEqual(["Γ", "X"]);
    expect(f.data[3].y[0]).toBeCloseTo(15.41, 2);
  });
});

describe("phonons: the form's tab", () => {
  it("switches the block on, sets a q-mesh and the DOS, shows the server's plan", async () => {
    wrap(<Harness start={{ name: "Si" }} plan={PLAN} />);
    await userEvent.click(screen.getByTestId("phonons-switch"));
    expect(screen.getByTestId("recipe")).toHaveTextContent("{}");
    await userEvent.click(screen.getByTestId("phonons-qmesh-auto"));
    expect(screen.getByTestId("recipe")).toHaveTextContent('{"qmesh":[4,4,4]}');
    expect(screen.getByTestId("phonons-dos")).toBeChecked();                          // on by default (the server's mesh)
    await userEvent.click(screen.getByTestId("phonons-dos"));
    expect(screen.getByTestId("recipe")).toHaveTextContent('"dos":false');
    await userEvent.click(screen.getByTestId("phonons-dos"));
    expect(screen.getByTestId("recipe")).not.toHaveTextContent("dos");
    const plan = screen.getByTestId("phonons-plan");
    expect(plan).toHaveTextContent("8 q-points · ≤ 48 perturbations · ph.x about 3 min · 2 jobs one after another on 4 processes");
    expect(plan).toHaveTextContent("q-points 1-4, 5-8");
  });
});

describe("phonons: the run card", () => {
  it("lists every step (they add up) and every file of the run", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    wrap(<QeSummaryCard seed="g6_si" files={{ "qe_run.zip": "z", "qe_ph_dyn.zip": "d", "matdyn.freq.gp": "f", "qe_density.zip": "n" }}
      cache="c" summary={{ qe_version: "7.5", seconds: 54, nprocs: 4, kpoints_path: 151, bands: 8, electrons: 8, warnings: [],
        steps: { scf: { seconds: 3.5, iterations: 9 }, phonons: { seconds: 39.6 }, q2r: { seconds: 1.5 }, matdyn: { seconds: 1.5 },
          bands: { seconds: 6 }, projwfc: { seconds: 2 } } } as any} />);
    expect(screen.getByTestId("qe-steps")).toHaveTextContent("54 s on 4 processes: SCF 3.5 s (9 iterations), phonons (ph.x) 40 s, "
      + "q2r.x 1.5 s, matdyn.x 1.5 s, bands 6.0 s, projections 2.0 s");
    await userEvent.click(screen.getByText("Files of this run (5)"));
    for (const n of ["g6_si_qe_ph_dyn.zip", "g6_si.freq.gp", "g6_si_qe_density.zip", "g6_si_dft_cache.npz", "g6_si_qe_run.zip"])
      expect(screen.getByText(n)).toBeInTheDocument();
  });

  it("finite displacements: the supercell, and its SCFs as a step (dft-ph-si-fd's run, before 22 Dec)", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    wrap(<QeSummaryCard seed="fd_si" files={{}} summary={{ qe_version: "7.5", seconds: 300.4, nprocs: 4, warnings: [],
      steps: { scf: { seconds: 2.5 }, phonons: { seconds: 8.0 }, q2r: { seconds: 1.5 }, matdyn: { seconds: 1.5 },
        bands: { seconds: 6.1 }, projwfc: { seconds: 2.0 } },
      phonons: { method: "finite_displacement", supercell: [[-2, 2, 2], [2, -2, 2], [2, 2, -2]], displacements: 1,
        seconds_per_supercell: [272.8], max_cm1: 514.05, gamma_cm1: [0, 0, 0, 514.05, 514.05, 514.05], imaginary: null,
        q_irreducible: null, epsilon_inf: 14.0272 } } as any} />);
    const ph = screen.getByTestId("qe-phonons");
    expect(ph).toHaveTextContent("Phonons: finite displacements · supercell [-2 2 2] [2 -2 2] [2 2 -2], 1 displaced · up to 514.0");
    expect(ph).not.toHaveTextContent("q-points");
    expect(screen.getByTestId("qe-steps")).toHaveTextContent("5.0 min on 4 processes: displaced supercells (pw.x) 4.5 min, "
      + "SCF 2.5 s, ph.x at Γ (LO-TO term) 8.0 s, q2r.x 1.5 s");
    expect(screen.getByTestId("qe-steps")).not.toHaveTextContent("start-up and reading the results 4");
  });

  it("finite displacements with the supercell's atoms (runs after 22 Dec)", async () => {
    const { QeSummaryCard } = await import("./QeCalculation");
    wrap(<QeSummaryCard seed="fd_mgo" files={{}} summary={{ qe_version: "7.5", seconds: 320, nprocs: 4, warnings: [],
      steps: { supercells: { seconds: 292.1 }, scf: { seconds: 3 } },
      phonons: { method: "finite_displacement", supercell_atoms: 64, displacements: 2, seconds_per_supercell: [143.0, 149.1],
        max_cm1: 701.2, gamma_cm1: [0, 0, 0, 396.7, 396.7, 701.2], imaginary: null, q_irreducible: null } } as any} />);
    expect(screen.getByTestId("qe-phonons")).toHaveTextContent("supercell 64 atoms, 2 displaced");
    expect(screen.getByTestId("qe-steps")).toHaveTextContent("displaced supercells (pw.x) 4.9 min, SCF 3.0 s");
  });
});

describe("phonons: the result view", () => {
  it("Γ with the sum rule, ph.x's own on request, ε∞, Born charges, units", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(SI)));
    wrap(<PhononsView jobId="j1" />);
    const freqs = await screen.findByTestId("phonons-gamma-freqs");
    expect(freqs).toHaveTextContent("0.0, 0.0, 0.0, 514.0, 514.0, 514.0 cm⁻¹");
    expect(screen.getByText("acoustic sum rule applied")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("ph.x's own (no sum rule)"));
    expect(freqs).toHaveTextContent("-14.4, -14.4, -14.4, 514.0");
    expect(screen.getByTestId("phonons-epsilon")).toHaveTextContent("mean of the diagonal 12.100");
    expect(screen.getByTestId("phonons-born")).toHaveTextContent("0.050");
    expect(screen.getAllByTestId("plot")).toHaveLength(2);                       // dispersion and DOS
    expect(screen.queryByTestId("phonons-imaginary")).toBeNull();
    await userEvent.click(screen.getByText("THz"));
    await waitFor(() => expect(screen.getByTestId("phonons-gamma-freqs")).toHaveTextContent("15.41 THz"));
  });
});

// finite displacements (P4): fd_si on the stack (22 Dec 2026), 2 x 2 x 2 of the cubic cell
const FD_PLAN: PhononPlan = { method: "finite_displacement", qmesh: null, q_irreducible: null, perturbations: null, dielectric: true,
  seconds: 324, seconds_rest: 26, nprocs: 4, time_limit_s: 3600, parts: [[1, 1], [2, 2]], relax: false, items: 2,
  supercell: [[-2, 2, 2], [2, -2, 2], [2, 2, -2]], supercell_atoms: 64, displacements: 1,
  description: "2 x 2 x 2 of the conventional cell", seconds_each: 324, memory_mb: 5760,
  nac: { mode: "dfpt", reason: "epsilon_inf and the Born charges from a DFPT run at Gamma (ph.x)" },
  smaller: { matrix: [[3, 0, 0], [0, 3, 0], [0, 0, 3]], description: "3 x 3 x 3", atoms: 54, memory_mb: 4800, exact: ["G"],
    interpolated: ["X", "W", "L", "K", "U"] } };

describe("phonons: finite displacements", () => {
  it("the method switch keeps each method's own fields; the plan line; the parts", () => {
    const d = withPhononMethod({ name: "Si", phonons: { qmesh: [4, 4, 4], tr2_ph: 1e-16, dos: false } }, "finite_displacement");
    expect(d.phonons).toEqual({ dos: false, method: "finite_displacement" });
    expect(withPhononMethod({ name: "Si", phonons: { method: "finite_displacement", supercell: [2, 2, 2] } }, "dfpt").phonons).toEqual({});
    expect(fmtPhononPlan(FD_PLAN)).toBe("supercell 2 x 2 x 2 of the conventional cell: 64 atoms · 1 displaced supercell · "
      + "pw.x about 5 min each · about 5.6 GB · 2 jobs one after another");
    expect(fdSpan(1, 3, 5)).toBe("supercells 1-3");
    expect(fdSpan(4, 5, 5)).toBe("supercell 4 and the cell");
    expect(fdSpan(5, 5, 5)).toBe("the cell");
  });

  it("the tab: supercell, displacement, LO-TO term; the plan with the smaller supercell", async () => {
    wrap(<Harness start={{ name: "Si", phonons: {} }} plan={FD_PLAN} />);
    await userEvent.click(screen.getByTestId("phonons-method"));
    await userEvent.click(await screen.findByText("Finite displacements (phonopy)"));
    expect(screen.getByTestId("recipe")).toHaveTextContent('{"method":"finite_displacement"}');
    expect(screen.queryByTestId("phonons-tr2")).toBeNull();                       // DFPT's fields gone
    await userEvent.type(screen.getByTestId("phonons-fd-minlength"), "12");
    expect(screen.getByTestId("recipe")).toHaveTextContent('"supercell_min_length":12');
    await userEvent.click(screen.getByTestId("phonons-fd-supercell"));
    await userEvent.click(await screen.findByText("n1 × n2 × n3 of the cell"));
    expect(screen.getByTestId("recipe")).toHaveTextContent('"supercell":[2,2,2]');
    expect(screen.getByTestId("recipe")).not.toHaveTextContent("supercell_min_length");
    await userEvent.click(screen.getByTestId("phonons-fd-nac"));
    await userEvent.click(await screen.findByText("off"));
    expect(screen.getByTestId("recipe")).toHaveTextContent('"nac":"off"');
    expect(screen.getByTestId("phonons-plan")).toHaveTextContent("64 atoms · 1 displaced supercell");
    expect(screen.getByTestId("phonons-fd-parts")).toHaveTextContent("2 jobs one after another (supercell 1; the cell)");
    expect(screen.getByTestId("phonons-fd-smaller")).toHaveTextContent("3 x 3 x 3 (54 atoms, about 4.7 GB), would interpolate X, W, L, K, U");
  });

  it("a supercell matrix from the YAML is shown, not lost", () => {
    wrap(<Harness start={{ name: "Si", phonons: { method: "finite_displacement", supercell: [[-2, 2, 2], [2, -2, 2], [2, 2, -2]] } }} />);
    expect(screen.getByTestId("phonons-fd-matrix")).toHaveTextContent("[[-2, 2, 2], [2, -2, 2], [2, 2, -2]]");
  });

  it("the result view says how the phonons were made", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ ...SI, method: "finite_displacement", qmesh: null, q_irreducible: null,
      supercell_atoms: 64, displacements: 1, displacement: 0.01, force_constants: "symfc", nac: "dfpt" })));
    wrap(<PhononsView jobId="j2" />);
    expect(await screen.findByTestId("phonons-head")).toHaveTextContent(
      "Phonons (finite displacements, phonopy) · supercell 64 atoms · 1 displaced supercell (0.01 Å) · force constants symfc · LO-TO term from ph.x at Γ");
    expect(screen.getByLabelText("without the LO-TO term")).toBeInTheDocument();
    expect(screen.getByText(/qe_phonopy.yaml holds phonopy's file/)).toBeInTheDocument();
  });
});
