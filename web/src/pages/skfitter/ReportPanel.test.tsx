// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Phase C2: the fit report panel (audit bug 7).
import { MantineProvider } from "@mantine/core";
import { render, screen, within } from "@testing-library/react";
import { formatSeconds, reportLines, type ReportExtra } from "../../lib/skfitter";
import { ReportPanel } from "./ResultStep";

const base: ReportExtra = { n_params: 14, at_bounds: [], stopped: false, wall_s: 9.2, gaps_near_fermi: { rms_meV: 12.345,
  median_relative: 0.24, n_pairs: 18 }, extra_kpoints: null, spin_texture: null, overlap_min_eig: { path: 0.31, bz: 0.2876 } };

const row = (label: string) => screen.getAllByRole("row").find((r) => within(r).queryByText(label))!;

describe("fit report", () => {
  it("lists the parts that apply", () => {
    render(<MantineProvider><ReportPanel rx={base} /></MantineProvider>);
    expect(row("Parameters")).toHaveTextContent("14 free · fit took 9.2 s");
    expect(row("At a bound")).toHaveTextContent("none");
    expect(row("Gaps near E_F")).toHaveTextContent("12.35 meV RMS, median relative error 24 % (18 pairs within 0.5 eV)");
    expect(row("Overlap S(k), smallest eigenvalue")).toHaveTextContent("path 0.3100, zone 0.2876");
    expect(screen.queryByText(/Off-path/)).toBeNull();
    expect(screen.queryByText("Stopped early")).toBeNull();
  });
  it("marks a stopped fit, parameters at a bound and a nearly singular overlap in amber", () => {
    render(<MantineProvider><ReportPanel rx={{ ...base, stopped: true, at_bounds: ["v_B_pz-N_pz_ppp_0"],
      overlap_min_eig: { path: 0.2, bz: 0.01 } }} /></MantineProvider>);
    expect(row("Stopped early")).toHaveAttribute("data-tone", "warn");
    expect(row("At a bound")).toHaveTextContent("1: v_B_pz-N_pz_ppp_0");
    expect(row("At a bound")).toHaveAttribute("data-tone", "warn");
    expect(row("Overlap S(k), smallest eigenvalue")).toHaveAttribute("data-tone", "warn");
    expect(row("Parameters")).not.toHaveAttribute("data-tone");
  });
  it("off-path k-points, the spin texture, no levels near E_F, a loaded fit", () => {
    const lines = reportLines({ ...base, wall_s: null, overlap_min_eig: null, gaps_near_fermi: { rms_meV: null, median_relative: null, n_pairs: 0 },
      extra_kpoints: { fit: { n_k: 96, rmse_meV: 21.5, near_fermi_meV: 9.25 }, holdout: { n_k: 32, rmse_meV: 25 } },
      spin_texture: { path: { n_states: 40, median_dev: 0.1234, rms_dev: 0.2, aligned: 0.7, median_cos: 0.9 } } });
    const m = Object.fromEntries(lines.map(([l, v, t]) => [l, [v, t]]));
    expect(m["Parameters"][0]).toBe("14 free");
    expect(m["Gaps near E_F"][0]).toBe("no levels near E_F");
    expect(m["Off-path, fitted"][0]).toBe("21.50 meV RMS over 96 k-points, 9.25 meV within 1 eV of E_F");
    expect(m["Off-path, held out"][0]).toBe("25.00 meV RMS over 32 k-points");
    expect(m["Spin texture (path)"]).toEqual(["median |Δσ| 0.123 over 40 states, 70 % aligned with DFT", "warn"]);
    expect(reportLines({ ...base, spin_texture: {} }).find(([l]) => l === "Spin texture")?.[1]).toMatch(/nothing to compare/);
    expect([formatSeconds(4.25), formatSeconds(75), formatSeconds(600), formatSeconds(7200)]).toEqual(["4.3 s", "75 s", "10 min", "2.0 h"]);
  });
});
