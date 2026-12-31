// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's spin texture (bands.x lsigma): the bands along the path coloured by a spin component. States in
// degenerate pairs (inversion x time reversal, Kramers pairs at the time-reversal invariant points, or a cancelling
// pair within the threshold) are grey: their spin is not defined state by state - not zero spin.
import { Alert, Group, SegmentedControl, Stack, Text } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ErrorBox } from "../../components/Errors";
import { Plot } from "../../components/Plot";
import { FreezablePlot, FreezeRun } from "../classes/FreezeHere";
import { qeSpinTexture, type QeSpinTexture } from "../../lib/qe";

export type SpinComponent = "sz" | "sx" | "sy" | "inplane";
const LABEL: Record<SpinComponent, string> = { sz: "⟨σ<sub>z</sub>⟩", sx: "⟨σ<sub>x</sub>⟩", sy: "⟨σ<sub>y</sub>⟩",
  inplane: "|⟨σ<sub>∥</sub>⟩|" };
const DIVERGING = [[0, "#2166ac"], [0.5, "#f2f2ef"], [1, "#b2182b"]];
const SEQUENTIAL = [[0, "#f2f2ef"], [1, "#6a3d9a"]];
const GREY = "#9a9893";
const GRID = "#e9e9e6";

/** The paired states as "k-index:band number" keys. */
export function pairedKeys(t: QeSpinTexture): Set<string> {
  const out = new Set<string>();
  (t.pairs?.by_k ?? []).forEach((row, i) => row.forEach(([n, m]) => { out.add(`${i}:${n}`); out.add(`${i}:${m}`); }));
  return out;
}

/** The bands (E - E_F) along the path: thin lines, the states coloured by the component, paired states grey. */
export function spinFigure(t: QeSpinTexture, comp: SpinComponent) {
  const ef = t.fermi_eV ?? 0;
  const paired = pairedKeys(t);
  const val = (i: number, j: number) => comp === "inplane" ? Math.hypot(t.sx[i][j], t.sy[i][j]) : t[comp][i][j];
  const lx: (number | null)[] = [], ly: (number | null)[] = [];
  const cx: number[] = [], cy: number[] = [], cc: number[] = [], cd: number[][] = [];
  const gx: number[] = [], gy: number[] = [], gd: number[][] = [];
  t.band_index.forEach((band, j) => {
    t.x.forEach((x, i) => {
      const y = t.energies_eV[i][j] - ef;
      lx.push(x); ly.push(y);
      const info = [band, t.sx[i][j], t.sy[i][j], t.sz[i][j]];
      if (paired.has(`${i}:${band}`)) { gx.push(x); gy.push(y); gd.push(info); }
      else { cx.push(x); cy.push(y); cc.push(val(i, j)); cd.push(info); }
    });
    lx.push(null); ly.push(null);
  });
  const hover = "band %{customdata[0]}<br>E − E<sub>F</sub> = %{y:.3f} eV<br>σ = (%{customdata[1]:.3f}, %{customdata[2]:.3f}, "
    + "%{customdata[3]:.3f})";
  const data: any[] = [
    { x: lx, y: ly, type: "scatter", mode: "lines", line: { color: "#d4d2cc", width: 1 }, hoverinfo: "skip", showlegend: false },
    { x: gx, y: gy, customdata: gd, type: "scatter", mode: "markers", name: "degenerate pair (spin not defined per state)",
      marker: { color: GREY, size: 5, symbol: "circle-open" }, hovertemplate: `${hover}<br>in a degenerate pair<extra></extra>` },
    { x: cx, y: cy, customdata: cd, type: "scatter", mode: "markers", name: LABEL[comp], showlegend: false,
      marker: { color: cc, size: 6, cmin: comp === "inplane" ? 0 : -1, cmax: 1,
        colorscale: comp === "inplane" ? SEQUENTIAL : DIVERGING, line: { width: 0.3, color: "#666" },
        colorbar: { title: { text: LABEL[comp] }, thickness: 12, len: 0.8 } },
      hovertemplate: `${hover}<extra></extra>` },
  ];
  const layout = {
    xaxis: { tickvals: t.ticks.map((k) => k[0]), ticktext: t.ticks.map((k) => k[1]), range: [t.x[0], t.x[t.x.length - 1]],
      gridcolor: GRID, zeroline: false },
    yaxis: { title: { text: "E − E<sub>F</sub> (eV)" }, range: t.window_eV, gridcolor: GRID, zeroline: false },
    shapes: [{ type: "line", xref: "paper", yref: "y", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: "#898781", dash: "dash", width: 1 } }],
    legend: { orientation: "h", x: 0, y: 1.08 }, margin: { l: 60, r: 20, t: 40, b: 40 },
  };
  return { data, layout };
}

// == constant-energy spin maps (spin_texture.map: layout "grid") =====================================================
type Seg = [number, number, number, number];
// the cell edges crossed for each corner pattern (bit 0: corner (i, j), 1: (i+1, j), 2: (i+1, j+1), 3: (i, j+1) above
// the level); edges 0 bottom, 1 right, 2 top, 3 left
const MS_EDGES: number[][][] = [[], [[3, 0]], [[0, 1]], [[3, 1]], [[1, 2]], [[3, 0], [1, 2]], [[0, 2]], [[3, 2]], [[2, 3]],
  [[0, 2]], [[0, 1], [2, 3]], [[1, 2]], [[1, 3]], [[0, 1]], [[0, 3]], []];

/** The contour of z (rows j along y, columns i along x) at ``level`` as line segments (marching squares, linear
 * interpolation along the cell edges), each with its cell (i, j). */
export function marchingSquares(z: number[][], xs: number[], ys: number[], level: number): { seg: Seg; i: number; j: number }[] {
  const out: { seg: Seg; i: number; j: number }[] = [];
  const at = (za: number, zb: number) => (zb === za ? 0.5 : (level - za) / (zb - za));
  for (let j = 0; j < ys.length - 1; j++) {
    for (let i = 0; i < xs.length - 1; i++) {
      const a = z[j][i], b = z[j][i + 1], c = z[j + 1][i + 1], d = z[j + 1][i];
      const idx = (a > level ? 1 : 0) | (b > level ? 2 : 0) | (c > level ? 4 : 0) | (d > level ? 8 : 0);
      if (idx === 0 || idx === 15) continue;
      const [x0, x1, y0, y1] = [xs[i], xs[i + 1], ys[j], ys[j + 1]];
      const edge = (e: number): [number, number] => e === 0 ? [x0 + at(a, b) * (x1 - x0), y0]
        : e === 1 ? [x1, y0 + at(b, c) * (y1 - y0)] : e === 2 ? [x0 + at(d, c) * (x1 - x0), y1] : [x0, y0 + at(a, d) * (y1 - y0)];
      for (const [e1, e2] of MS_EDGES[idx]) {
        const [p, q] = [edge(e1), edge(e2)];
        out.push({ seg: [p[0], p[1], q[0], q[1]], i, j });
      }
    }
  }
  return out;
}

/** The map at E - E_F = ``eRel``: each band's constant-energy contour (thin lines) and arrows of its in-plane spin
 * (sigma_x, sigma_y) along the contour, their heads coloured by sigma_z; states in degenerate pairs get no arrow. */
export function spinMapFigure(t: QeSpinTexture, eRel: number) {
  const g = t.grid!;
  const n = g.n, xs = g.kx_inv_A, ys = g.ky_inv_A, ef = t.fermi_eV ?? 0;
  const paired = pairedKeys(t);
  const lx: (number | null)[] = [], ly: (number | null)[] = [];
  const ax: (number | null)[] = [], ay: (number | null)[] = [];
  const hx: number[] = [], hy: number[] = [], hc: number[] = [], hd: number[][] = [];
  const len = 0.045 * g.extent_inv_A;
  const crossing: number[] = [];
  t.band_index.forEach((band, b) => {
    const z = ys.map((_, j) => xs.map((_, i) => t.energies_eV[j * n + i][b] - ef));
    const segs = marchingSquares(z, xs, ys, eRel);
    if (!segs.length) return;
    crossing.push(band);
    const step = Math.max(1, Math.round(segs.length / 160));
    segs.forEach(({ seg, i, j }, s) => {
      lx.push(seg[0], seg[2], null); ly.push(seg[1], seg[3], null);
      if (s % step) return;
      const corners = [j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i];
      if (corners.some((k) => paired.has(`${k}:${band}`))) return;
      const px = (seg[0] + seg[2]) / 2, py = (seg[1] + seg[3]) / 2;
      const tx = (px - xs[i]) / (xs[i + 1] - xs[i]), ty = (py - ys[j]) / (ys[j + 1] - ys[j]);
      const w = [(1 - tx) * (1 - ty), tx * (1 - ty), tx * ty, (1 - tx) * ty];
      const v = (c: number[][]) => corners.reduce((sum, k, m) => sum + w[m] * c[k][b], 0);
      const sx = v(t.sx), sy = v(t.sy), sz = v(t.sz);
      ax.push(px, px + len * sx, null); ay.push(py, py + len * sy, null);
      hx.push(px + len * sx); hy.push(py + len * sy); hc.push(sz); hd.push([band, sx, sy, sz]);
    });
  });
  const data: any[] = [
    { x: lx, y: ly, type: "scatter", mode: "lines", line: { color: "#9a9893", width: 1 }, hoverinfo: "skip", name: "constant-energy contours" },
    { x: ax, y: ay, type: "scatter", mode: "lines", line: { color: "#3d3a35", width: 1.4 }, hoverinfo: "skip", showlegend: false },
    { x: hx, y: hy, customdata: hd, type: "scatter", mode: "markers", showlegend: false,
      marker: { size: 6, color: hc, cmin: -1, cmax: 1, colorscale: DIVERGING, line: { width: 0.3, color: "#666" },
        colorbar: { title: { text: LABEL.sz }, thickness: 12, len: 0.8 } },
      hovertemplate: "band %{customdata[0]}<br>σ = (%{customdata[1]:.2f}, %{customdata[2]:.2f}, %{customdata[3]:.2f})<extra></extra>" },
  ];
  const half = g.extent_inv_A / 2;
  const layout = {
    xaxis: { title: { text: "k<sub>x</sub> − k<sub>C</sub> (1/Å)" }, range: [-half, half], gridcolor: GRID, zeroline: false, constrain: "domain" },
    yaxis: { title: { text: "k<sub>y</sub> − k<sub>C</sub> (1/Å)" }, range: [-half, half], gridcolor: GRID, zeroline: false,
      scaleanchor: "x", scaleratio: 1 },
    legend: { orientation: "h", x: 0, y: 1.08 }, margin: { l: 60, r: 20, t: 40, b: 50 },
  };
  return { data, layout, crossing };
}

function SpinMapView({ t }: { t: QeSpinTexture }) {
  const [e, setE] = useState(0);
  const fig = useMemo(() => spinMapFigure(t, e), [t, e]);
  const g = t.grid!;
  return (
    <Stack gap="xs" data-testid="spin-map">
      <Text size="sm">Spin map (bands.x) · {g.n} × {g.n} k-points in the k<sub>x</sub>–k<sub>y</sub> plane through
        ({g.centre_frac.map((v) => +v.toFixed(4)).join(", ")}), {g.extent_inv_A} 1/Å on a side · {t.band_index.length} bands
        near E_F{t.fermi_eV != null ? ` (E_F = ${t.fermi_eV.toFixed(3)} eV)` : ""}</Text>
      <Group gap="xs" align="flex-end">
        <NumberField size="xs" w={130} label="E − E_F (eV)" value={e} step={0.02} decimalScale={3}
          onChange={(v) => typeof v === "number" && setE(v)} data-testid="spin-map-energy" />
        <Text size="xs" c="dimmed" data-testid="spin-map-bands">{fig.crossing.length
          ? `bands at this energy: ${fig.crossing.join(", ")}` : "no band at this energy on the map: choose another energy"}</Text>
      </Group>
      <Plot data={fig.data} layout={fig.layout} height={520} />
      <Text size="xs" c="dimmed">Lines: where each band has this energy. Arrows: the in-plane spin (⟨σx⟩, ⟨σy⟩) of the
        states on them, the arrowheads coloured by ⟨σz⟩; σ along the Cartesian axes of the cell. Bands are numbered by
        energy at each k, so two bands that cross swap their contours there. No arrow where a state is in a degenerate
        pair (its spin is not defined on its own).</Text>
    </Stack>
  );
}

export function SpinTextureView({ jobId, seed }: { jobId: string; seed?: string }) {
  const [win, setWin] = useState({ emin: -3, emax: 3 });
  const [comp, setComp] = useState<SpinComponent>("sz");
  const q = useQuery({ queryKey: ["qe-spin", jobId, win.emin, win.emax], queryFn: () => qeSpinTexture(jobId, win.emin, win.emax),
    staleTime: Infinity, placeholderData: (p) => p });
  const t = q.data;
  const fig = useMemo(() => (t && t.layout !== "grid" ? spinFigure(t, comp) : null), [t, comp]);
  const pt = t?.pairs?.rule === "PT";
  return (
    <Stack gap="xs" data-testid="spin-texture">
      <ErrorBox error={q.error} />
      {t && <Text size="sm">Spin texture (bands.x) · {t.band_index.length} of {t.bands_total} bands in the window ·
        σ along the Cartesian axes of the cell{t.fermi_eV != null ? ` · E_F = ${t.fermi_eV.toFixed(3)} eV` : ""}</Text>}
      {pt && <Alert color="gray" p="xs" data-testid="spin-pt">This crystal has inversion × time reversal: every band is a degenerate
        pair at every k-point, so the spin of a single state is not defined (any mix of the two is a state) and the pair's
        spins add to zero. That is not "no spin": each pair still has a hidden spin polarisation on layers or sites, which
        needs the cross terms between the two states (not written by bands.x; the Wannier route later).</Alert>}
      <Group gap="xs" align="flex-end">
        {t?.layout !== "grid" && <SegmentedControl size="xs" value={comp} onChange={(v) => setComp(v as SpinComponent)} data={[
          { value: "sz", label: "σz" }, { value: "sx", label: "σx" }, { value: "sy", label: "σy" }, { value: "inplane", label: "|σ in-plane|" }]} />}
        <NumberField size="xs" w={90} label="E min (eV)" value={win.emin} step={0.5} max={0}
          onChange={(v) => typeof v === "number" && v < win.emax && setWin((w) => ({ ...w, emin: v }))} />
        <NumberField size="xs" w={90} label="E max (eV)" value={win.emax} step={0.5} min={0}
          onChange={(v) => typeof v === "number" && v > win.emin && setWin((w) => ({ ...w, emax: v }))} />
      </Group>
      {t?.layout === "grid" && t.grid ? <SpinMapView t={t} /> : fig && (
        <FreezeRun jobId={seed ? jobId : null}>
          <FreezablePlot viewId={seed ? `fig:${seed}_3_spin_texture_sz` : null} data={fig.data} layout={fig.layout} height={460}
            state={{ y_range: [win.emin, win.emax] }}
            disabled={comp === "sz" ? undefined : "Freeze & attach: σz only (the run's figure)"} />
        </FreezeRun>)}
      {t && <Text size="xs" c="dimmed">Grey open circles: states in a degenerate pair ({t.pairs.rule === "PT" ? "inversion × time reversal"
        : `Kramers pairs at the time-reversal invariant points${t.pairs.kramers_at_trim ? "" : " (none: magnetic)"}, or within ${t.pairs.pair_tol_meV} meV with cancelling spins`}),
        whose spin is not defined state by state - not zero spin. Largest splitting inside the pairs {t.pairs.max_split_meV} meV.
        σ from bands.x to 0.001.{t.pairs.symmetry?.note ? ` ${t.pairs.symmetry.note}.` : ""}</Text>}
    </Stack>
  );
}
