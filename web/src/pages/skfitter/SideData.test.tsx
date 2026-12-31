// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Phase C0: the off-path k-points and the spin texture - what the DFT step read, and their set-up controls.
import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import type { Cfg, DftResult, FitOptions } from "../../lib/skfitter";
import { SideDataInfo } from "./DftStep";
import { SideDataPanel } from "./ModelOptions";

const spin = { code: "espresso", kpoints: 120, bands: 52, pairs_share: 0.42, max_norm_near_fermi: 0.98, per_site: false };
const dft = (files: Record<string, string>, extra = false, code = "espresso", soc = true) => ({
  meta: { dft_code: code, soc }, dft: { code, files, cache_file: "c" },
  ...(files.qe_spin ? { spin } : {}), ...(extra ? { extra: { kpoints: 64, bands: 52, efermi: -1.2 } } : {}),
}) as unknown as DftResult;

function Panel({ d, initial }: { d: DftResult; initial: Partial<Cfg> }) {
  const [cfg, setCfgState] = useState<Cfg>({ orbital_config: { W: ["d"] }, include_soc: true, ...initial } as Cfg);
  const [opts, setOptsState] = useState<FitOptions>({ spin_weight: 0 } as FitOptions);
  return (
    <>
      <SideDataPanel dft={d} cfg={cfg} opts={opts} setCfg={(p) => setCfgState({ ...cfg, ...p })} setOpts={(p) => setOptsState({ ...opts, ...p })} />
      <pre data-testid="state">{JSON.stringify({ cfg, opts })}</pre>
    </>
  );
}
const state = () => JSON.parse(screen.getByTestId("state").textContent ?? "{}");

describe("off-path k-points and spin texture", () => {
  it("shows what the DFT step read", () => {
    render(<MantineProvider><SideDataInfo dft={dft({ qe_xml: "x", qe_spin: "s" }, true)} /></MantineProvider>);
    expect(screen.getByTestId("side-data")).toHaveTextContent("120 k-points × 52 bands, 42 % of the states in degenerate pairs");
    expect(screen.getByTestId("side-data")).toHaveTextContent("Off-path k-points: 64 k-points × 52 bands");
  });
  it("shows nothing without side data, and the vasprun.xml note for a non-collinear VASP run", () => {
    const { container } = render(<MantineProvider><SideDataInfo dft={dft({ qe_xml: "x" })} /></MantineProvider>);
    expect(container.querySelector("[data-testid=side-data]")).toBeNull();
    render(<MantineProvider><SideDataInfo dft={dft({ vasprun: "v" }, false, "vasp")} /></MantineProvider>);
    expect(screen.getByTestId("side-data")).toHaveTextContent("read from vasprun.xml");
  });
  it("sets the off-path weight and held-out share, and the spin weight only with the spin texture on", async () => {
    render(<MantineProvider><Panel d={dft({ qe_xml: "x", qe_spin: "s", extra_xml: "e" }, true)}
      initial={{ extra_kpoints: { weight: 1, holdout: 0.2, seed: 0 }, spin_texture: false }} /></MantineProvider>);
    const fitOff = screen.getByRole("checkbox", { name: "Fit the off-path k-points (64)" });
    expect(fitOff).toBeChecked();
    const held = screen.getByRole("textbox", { name: "held out (share)" });
    await userEvent.tripleClick(held);
    await userEvent.keyboard("0.35");
    expect(state().cfg.extra_kpoints).toEqual({ weight: 1, holdout: 0.35, seed: 0 });
    const weights = screen.getAllByRole("textbox", { name: "weight" });
    expect(weights[1]).toBeDisabled();                                  // the spin weight, spin texture off
    await userEvent.click(screen.getByRole("checkbox", { name: "Spin texture ⟨σ⟩" }));
    expect(state().cfg.spin_texture).toBe(true);
    expect(screen.getAllByRole("textbox", { name: "weight" })[1]).not.toBeDisabled();
    await userEvent.click(fitOff);                                       // read, only checked: not fitted
    expect(state().cfg.extra_kpoints).toBeNull();
    expect(screen.queryByRole("textbox", { name: "held out (share)" })).toBeNull();
  });
  it("needs spin-orbit coupling for the spin texture", () => {
    render(<MantineProvider><Panel d={dft({ qe_xml: "x", qe_spin: "s" })} initial={{ include_soc: false }} /></MantineProvider>);
    expect(screen.getByRole("checkbox", { name: "Spin texture ⟨σ⟩" })).toBeDisabled();
    expect(screen.getByText(/fitted with spin-orbit coupling on/)).toBeInTheDocument();
  });
});
