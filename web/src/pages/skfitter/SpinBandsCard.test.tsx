// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Phase C5: the bands resolved by spin - (a) collinear up / down, (b) the spin texture of the model and DFT.
import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { collinearSpinFigure, textureSpinFigure } from "../../components/SkfitterPlots";
import type { FitResult } from "../../lib/skfitter";
import { SpinBandsCard } from "./SpinBandsCard";

vi.mock("../../components/Plot", () => ({
  Plot: ({ data, layout }: { data: any[]; layout: any }) => (
    <div data-testid="plot" data-title={layout.title.text} data-traces={data.length}
      data-names={[...new Set(data.map((d) => d.name))].join("|")} />),
}));

const base = { x: [0, 1, 2], ticks: [0, 2], tick_labels: ["Γ", "K"] } as unknown as FitResult;
const collinear = { ...base, spin_bands: { kind: "collinear", dft_up: [[-1, -0.9, -0.8]], dft_down: [[-0.5, -0.4, -0.3]],
  tb_up: [[-1.01, null, -0.81]], tb_down: [[null, -0.41, null]] } } as unknown as FitResult;
const texture = { ...base, spin_bands: { kind: "texture", tb_e: [[-0.2, -0.1, 0.1], [-0.2, -0.05, 0.2]],
  tb_s: [[[0, 0, 0], [0, 0, 0]], [[0, 0, 0], [0, 0, 0]], [[null, 0.9, -1], [null, -0.9, 1]]],
  dft_e: [[-0.21, -0.1, 0.1], [-0.21, -0.05, 0.21]],
  dft_s: [[[0, 0, 0], [0, 0, 0]], [[0, 0, 0], [0, 0, 0]], [[null, 1, -1], [null, -1, 1]]] } } as unknown as FitResult;

describe("spin-resolved bands", () => {
  it("figures: up / down lines; spin as marker colour, grey where not defined", () => {
    const f = collinearSpinFigure(collinear, collinear.spin_bands as any, "both");
    expect(f.data.map((d: any) => d.name)).toEqual(["DFT spin up", "model, ⟨σz⟩ > 0", "DFT spin down", "model, ⟨σz⟩ < 0"]);
    expect(collinearSpinFigure(collinear, collinear.spin_bands as any, "down").data).toHaveLength(2);
    const sb = texture.spin_bands as any;
    const t = textureSpinFigure(texture, sb.tb_e, sb.tb_s[2], "Model ⟨σz⟩", [-1, 1]);
    expect(t.data[0].x).toEqual([0, 0]);                                     // the two states at Γ: not defined
    expect(t.data[1].marker.color).toEqual([0.9, -1, -0.9, 1]);
    expect(t.data[1].marker.cmin).toBe(-1);
  });
  it("a collinear magnet: one plot, switch to one spin", async () => {
    render(<MantineProvider><SpinBandsCard r={collinear} /></MantineProvider>);
    expect(screen.getByText("Bands by spin")).toBeInTheDocument();
    expect(screen.getByTestId("plot")).toHaveAttribute("data-traces", "4");
    await userEvent.click(screen.getByRole("radio", { name: "Spin up" }));
    expect(screen.getByTestId("plot")).toHaveAttribute("data-names", "DFT spin up|model, ⟨σz⟩ > 0");
  });
  it("a spin texture: model and DFT side by side, per component", async () => {
    render(<MantineProvider><SpinBandsCard r={texture} /></MantineProvider>);
    const titles = () => screen.getAllByTestId("plot").map((p) => p.getAttribute("data-title"));
    expect(titles()).toEqual(["Model ⟨σz⟩", "DFT ⟨σz⟩"]);
    await userEvent.click(screen.getByRole("radio", { name: "⟨σx⟩" }));
    expect(titles()).toEqual(["Model ⟨σx⟩", "DFT ⟨σx⟩"]);
  });
  it("without the DFT spin texture: says how to add it", () => {
    const sb = { ...(texture.spin_bands as any), dft_s: undefined };
    render(<MantineProvider><SpinBandsCard r={{ ...texture, spin_bands: sb } as FitResult} /></MantineProvider>);
    expect(screen.getAllByTestId("plot")[1]).toHaveAttribute("data-title", "DFT (no spin texture given)");
    expect(screen.getByText(/Add the bands.x spin texture in the DFT step/)).toBeInTheDocument();
  });
});
