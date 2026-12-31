// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's results and runs (G-4): the density of states, the project's runs, comparing runs, the hours left.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { dosCurves, fmtHours, fromRunParams, nextBandsSeed, nextScfSeed, withDos, type QeDos } from "../../lib/qe";
import { BudgetLine, compareFigure, dosFigure, DosView, RunHistory } from "./RunResults";

vi.mock("../../components/Plot", () => ({
  PALETTE: ["#111", "#222", "#333"],
  Plot: ({ data }: { data: any[] }) => <div data-testid="plot">{data.length} traces: {data.map((t) => t.name).join(", ")}</div>,
}));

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

const DOS: QeDos = { energies: [-1, 0, 1], spin: false, fermi_eV: 0.5, kmesh: [12, 12, 1], degauss_Ry: 0.01, total: { dos: [1, 2, 3] },
  projected: [{ element: "B", species: ["B"], l: "s", dos: [0.1, 0.2, 0.3] }, { element: "B", species: ["B"], l: "p", dos: [0.5, 0.5, 0.5] },
    { element: "N", species: ["N"], l: "p", dos: [1, 1, 1] }] };

describe("lib: results helpers", () => {
  it("DOS on and off, curves per element or orbital, spin down below zero, hours", () => {
    const r = withDos({ name: "x" }, true);
    expect(r.dos).toEqual({});
    expect(withDos(r, true, 0.05).dos).toEqual({ kspacing: 0.05 });
    expect("dos" in withDos(r, false)).toBe(false);
    expect(dosCurves(DOS, "element").map((c) => [c.name, c.y])).toEqual([["Total", [1, 2, 3]], ["B", [0.6, 0.7, 0.8]], ["N", [1, 1, 1]]]);
    expect(dosCurves(DOS, "orbital").map((c) => c.name)).toEqual(["Total", "B s", "B p", "N p"]);
    const spin: QeDos = { ...DOS, spin: true, total: { up: [1, 1, 1], down: [2, 2, 2] }, projected: [] };
    expect(dosCurves(spin, "element").map((c) => [c.name, c.y[0]])).toEqual([["Total ↑", 1], ["Total ↓", -2]]);
    expect(fmtHours(0.5)).toBe("30 min");
    expect(fmtHours(17.75)).toBe("17 h 45 min");
    expect(nextBandsSeed("eu", ["eu"])).toBe("eu_bands2");                                    // a run from eu's SCF
    expect(nextBandsSeed("eu", ["eu", "eu_bands2"])).toBe("eu_bands3");
    expect(nextBandsSeed("eu_bands2", ["eu", "eu_bands2"])).toBe("eu_bands3");                // not eu_bands2_bands2
    expect(nextBandsSeed(null, [])).toBe("run_bands2");
    expect(nextBandsSeed("x".repeat(70), []).length).toBeLessThanOrEqual(60);
    expect(nextScfSeed("eu", ["eu"])).toBe("eu_scf2");                                         // a run continuing eu's SCF
    expect(nextScfSeed("eu_scf2", ["eu", "eu_scf2"])).toBe("eu_scf3");
    expect(nextScfSeed("eu_bands2", ["eu"])).toBe("eu_scf2");
    expect(nextScfSeed("x".repeat(70), []).length).toBeLessThanOrEqual(60);
    expect(fromRunParams({ job_id: "j", seed: "s" })).toEqual({ from_run: "j" });
    expect(fromRunParams({ job_id: "j", seed: "s", mode: "reuse" })).toEqual({ from_run: "j" });
    expect(fromRunParams({ job_id: "j", seed: "s", mode: "continue" })).toEqual({ from_run: "j", scf: "continue" });
  });

  it("figures: the DOS against E - E_F, the compared runs' bands with the path's nodes", () => {
    const f = dosFigure(DOS, "element", -5, 5);
    expect(f.data[0].x).toEqual([-1.5, -0.5, 0.5]);
    expect(f.data.map((t: any) => t.name)).toEqual(["Total", "B", "N"]);
    const c = compareFigure({ same_path: true, note: "", rows: [], runs: [
      { job_id: "a", seed: "a", name: null, fermi_eV: 0, x: [0, 1], ticks: [[0, "Γ"], [1, "K"]], lsda: false, bands: [[-1, -1], [1, 1]] },
      { job_id: "b", seed: "b", name: null, fermi_eV: 0, x: [0, 1], ticks: [[0, "Γ"], [1, "K"]], lsda: true, up: [[0, 0]], down: [[0.5, 0.5]] }] }, -3, 3);
    expect(c.data).toHaveLength(4);
    expect(c.data.filter((t: any) => t.showlegend).map((t: any) => t.name)).toEqual(["a", "b ↑", "b ↓"]);
    expect(c.data[3].line.dash).toBe("dash");
    expect(c.layout.xaxis.ticktext).toEqual(["Γ", "K"]);
  });
});

describe("DFT module: density of states", () => {
  it("draws the run's DOS per element, then per orbital", async () => {
    stub([], (c) => (c.path === "/dft/runs/j1/dos" ? json(DOS) : null));
    wrap(<DosView jobId="j1" />);
    expect(await screen.findByText(/3 traces: Total, B, N/)).toBeInTheDocument();
    expect(screen.getByText(/12 × 12 × 1 k-mesh/)).toBeInTheDocument();
    await userEvent.click(screen.getByText("Per element and orbital"));
    expect(await screen.findByText(/4 traces: Total, B s, B p, N p/)).toBeInTheDocument();
  });
});

describe("DFT module: hours this month", () => {
  it("used and left, none left, none in the plan", () => {
    const { rerender } = wrap(<BudgetLine budget={{ hours: 20, used: 2.5, left: 17.5 }} />);
    expect(screen.getByTestId("qe-budget")).toHaveTextContent("2 h 30 min of 20 h used, 17 h 30 min left");
    rerender(<MantineProvider><BudgetLine budget={{ hours: 20, used: 20.2, left: 0 }} /></MantineProvider>);
    expect(screen.getByTestId("qe-budget")).toHaveTextContent("none left until the 1st");
    rerender(<MantineProvider><BudgetLine budget={{ hours: 0, used: 0, left: 0 }} /></MantineProvider>);
    expect(screen.getByTestId("qe-budget")).toHaveTextContent("no Quantum ESPRESSO hours");
  });
});

const RUN = (id: string, extra: object = {}) => ({ job_id: id, status: "succeeded", seed: id, name: "hBN", template: null, created_at: "2026-10-01T10:00:00",
  wall_seconds: 70, error: "", settings: { protocol: "balanced", library: "SSSP", cutoffs: "60 / 480 Ry", kmesh: "12 x 12 x 1", spin: "none", hubbard: "-",
    moments: "-", dos: "-" }, gap_eV: 4.6, fermi_energy_eV: -1, seconds: 65, has_dos: false, has_bands: true, provenance_file: `p-${id}`,
  zip_file: null, ...extra });

describe("DFT module: runs", () => {
  it("lists the runs; show, duplicate, compare two", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/projects/p1/runs") return json([RUN("r2", { has_dos: true, has_spin: true }), RUN("r1"), RUN("bad", { status: "failed", error: "SCF did not converge", has_bands: false })]);
      if (c.path === "/jobs/r1") return json({ id: "r1", params: { recipe: { name: "from r1" }, template: "hbn" } });
      if (c.path === "/dft/compare") return json({ same_path: true, note: "", runs: [
        { job_id: "r2", seed: "r2", name: null, fermi_eV: 0, x: [0, 1], ticks: [[0, "Γ"], [1, "K"]], lsda: false, bands: [[0, 1]] },
        { job_id: "r1", seed: "r1", name: null, fermi_eV: 0, x: [0, 1], ticks: [[0, "Γ"], [1, "K"]], lsda: false, bands: [[0, 1]] }],
        rows: [{ key: "cutoffs", label: "Cutoffs (ecutwfc / ecutrho)", values: ["60 / 480 Ry", "80 / 640 Ry"], differs: true, result: false },
          { key: "spin", label: "Spin", values: ["none", "none"], differs: false, result: false },
          { key: "gap", label: "Gap along the path", values: ["4.6 eV", "4.7 eV"], differs: true, result: true }] });
      return null;
    });
    const onShow = vi.fn(), onDuplicate = vi.fn();
    wrap(<RunHistory projectId="p1" current="r2" onShow={onShow} onDuplicate={onDuplicate} />);
    const table = await screen.findByTestId("run-history");
    await within(table).findByText("SCF did not converge");
    expect(within(table).getByText("DOS")).toBeInTheDocument();
    expect(within(table).getByText("spin")).toBeInTheDocument();                         // it has a spin texture
    expect(screen.getByRole("button", { name: "show r2" })).toBeDisabled();             // the one on screen
    expect(screen.getByRole("button", { name: "show bad" })).toBeDisabled();            // failed: nothing to show
    await userEvent.click(screen.getByRole("button", { name: "show r1" }));
    expect(onShow).toHaveBeenCalledWith("r1");
    await userEvent.click(screen.getByRole("button", { name: "duplicate r1" }));
    await waitFor(() => expect(onDuplicate).toHaveBeenCalledWith({ name: "from r1" }, "hbn"));
    expect(screen.getByRole("checkbox", { name: "compare bad" })).toBeDisabled();
    expect(screen.getByTestId("compare-runs")).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: "compare r2" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "compare r1" }));
    await userEvent.click(screen.getByTestId("compare-runs"));
    const cmp = await screen.findByTestId("compare-table");
    expect(calls.find((c) => c.path === "/dft/compare")!.body).toEqual({ job_ids: ["r2", "r1"], emin: -6, emax: 6 });
    expect(within(cmp).getByText("80 / 640 Ry").closest("tr")).toHaveAttribute("data-differs", "true");
    expect(screen.getByText(/2 traces: r2, r1/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Only the settings that differ"));
    expect(within(cmp).queryByText("Spin")).toBeNull();
    expect(within(cmp).getByText("Gap along the path")).toBeInTheDocument();
  });

  it("a running or queued run can be shown, to follow it", async () => {
    stub([], (c) => (c.path === "/dft/projects/p1/runs"
      ? json([RUN("live", { status: "running", has_bands: false }), RUN("next", { status: "queued", has_bands: false })]) : null));
    const onShow = vi.fn();
    wrap(<RunHistory projectId="p1" current="old" onShow={onShow} onDuplicate={vi.fn()} />);
    await userEvent.click(await screen.findByRole("button", { name: "show live" }));
    expect(onShow).toHaveBeenCalledWith("live");
    expect(screen.getByRole("button", { name: "show next" })).toBeEnabled();
    expect(screen.getByText("waiting for the QE worker")).toBeInTheDocument();
  });

  it("offers a run's kept SCF: its relaxed recipe without the relaxation", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/projects/p1/runs") return json([RUN("kept", { status: "failed", error: "bands failed", has_bands: false, scf_kept: true,
        scf_converged: false, scf_accuracy_Ry: 8.6e-7 }), RUN("gone")]);
      if (c.path === "/jobs/kept") return json({ id: "kept", params: { recipe: { name: "eu", relax: {} } },
        result: { relaxed_recipe: { name: "eu relaxed", relax: {} } } });
      return null;
    });
    const onFromScf = vi.fn();
    wrap(<RunHistory projectId="p1" onShow={vi.fn()} onDuplicate={vi.fn()} onFromScf={onFromScf} />);
    await screen.findByTestId("run-history");
    expect(screen.queryByRole("button", { name: "from the SCF of gone" })).toBeNull();      // no kept density
    await userEvent.click(await screen.findByRole("button", { name: "from the SCF of kept" }));
    expect(screen.getByTestId("scf-unconverged")).toHaveTextContent("SCF not converged (8.6e-7 Ry)");
    expect(screen.getByTestId("status-scf-kept")).toHaveTextContent("failed · SCF kept");          // orange, not red
    expect(screen.getAllByTestId("status-scf-kept")).toHaveLength(1);                             // "gone" kept nothing
    await waitFor(() => expect(onFromScf).toHaveBeenCalledWith({ name: "eu relaxed" },
      { job_id: "kept", seed: "kept", converged: false, accuracy_Ry: 8.6e-7, mode: "reuse" }, "kept_bands2"));
    expect(screen.queryByRole("button", { name: "continue the SCF of gone" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "continue the SCF of kept" }));            // P2
    await waitFor(() => expect(onFromScf).toHaveBeenLastCalledWith({ name: "eu relaxed" },
      { job_id: "kept", seed: "kept", converged: false, accuracy_Ry: 8.6e-7, mode: "continue" }, "kept_scf2"));
  });
});

describe("DFT module: runs - continuing a relaxed run's SCF, and why there is none (P2)", () => {
  it("Continue on a vc-relax run loads its relaxed recipe: the relaxed cell, no relaxation", async () => {
    const relaxed = { name: "Si", structure: { lattice: { ibrav: 0, vectors: [[0, 2.74, 2.74], [2.74, 0, 2.74], [2.74, 2.74, 0]] },
      positions: "crystal", atoms: [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]] }, electrons: { conv_thr: 1e-12 } };
    stub([], (c) => {
      if (c.path === "/dft/projects/p1/runs") return json([RUN("g6_si", { scf_kept: true, scf_converged: true })]);
      if (c.path === "/jobs/g6_si") return json({ id: "g6_si", params: { recipe: { ...relaxed, structure: { ...relaxed.structure,
        lattice: { ibrav: 2, celldm: { 1: 10.2 } } }, relax: { forc_conv_thr: 1e-5, cell: { cell_dofree: "ibrav", press_conv_thr: 0.1 } } } },
        result: { relaxed_recipe: relaxed } });
      return null;
    });
    const onFromScf = vi.fn();
    wrap(<RunHistory projectId="p1" onShow={vi.fn()} onDuplicate={vi.fn()} onFromScf={onFromScf} />);
    await userEvent.click(await screen.findByRole("button", { name: "continue the SCF of g6_si" }));
    await waitFor(() => expect(onFromScf).toHaveBeenCalled());
    const [recipe, run, seed] = onFromScf.mock.lastCall!;
    expect("relax" in recipe).toBe(false);
    expect(recipe.structure.lattice).toEqual(relaxed.structure.lattice);             // the relaxed cell
    expect(recipe.electrons.conv_thr).toBe(1e-12);
    expect(run).toMatchObject({ job_id: "g6_si", mode: "continue" });
    expect(seed).toBe("g6_si_scf2");
  });

  it("a run with no kept SCF says why, with the buttons greyed", async () => {
    stub([], (c) => (c.path === "/dft/projects/p1/runs" ? json([
      RUN("dft-si", { scf_kept: false, scf_missing: "an illustrative project's run keeps no charge density: run the SCF again" }),
      RUN("old", { scf_kept: false, scf_missing: "its charge density has expired (kept 30 days): run the SCF again" }),
      RUN("live", { status: "running", has_bands: false, scf_kept: false, scf_missing: null })]) : null));
    wrap(<RunHistory projectId="p1" onShow={vi.fn()} onDuplicate={vi.fn()} onFromScf={vi.fn()} />);
    await screen.findByTestId("run-history");
    const missing = await screen.findAllByTestId("scf-missing");
    expect(missing).toHaveLength(2);                                                  // not for the running one
    for (const b of within(missing[1]).getAllByRole("button")) expect(b).toBeDisabled();
    expect(screen.queryByRole("button", { name: "continue the SCF of old" })).toBeNull();
    await userEvent.hover(missing[1]);
    expect(await screen.findByText(/expired \(kept 30 days\)/)).toBeInTheDocument();
  });
});
