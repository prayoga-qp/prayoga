// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's spin texture (ST-2): the bands coloured by a spin component, degenerate pairs grey.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { withSpinTexture, type QeSpinTexture } from "../../lib/qe";
import { marchingSquares, pairedKeys, spinFigure, spinMapFigure, SpinTextureView } from "./SpinTexture";

vi.mock("../../components/Plot", () => ({
  PALETTE: ["#111"],
  Plot: ({ data }: { data: any[] }) => <div data-testid="plot">{data.length} traces · {data[2].x.length} coloured · {data[1].x.length} grey
    · cmin {data[2].marker.cmin}</div>,
}));

const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);
afterEach(() => vi.unstubAllGlobals());

// three k-points, bands 13 and 14 (pw.x numbers); the two are a Kramers pair at the first k-point (Gamma)
const TEX: QeSpinTexture = {
  format: "prayog-qe-spin-texture", version: 1, layout: "path",
  frame: { spin_axes: "cartesian", lattice_A: [[1, 0, 0], [0, 1, 0], [0, 0, 1]], reciprocal_inv_A: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] },
  x: [0, 0.5, 1], ticks: [[0, "Γ"], [1, "K"]], k_frac: [[0, 0, 0], [0.17, 0.17, 0], [0.33, 0.33, 0]],
  band_index: [13, 14], bands_total: 40, energy_reference: "absolute",
  energies_eV: [[-1.2, -1.2], [-1.0, -0.8], [-0.9, -0.5]], fermi_eV: -0.2,
  sx: [[0.1, -0.1], [0, 0], [0.6, 0]], sy: [[0, 0], [0, 0], [0.8, 0]], sz: [[0.5, -0.5], [1, -1], [0, -0.9]], window_eV: [-3, 3],
  pairs: { rule: "threshold", pair_tol_meV: 5, by_k: [[[13, 14]], [], []], max_split_meV: 0, marked_states: 2, kramers_at_trim: true,
    symmetry: { pt: false, magnetic: false } },
};

describe("spin texture: figure", () => {
  it("pairs by k-point and band, grey for paired states, the component's colours", () => {
    expect([...pairedKeys(TEX)]).toEqual(["0:13", "0:14"]);
    const f = spinFigure(TEX, "sz");
    expect(f.data).toHaveLength(3);
    expect(f.data[1].x).toHaveLength(2);                                               // the pair at Gamma
    expect(f.data[2].marker.color).toEqual([1, 0, -1, -0.9]);                          // band 13 at k 1, 2, then band 14
    expect(f.data[2].marker.cmin).toBe(-1);
    expect(f.data[2].y[0]).toBeCloseTo(-0.8);                                          // E - E_F
    expect(f.data[0].x.filter((v: number | null) => v === null)).toHaveLength(2);     // one line per band
    expect(f.layout.xaxis.ticktext).toEqual(["Γ", "K"]);
    const ip = spinFigure(TEX, "inplane");
    expect(ip.data[2].marker.cmin).toBe(0);
    expect(ip.data[2].marker.color[1]).toBeCloseTo(1);                                 // |(0.6, 0.8)|
  });

  it("the recipe switch", () => {
    expect(withSpinTexture({ name: "x" }, true)).toEqual({ name: "x", spin_texture: true });
    expect("spin_texture" in withSpinTexture({ name: "x", spin_texture: { pair_tol_meV: 2 } }, false)).toBe(false);
  });
});

describe("spin texture: the tab", () => {
  it("asks for the window, draws σz then σx; a P·T crystal says why everything is grey", async () => {
    const paths: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      paths.push(path);
      if (path.startsWith("/dft/runs/j1/spin_texture")) return json(TEX);
      if (path.startsWith("/dft/runs/j2/spin_texture"))
        return json({ ...TEX, pairs: { ...TEX.pairs, rule: "PT", by_k: [[[13, 14]], [[13, 14]], [[13, 14]]], marked_states: 6 } });
      return json({ detail: "not found" }, 404);
    }));
    const { unmount } = wrap(<SpinTextureView jobId="j1" />);
    expect(await screen.findByText(/3 traces · 4 coloured · 2 grey · cmin -1/)).toBeInTheDocument();
    expect(paths[0]).toBe("/dft/runs/j1/spin_texture?emin=-3&emax=3");
    expect(screen.getByText(/2 of 40 bands in the window/)).toBeInTheDocument();
    expect(screen.queryByTestId("spin-pt")).toBeNull();
    await userEvent.click(screen.getByText("|σ in-plane|"));
    expect(await screen.findByText(/cmin 0/)).toBeInTheDocument();
    unmount();
    wrap(<SpinTextureView jobId="j2" />);
    expect(await screen.findByTestId("spin-pt")).toHaveTextContent(/inversion × time reversal/);
    expect(await screen.findByText(/0 coloured · 6 grey/)).toBeInTheDocument();
  });
});

// a Rashba pair on a 21 x 21 grid around the centre: E = k^2 -+ 0.2 |k|, spins tangential, opposite on the two bands
function rashba(): QeSpinTexture {
  const n = 21, xs = [...Array(n).keys()].map((i) => -0.5 + i * 0.05);
  const e: number[][] = [], sx: number[][] = [], sy: number[][] = [], sz: number[][] = [];
  xs.forEach((y) => xs.forEach((x) => {
    const k = Math.hypot(x, y) || 1e-9;
    e.push([k * k - 0.2 * k, k * k + 0.2 * k]);
    sx.push([-y / k, y / k]); sy.push([x / k, -x / k]); sz.push([0, 0]);
  }));
  return { ...TEX, layout: "grid", x: [], ticks: [], k_frac: [], band_index: [7, 8], bands_total: 20, energies_eV: e, fermi_eV: 0,
    sx, sy, sz, window_eV: [-3, 3], pairs: { ...TEX.pairs, by_k: e.map((_, i) => (i === 220 ? [[7, 8] as [number, number]] : [])) },
    grid: { plane: "kxky", n, extent_inv_A: 1, centre_frac: [0, 0, 0.5], centre_cart_inv_A: [0, 0, 0.9], kx_inv_A: xs, ky_inv_A: xs } };
}

describe("spin maps (ST-4)", () => {
  it("marching squares: a circle", () => {
    const xs = [...Array(41).keys()].map((i) => -1 + i * 0.05);
    const segs = marchingSquares(xs.map((y) => xs.map((x) => Math.hypot(x, y))), xs, xs, 0.5);
    const r = segs.map(({ seg }) => Math.hypot((seg[0] + seg[2]) / 2, (seg[1] + seg[3]) / 2));
    expect(segs.length).toBeGreaterThan(40);
    expect(Math.min(...r)).toBeGreaterThan(0.49);
    expect(Math.max(...r)).toBeLessThan(0.51);
  });

  it("two Rashba circles with opposite winding, arrows tangential, none on the paired centre", () => {
    const f = spinMapFigure(rashba(), 0.05);
    expect(f.crossing).toEqual([7, 8]);
    const heads = f.data[2];
    expect(heads.x.length).toBeGreaterThan(20);
    // the winding: (k x sigma)_z has one sign on band 7's contour (outer circle) and the other on band 8's
    const wind = heads.customdata.map((d: number[], m: number) => {
      const x = heads.x[m] - 0.045 * d[1], y = heads.y[m] - 0.045 * d[2];
      return [d[0], Math.sign(x * d[2] - y * d[1])];
    });
    expect(new Set(wind.filter((w: number[]) => w[0] === 7).map((w: number[]) => w[1]))).toEqual(new Set([1]));
    expect(new Set(wind.filter((w: number[]) => w[0] === 8).map((w: number[]) => w[1]))).toEqual(new Set([-1]));
    expect(spinMapFigure(rashba(), -5).crossing).toEqual([]);
    expect(f.layout.yaxis.scaleanchor).toBe("x");
  });

  it("the tab shows a map for a grid run", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(rashba())));
    wrap(<SpinTextureView jobId="m1" />);
    expect(await screen.findByTestId("spin-map")).toHaveTextContent("21 × 21 k-points");
    expect(screen.getByTestId("spin-map-bands")).toHaveTextContent("bands at this energy: 7");
    expect(screen.queryByText("|σ in-plane|")).toBeNull();                                      // no path components
    const box = screen.getByRole("textbox", { name: "E − E_F (eV)" });
    await userEvent.clear(box);
    await userEvent.type(box, "-0.5");
    expect(await screen.findByText(/no band at this energy/)).toBeInTheDocument();             // below both bands
  });
});
