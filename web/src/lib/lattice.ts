// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// SKFitter lattice views: the cell of the DFT data (step 1), the neighbours a set-up includes (step 2) and the
// fitted parameters on the lattice (step 3) - the API calls and the geometry the 3D view draws (no three.js here).
import { post } from "./api";
import { elementPair, parseIntegralKey, type Cfg } from "./skfitter";
import type { LimitInfo } from "./api";

export type Vec3 = [number, number, number];

export interface ViewLimits {
  "skfitter.structure_view": boolean;
  "skfitter.max_cell_atoms": number;
  "skfitter.max_shells": number;
  "skfitter.max_basis": number;
  "skfitter.view_max_atoms": number;
  "skfitter.view_max_repeat": number;
  "skfitter.view_max_bonds": number;
}

export interface ElementStyle { symbol: string; Z: number; count: number; color: string; radius: number }
export interface Site { index: number; label: string; symbol: string; frac: Vec3; cart: Vec3; eq: number; eq_label: string; moment: number | null }
/** shell: the cell's distinct distances (1-based, what "Neighbour shells" counts); pair / pair_shell: the bond's element
 *  pair ("B-N") and its shell among that pair's bond lengths (0-based, the _<n> of the pair's integrals). */
export interface Bond { i: number; j: number; image: Vec3; dist: number; shell: number; label: string; pair?: string; pair_shell?: number }

export interface StructureView {
  formula: string; n_sites: number; n_elements: number;
  lattice: [Vec3, Vec3, Vec3]; reciprocal: [Vec3, Vec3, Vec3];
  abc: Vec3; angles: Vec3; volume: number; density: number;
  spacegroup: { symbol: string; number: number | null; crystal_system: string };
  n_inequivalent: number; vacuum_axes: number[]; dimensionality: string;
  elements: ElementStyle[]; sites: Site[]; shells: number[]; d0: number | null; bonds: Bond[]; dft_code: string;
  moment_label?: string | null;     // what the moments are when not VASP's MAGMOM in μB (a recipe: "starting magnetisation")
  limit: LimitInfo | null; limits: ViewLimits;
}

export interface ShellRow {
  shell: number; dist: number; count: number; by_element: Record<string, number>; beyond: boolean;
  neighbours: { j: number; image: Vec3; label: string }[];
}
export interface Integral {
  key: string; label: string;
  v0?: number | null; eta?: number | null; value?: number | null;
  s0?: number | null; s_eta?: number | null; s_value?: number | null;
}
export interface ModelBond extends Bond { integrals: Integral[] }

/** The neighbour shells of each element pair ({"B-N": [1.446, 2.892]} Å) and its d0 (its shortest bond). */
export interface PairShells { pair_shells?: Record<string, number[]>; pair_d0?: Record<string, number> }
export interface NeighbourView extends PairShells {
  n_neighbors: number; n_shells: number; cutoff: number; d0: number; shells: number[]; n_pairs: number;
  bonds: ModelBond[];
  sites: { index: number; label: string; eq: number; shells: ShellRow[]; missing_shells: number[]; n_bonds: number }[];
  inequivalent: number[]; hopping_keys: { key: string; label: string }[]; distance_decay: boolean; warnings: string[];
  limit: LimitInfo | null; limits: ViewLimits;
}

export interface OnsiteRow { orbital: string; key: string; value: number | null }
export interface SiteParams {
  index: number; label: string; symbol: string; eq_label: string;
  onsite: OnsiteRow[];
  soc: { family: string; key: string; value: number }[];
  exchange: { family: string; key: string; value: number; sign: number; site_value: number }[];
}
export interface ParamMap extends PairShells {
  n_neighbors: number; n_shells: number; cutoff: number; d0: number; shells: number[]; n_pairs: number; warnings: string[];
  distance_decay: boolean; hopping_keys: { key: string; label: string }[]; non_orthogonal: boolean;
  hopping_mode?: "decay" | "shell";
  bonds: ModelBond[]; sites: SiteParams[];
  limit: LimitInfo | null; limits: ViewLimits;
}

/** Over a plan limit the neighbour / parameter calls answer only {limit, limits}. */
export type Limited<T> = T | { limit: LimitInfo; limits: ViewLimits };
export const isLimited = <T,>(v: Limited<T> | undefined): v is { limit: LimitInfo; limits: ViewLimits } =>
  !!v && !!(v as { limit: LimitInfo | null }).limit && !("sites" in (v as object));

export const structureView = (job_id: string) => post<StructureView>("/skfitter/structure", { job_id });
export const neighbourView = (job_id: string, cfg: Cfg) => post<Limited<NeighbourView>>("/skfitter/neighbours", { job_id, cfg });
export const paramMap = (job_id: string, fit_job_id: string) => post<Limited<ParamMap>>("/skfitter/parammap", { job_id, fit_job_id });

// -- geometry ------------------------------------------------------------------------------------------------------
export const add = (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
export const scale = (a: Vec3, s: number): Vec3 => [a[0] * s, a[1] * s, a[2] * s];

/** n1 a1 + n2 a2 + n3 a3 */
export function translate(lattice: Vec3[], n: Vec3): Vec3 {
  return [0, 1, 2].reduce<Vec3>((acc, k) => add(acc, scale(lattice[k], n[k])), [0, 0, 0]);
}

/** The atom drawn in the 3D view: a site in a cell of the supercell, or a neighbour outside the drawn cells. */
export interface DrawAtom {
  key: string; site: number; cell: Vec3; pos: Vec3; color: string; radius: number; label: string; ghost?: boolean;
  moment?: number;                 // a collinear moment, drawn as an arrow along z (up > 0, down < 0)
}
/** A bond drawn between two drawn atoms; ``half`` colours each half by its atom (the structure view). */
export interface DrawBond { key: string; a: string; b: string; from: Vec3; to: Vec3; color?: string; bond: number; shell: number }

export const cellKey = (site: number, cell: Vec3) => `${site}@${cell.join(",")}`;

export function clampRepeat(repeat: Vec3, maxRepeat: number): Vec3 {
  return repeat.map((n) => Math.max(1, Math.min(maxRepeat, Math.round(n) || 1))) as Vec3;
}

export function cells(repeat: Vec3): Vec3[] {
  const out: Vec3[] = [];
  for (let i = 0; i < repeat[0]; i++) for (let j = 0; j < repeat[1]; j++) for (let k = 0; k < repeat[2]; k++) out.push([i, j, k]);
  return out;
}

export function styleOf(sv: Pick<StructureView, "elements">): Record<string, ElementStyle> {
  return Object.fromEntries(sv.elements.map((e) => [e.symbol, e]));
}

/** Atoms of an n1 x n2 x n3 supercell (only the shown elements). */
export function supercellAtoms(sv: Pick<StructureView, "sites" | "lattice" | "elements">, repeat: Vec3, shown?: Set<string>): DrawAtom[] {
  const st = styleOf(sv);
  const out: DrawAtom[] = [];
  for (const c of cells(repeat))
    for (const s of sv.sites) {
      if (shown && !shown.has(s.symbol)) continue;
      out.push({ key: cellKey(s.index, c), site: s.index, cell: c, pos: add(s.cart, translate(sv.lattice, c)),
        color: st[s.symbol]?.color ?? "#9aa0a6", radius: st[s.symbol]?.radius ?? 1.2, label: s.label,
        ...(s.moment ? { moment: s.moment } : {}) });
    }
  return out;
}

/** Bonds of the supercell whose two ends are both drawn, out to shell ``maxShell``. */
export function supercellBonds(bonds: Bond[], atoms: DrawAtom[], maxShell: number): DrawBond[] {
  const byKey = new Map(atoms.map((a) => [a.key, a]));
  const out: DrawBond[] = [];
  bonds.forEach((b, n) => {
    if (b.shell > maxShell) return;
    for (const a of atoms) {
      if (a.site !== b.i) continue;
      const other = byKey.get(cellKey(b.j, add(a.cell, b.image)));
      if (!other) continue;
      out.push({ key: `${n}:${a.key}`, a: a.key, b: other.key, from: a.pos, to: other.pos, bond: n, shell: b.shell });
    }
  });
  return out;
}

/** How many atoms and bonds a supercell would draw (to keep within the plan's view limits before drawing). */
export function supercellCounts(sv: StructureView, repeat: Vec3, shown: Set<string>, maxShell: number): { atoms: number; bonds: number } {
  const atoms = supercellAtoms(sv, repeat, shown);
  return { atoms: atoms.length, bonds: supercellBonds(sv.bonds, atoms, maxShell).length };
}

/** The largest equal-ish repeat (n1, n2, n3 <= wanted) within the atom limit; vacuum axes stay at 1. */
export function fitRepeat(nSites: number, wanted: Vec3, maxAtoms: number, maxRepeat: number): Vec3 {
  const r = clampRepeat(wanted, maxRepeat);
  while (r[0] * r[1] * r[2] * nSites > maxAtoms) {
    const k = r.indexOf(Math.max(...r));
    if (r[k] === 1) break;
    r[k] -= 1;
  }
  return r;
}

/** A default supercell: 3 x 3 in the plane of a 2D cell; otherwise 2 along every lattice vector shorter than 7 Å
 * (so short axes show their periodicity, long ones - a layered c axis - stay single); within the plan's atom limit. */
export function defaultRepeat(sv: StructureView): Vec3 {
  const base = (sv.vacuum_axes.length ? [3, 3, 3] : sv.abc.map((l) => (l < 7 ? 2 : 1))) as Vec3;
  for (const ax of sv.vacuum_axes) base[ax] = 1;
  return fitRepeat(sv.n_sites, base, sv.limits["skfitter.view_max_atoms"], sv.limits["skfitter.view_max_repeat"]);
}

/** The bonds of a model drawn around the home cell: every site of the cell, and each bond's partner (ghost when it
 * sits in another cell). With ``centre`` only that site's bonds. */
export function modelScene(sv: Pick<StructureView, "sites" | "lattice" | "elements">, bonds: Bond[], centre: number | null,
  shellColor: (shell: number) => string): { atoms: DrawAtom[]; bonds: DrawBond[] } {
  const st = styleOf(sv);
  const atoms = new Map<string, DrawAtom>();
  const put = (site: number, cell: Vec3, ghost: boolean) => {
    const key = cellKey(site, cell);
    if (!atoms.has(key)) {
      const s = sv.sites[site];
      atoms.set(key, { key, site, cell, pos: add(s.cart, translate(sv.lattice, cell)), color: st[s.symbol]?.color ?? "#9aa0a6",
        radius: st[s.symbol]?.radius ?? 1.2, label: s.label, ghost });
    }
    return atoms.get(key)!;
  };
  if (centre == null) sv.sites.forEach((s) => put(s.index, [0, 0, 0], false));
  else put(centre, [0, 0, 0], false);
  const out: DrawBond[] = [];
  bonds.forEach((b, n) => {
    const ends: [number, number, Vec3][] = [];
    if (centre == null || b.i === centre) ends.push([b.i, b.j, b.image]);
    if (centre != null && b.j === centre && !(b.i === centre)) ends.push([b.j, b.i, scale(b.image, -1) as Vec3]);
    if (centre != null && b.i === centre && b.j === centre) ends.push([b.i, b.i, scale(b.image, -1) as Vec3]);
    for (const [i, j, img] of ends) {
      const a = put(i, [0, 0, 0], false);
      const o = put(j, img, centre == null && !(img[0] === 0 && img[1] === 0 && img[2] === 0));
      out.push({ key: `${n}:${i}:${img.join(",")}`, a: a.key, b: o.key, from: a.pos, to: o.pos, color: shellColor(b.shell),
        bond: n, shell: b.shell });
    }
  });
  return { atoms: [...atoms.values()], bonds: out };
}

// -- text -------------------------------------------------------------------------------------------------------------
export const SHELL_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948",
  "#00a3b8", "#8c564b", "#7f7f7f", "#bcbd22", "#17becf", "#9467bd", "#d62728", "#2ca02c"];
export const shellColor = (shell: number) => SHELL_COLORS[(shell - 1) % SHELL_COLORS.length];

export const num = (v: number | null | undefined, digits = 4) => (v == null || !Number.isFinite(v) ? "–" : v.toFixed(digits));
export const vec = (v: number[], digits = 4) => `(${v.map((x) => x.toFixed(digits)).join(", ")})`;

/** "3 × N" or "3 × B, 6 × N" */
export function countText(byElement: Record<string, number>): string {
  return Object.entries(byElement).map(([e, n]) => `${n} × ${e}`).join(", ");
}

/** "B–N shell 1" (1-based for people; the parameter names count from 0) - "" without the pair data. */
export function pairShellLabel(b: Pick<Bond, "pair" | "pair_shell">): string {
  return b.pair && b.pair_shell != null ? `${b.pair.replace("-", "–")} shell ${b.pair_shell + 1}` : "";
}

/** The shell of the element pair (el1, el2) a distance lies in, as SKFitter assigns it (the nearest of the pair's
 *  shells; 0-based), or null without the pair data. */
export function pairShellOf(ps: PairShells["pair_shells"], el1: string, el2: string, dist: number): number | null {
  const shells = ps?.[elementPair(el1, el2)];
  if (!shells?.length) return null;
  let best = 0;
  shells.forEach((r, n) => { if (Math.abs(r - dist) < Math.abs(shells[best] - dist)) best = n; });
  return best;
}

/** One neighbour row in words: "shell 2: 6 × B at 2.504 Å (B–B shell 1)" - the cell's shell and, per neighbour
 *  element, the shell of that element pair (what the pair's integrals are numbered by). */
export function shellRowText(r: ShellRow, symbol?: string, ps?: PairShells["pair_shells"]): string {
  const pairs = symbol ? Object.keys(r.by_element).map((e) => {
    const n = pairShellOf(ps, symbol, e, r.dist);
    return n == null ? "" : `${elementPair(symbol, e).replace("-", "–")} shell ${n + 1}`;
  }).filter(Boolean) : [];
  return `shell ${r.shell}: ${countText(r.by_element)} at ${r.dist.toFixed(3)} Å${pairs.length ? ` (${pairs.join(", ")})` : ""}` +
    (r.beyond ? " (by the 0.1 Å margin)" : "");
}

/** "B1 - shell 1: 3 × N at 1.446 Å (B–N shell 1); shell 2: 6 × B at 2.504 Å (B–B shell 1)" */
export function siteLine(s: NeighbourView["sites"][number], symbol?: string, ps?: PairShells["pair_shells"]): string {
  return `${s.label} - ` + s.shells.map((r) => shellRowText(r, symbol, ps)).join("; ");
}

/** The legend of the bond colours (one colour per distance of the cell): "1: 1.446 Å · B–N 1". */
export function shellLegendItems(bonds: Bond[], cellShells: number[]): { shell: number; label: string }[] {
  const used = [...new Set(bonds.map((b) => b.shell))].sort((a, b) => a - b);
  return used.map((s) => {
    const pairs = [...new Set(bonds.filter((b) => b.shell === s && b.pair && b.pair_shell != null)
      .map((b) => `${b.pair!.replace("-", "–")} ${b.pair_shell! + 1}`))].sort();
    return { shell: s, label: `${s}: ${cellShells[s - 1]?.toFixed(3) ?? "?"} Å${pairs.length ? ` · ${pairs.join(", ")}` : ""}` };
  });
}

/** Subscript the orbital names of the parameter keys a little: 'e_orbit0_C_pz' stays as it is (monospace). */
export function familyName(f: string): string {
  return { s: "s", p: "p", d: "d", f: "f" }[f] ?? f;
}

/** The parameter keys (as in the fitted-parameters table) a bond uses, on SKFitter's element-pair names: decay law
 *  v_<bond type>_0 and eta_<bond type> (overlaps s_..._0, eta_s_...); per shell the integral of the bond's pair shell,
 *  v_<bond type>_<n> (s_..._<n>). */
export function bondParamKeys(b: ModelBond, decay: boolean, nonOrth: boolean, perShell = false): string[] {
  const out: string[] = [];
  for (const it of b.integrals) {
    const p = parseIntegralKey(it.key);
    if (!p) continue;
    const n = perShell ? (b.pair_shell ?? 0) : 0;
    out.push(`v_${p.btype}_${n}`);
    if (decay && !perShell) out.push(`eta_${p.btype}`);
    if (nonOrth) { out.push(`s_${p.btype}_${n}`); if (decay && !perShell) out.push(`eta_s_${p.btype}`); }
  }
  return out;
}

export function siteParamKeys(s: SiteParams): string[] {
  return [...s.onsite.map((r) => r.key), ...s.soc.map((r) => r.key), ...s.exchange.map((r) => r.key)];
}
