// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import haldane from "./fixtures/haldane.json";
import { PropertyResultView } from "./PropertyResultView";

const base = haldane.dos as any;
const shc = (check: unknown) => ({ ...base, calculator: { ...base.calculator, id: "geometric.shc", title: "Spin Hall conductivity" },
  engine: "wannierberri", engine_info: { route: "w90", symmetry_check: check } });
const wrap = (node: React.ReactNode) => render(<MantineProvider>{node}</MantineProvider>);

describe("the symmetry check of an unsymmetrised result", () => {
  it("shows the group, the largest forbidden component and the allowed scale (EuMn2Bi2 O2, degen 1e-3)", () => {
    wrap(<PropertyResultView r={shc({
      checked: true, kind: "shc", group: "2 operations (0 with time reversal)", operations: 2, primed: 0,
      moments_from: "the starting moments (the QE recipe)", rule: "SHC σ^s_αβ: ...", assumption: "intrinsic (Fermi-sea, T-even) spin Hall conductivity",
      allowed: Array(13).fill("a"), forbidden: Array(14).fill("f"),
      max_forbidden: { value: -168.9, component: "σ^z_zz", efermi: -0.44 }, allowed_scale: 1756,
      at_fermi: { efermi: 0, max_forbidden: 1.93, allowed_scale: 67.7, residual: 1.93 },
      residual: { value: 549, efermi: 1.11 }, ratio: 0.31, flagged: true })} />);
    const box = screen.getByTestId("symmetry-check");
    expect(box).toHaveTextContent("forbidden components large");
    expect(box).toHaveTextContent("14 of 27 components");
    expect(box).toHaveTextContent("largest 169 (ħ/e) S/cm (σ^z_zz at E − E_F = -0.440 eV)");
    expect(box).toHaveTextContent("2 operations (0 with time reversal) - from the starting moments");
    expect(box).toHaveTextContent("Covers the intrinsic (Fermi-sea, T-even) spin Hall conductivity");
  });

  it("warns only within the window; the grid's edge is a note (EuMn2Bi2 O0 AHC at aa04415)", () => {
    wrap(<PropertyResultView r={shc({
      checked: true, kind: "ahc", group: "12 operations (6 with time reversal), with P·T", moments_from: "the converged moments",
      allowed: [], forbidden: ["σ_yz", "σ_zx", "σ_xy"], allowed_scale: 0,
      max_forbidden: { value: -31.36, component: "σ_xy", efermi: -1.49 }, residual: { value: 31.36, efermi: -1.49 },
      at_fermi: { efermi: 0, max_forbidden: 0.4, allowed_scale: 0, residual: 0.4 }, flagged: false, note_outside: true,
      window: { half_width_eV: 0.5, energies_eV: [0, 0.16], points: 101 },
      in_window: { worst: 5.85, efermi: -0.5, allowed_scale: 0, component: "σ_xy", value: 5.85, over: false },
      outside_window: { worst: 31.36, efermi: -1.49, allowed_scale: 0, component: "σ_xy", value: -31.36, over: true } })} />);
    const box = screen.getByTestId("symmetry-check");
    expect(box).toHaveTextContent("forbidden components small within ±0.5 eV");
    expect(box).toHaveTextContent("±0.5 eV around E_F and +0.000 eV, +0.160 eV: largest 5.85");
    expect(box).toHaveTextContent("largest 31.4 (ħ/e) S/cm (σ_xy) at E − E_F = -1.490 eV, allowed up to 0 (a note, not a warning)");
  });

  it("says why when no check was made, and shows nothing without one", () => {
    wrap(<PropertyResultView r={shc({ checked: false, why_not: "the tb route: ..." })} />);
    expect(screen.getByTestId("symmetry-check")).toHaveTextContent("Symmetry check not made: the tb route");
  });

  it("shows nothing for a result without a check", () => {
    wrap(<PropertyResultView r={base} />);
    expect(screen.queryByTestId("symmetry-check")).toBeNull();
  });
});
