// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// SKFitter (Quantum Materials): the desktop's screens as data - forms, set-up, and the API calls behind them.
import { useQuery } from "@tanstack/react-query";
import { get, post, type StoredFile } from "./api";
import type { LimitInfo } from "./api";

// group: "" the bands run; "spin" its spin texture (bands.x lsigma); "extra" band data off the k-path ([dft.extra])
export interface FileRole { role: string; label: string; name: string; required: boolean; group?: "" | "spin" | "extra" }

export interface SkForms {
  codes: { value: string; label: string }[];
  files: Record<string, FileRole[]>;
  orbital_layout: { family: string; orbitals: string[] }[];
  orbital_tips: Record<string, string>;
  presets: Record<string, string[]>;
  fit_options: FitOptions;
  setup_defaults: Omit<Cfg, "orbital_config" | "magnetic_orbitals" | "include_soc">;
  // SKFitter 1.1.1's [model] options: allowed values and defaults (workflow.MODEL_OPTIONS)
  model_options?: Record<string, { values?: string[]; default: unknown; type?: string; unit?: string }>;
  param_groups: string[];
  wannierberri: { ok: boolean; version: string | null; flavour: string | null; message: string };
}

export interface Cfg {
  orbital_config: Record<string, string[]>;
  magnetic_orbitals: Record<string, string[]>;
  n_bands_below: number;
  n_bands_above: number;
  n_neighbors: number;
  symprec: number;
  fit_eta: boolean;
  fixed_eta: number;
  // how the hoppings depend on the bond length: "decay" = one integral per bond type, V0 (d0/r)^η (default);
  // "shell" = an independent integral per neighbour shell (v_<type>_<n>), no η fitted
  hopping_mode?: "decay" | "shell";
  include_soc: boolean;
  non_orthogonal: boolean;
  model_states_only?: boolean;     // fit only the DFT states of the model's orbitals (skip vacuum / other-orbital states)
  tb_nelect: number | null;
  scissor?: number;                // eV: the DFT conduction bands are shifted by this before fitting (0 = none)
  // elements whose sites get the on-site terms their symmetry allows beyond one energy per orbital group
  // (e_mix_* parameters: e.g. d E1-E2 mixing on a trigonal site, s-dz2 without inversion); [] = none
  onsite_mixing?: string[];
  // SKFitter 1.0rc4 / 1.1: which families ("p", "d", "f") or symmetry subshells ("d_t2g", "pz", ...) carry spin-orbit
  // coupling, per element; absent = every p, d and f family (lambda_<El>_<family>)
  soc_orbitals?: Record<string, string[]>;
  // SKFitter 1.1: basis sites that are not atoms of the DFT run (label -> fractional positions), e.g. an orbital in
  // an oxygen vacancy; their orbitals are orbital_config[label]
  extra_sites?: Record<string, number[][]>;
  // SKFitter 1.1.1: site classes from the crystal ("structure", default) or with the moments ("magnetic"), the
  // exchange splitting for all sites ("global", default) or per site class ("class"), the moment tolerance (μB) and
  // the moments themselves (one per DFT site; absent: from the DFT run)
  site_classes?: "structure" | "magnetic";
  exchange?: "global" | "class" | "stoner";
  moment_tol?: number;
  site_moments?: number[];
  // SKFitter 1.1.2, exchange = "stoner": the families / subshells (of magnetic_orbitals) whose per-class Δ is
  // I_<El>_<x> × |m_class|; the others keep one global delta_spin_<El>_<x>. Absent: every magnetic orbital.
  stoner_orbitals?: Record<string, string[]>;
  // SKFitter 1.1.3: band data off the k-path (the DFT step's off-path run; [dft.extra]): their weight in the fit, the
  // share held out (only reported) and the seed of the split; absent without the off-path file
  extra_kpoints?: ExtraKpoints | null;   // null: the off-path run is read but not fitted (only checked: confidence M1)
  // fit / report the DFT spin texture <σ> ([dft] spin): Quantum ESPRESSO's bands.x files of the DFT step, or VASP's
  // vasprun.xml of a non-collinear run; needs spin-orbit coupling in the model
  spin_texture?: boolean;
}

export interface ExtraKpoints { weight: number; holdout: number; seed: number }
export const EXTRA_KPOINTS_DEFAULTS: ExtraKpoints = { weight: 1, holdout: 0.2, seed: 0 };

export interface FitOptions {
  method: "ls" | "de";
  n_starts: number;
  maxiter: number;
  popsize: number;
  k_stride: number;
  refine: boolean;
  refine_max_nfev: number;
  seed: number | null;
  add_weight_at_symmetry_points: boolean;
  symmetry_weight: number;
  symmetry_width: number;
  add_weight_at_fermi_bands: boolean;
  fermi_weight: number;
  fermi_window: number;
  // SKFitter 1.1: weight of the gaps near E_F (0 = off), its scale / window / smallest and largest gap (eV)
  gap_weight?: number; gap_scale?: number; gap_window?: number; gap_min?: number; gap_max?: number;
  spin_weight?: number; spin_window?: number; spin_scale?: number;   // with cfg.spin_texture (the DFT spin texture)
  tolerance?: number | null;       // convergence tolerance of the least squares (empty: SKFitter's 1e-10)
  overlap_floor?: number | null;   // non-orthogonal models: keep the smallest eigenvalue of S(k) above this (empty: off)
}

export interface DftRef { code: string; files: Record<string, string>; cache_file: string }

export interface ElementInfo { symbol: string; count: number; Z: number; default_orbitals: string[]; default_magnetic: string[] }

export interface DftResult {
  meta: {
    formula: string; spacegroup: string; efermi: number; nelect: number | null; soc: boolean; magnetic: boolean;
    elements: string[]; nk: number; nbands: number; orbital_names: string[]; family_cols: Record<string, number[]>;
    has_projection: boolean; dft_code: string; lattice: number[][];
    moments?: number[] | null;   // moment per site (Quantum ESPRESSO: the SCF output's; VASP: MAGMOM; z if non-collinear)
    sites?: { symbol: string; frac: number[] }[];
    magnetism?: Magnetism | null;  // SKFitter's verdict (workflow.magnetic_from_moments); absent in older DFT results
  };
  code_label: string;
  kpath_mode: string;
  warnings: string[];
  elements: ElementInfo[];
  seed: string;
  dft: DftRef;
  spin?: SpinSummary;                                  // the spin texture of the bands run (bands.x files), checked
  extra?: { kpoints: number; bands: number; efermi: number | null; spin?: SpinSummary };   // the off-path run
}

// skfitter.spin_texture.summary: size, share of states in degenerate pairs, largest |<σ>| within 1 eV of E_F
export interface SpinSummary { code: string; kpoints: number; bands: number; pairs_share: number;
  max_norm_near_fermi: number | null; per_site: boolean }

export interface SegTrace { color: string; width: number; x: (number | null)[]; y: (number | null)[] }

export interface BandView {
  panels: { title: string; traces: SegTrace[] }[];
  legend: { label: string; color: string }[];
  colorbar: { label: string; max: number; colors: string[] } | null;
  note: string;
  window: [number, number];
  x_range: [number, number];
  ticks: number[];
  tick_labels: string[] | null;
}

export interface SetupView {
  orbital_error: string;
  orbital_warning?: string;      // some elements have no orbitals: allowed, their atoms are left out
  basis: number;
  dim: number;
  window: { first: number | null; last: number | null; count: number; lo: number; hi: number; vbm: number } | null;
  plot: { fitted: SegTrace[]; others: SegTrace[]; window: [number, number]; x_range: [number, number]; ticks: number[];
    tick_labels: string[] | null } | null;
  limit: LimitInfo | null;
  size_limit?: LimitInfo | null;     // the material / model is larger than the plan allows (atoms, shells, model size)
  opts_error: string;
  /** spin-orbit coupling asked for on a run without it and with spin-degenerate bands (the server's soc_error) */
  soc_error?: string;
  /** spin-orbit coupling on a collinear magnet without it (up and down bands differ): allowed, λ not determined */
  soc_warning?: string;
  /** a compensated magnet with magnetic orbitals but structural site classes (the server's magnetic_error) */
  magnetic_error?: string;
  magnetic_possible?: boolean;
  compensated?: boolean;           // identical up and down bands, site moments: magnetic only with site classes
  moments?: MomentSummary | null;
  advice?: MomentAdvice[];         // SKFitter 1.1.2's advice on site classes / exchange from the site moments
}

/** The site moments of a magnetic run per element (|m| range in μB, sites up / down), the net moment per cell. */
export interface MomentSummary { net: number; compensated: boolean;
  elements: Record<string, { min: number; max: number; up: number; down: number }> }
export interface MomentAdvice { kind: "a" | "b"; text: string; moments: Record<string, number>; net?: number }

/** One magnetic class's exchange splitting (SKFitter's exchange_table): mean |m| (μB) and Δ (eV) per family. */
export interface ExchangeRow { class: number; element: string; sites: number[]; moment: number | null;
  delta: Record<string, number> }

/** The exchange table at other parameter values (the set-up table's starts): Δ per class from the per-class key
 *  delta_spin_orbit<c>_<El>_<x>, from I_<El>_<x> × |m| (Stoner), or from the global delta_spin_<El>_<x>; a value
 *  the table lacks keeps the row's. */
export function exchangeAt(rows: ExchangeRow[], values: Record<string, number>): ExchangeRow[] {
  return rows.map((r) => ({ ...r, delta: Object.fromEntries(Object.entries(r.delta).map(([x, d]) => {
    const cls = values[`delta_spin_orbit${r.class}_${r.element}_${x}`];
    const st = values[`I_${r.element}_${x}`];
    const gl = values[`delta_spin_${r.element}_${x}`];
    const v = cls ?? (st != null && r.moment != null ? st * r.moment : gl);
    return [x, Number.isFinite(v) ? (v as number) : d];
  })) }));
}

/** SKFitter's magnetism of a DFT run (workflow.magnetic_from_moments, sent with the DFT data): any site moment of
 *  0.5 μB or more makes it magnetic, whatever the net moment; "compensated" = equal up and down bands with site
 *  moments (e.g. an antiferromagnet with a defect). */
export interface Magnetism { magnetic: boolean; kind: "spin-polarised" | "compensated" | "non-collinear" | "non-magnetic";
  min: number | null; max: number | null; net: number; text: string }

/** Identical up and down bands, no spin-orbit coupling, but site moments: a compensated magnet (SKFitter's verdict). */
export function compensatedMagnet(m: { magnetism?: Magnetism | null }): boolean {
  return m.magnetism?.kind === "compensated";
}

/** "compensated magnet (Ni ±1.61–1.68 μB, net 0.00)" for the DFT line; "" without moments. */
export function momentsText(m: { moments?: number[] | null }, symbols: string[]): string {
  const mm = (m.moments ?? []).map((v) => v ?? 0);
  const per: Record<string, number[]> = {};
  mm.forEach((v, i) => { if (Math.abs(v) >= 0.5 && symbols[i]) (per[symbols[i]] ??= []).push(Math.abs(v)); });
  const parts = Object.entries(per).map(([el, a]) => {
    const lo = Math.min(...a), hi = Math.max(...a);
    return `${el} ±${lo.toFixed(2)}${hi - lo >= 0.005 ? `–${hi.toFixed(2)}` : ""} μB`;
  });
  return parts.length ? `${parts.join(", ")}, net ${mm.reduce((a, b) => a + b, 0).toFixed(2)}` : "";
}

/** The fitted band window in words, bands counted from 1 as Quantum ESPRESSO, projwfc.x and the DFT defect levels do
 *  (the server sends 0-based indices: hBN "DFT bands 4–5 …; last occupied band 4"; before 16 Nov "3–4 … 3"). */
export function bandWindowText(w: { first: number | null; last: number | null; count: number; lo: number; hi: number;
  vbm: number }): string {
  return `DFT bands ${(w.first ?? 0) + 1}–${(w.last ?? 0) + 1} (${w.count} bands, ${w.lo.toFixed(2)} to ${w.hi.toFixed(2)} eV `
    + `around E_F; last occupied band ${w.vbm + 1})`;
}

/** The server's message (products/skfitter.py SOC_NEEDS_SOC_RUN) when spin-orbit coupling is on for a DFT run without it. */
export const SOC_NEEDS_SOC_RUN = "Spin-orbit needs a DFT run with spin-orbit (noncollinear). This run has none; turn spin-orbit "
  + "off or use an SOC run.";

/** '' or why spin-orbit coupling cannot be fitted to this run: no spin-orbit coupling in the run and spin-degenerate
 *  bands (non-magnetic, or identical up and down bands). A collinear magnet with spin-split bands keeps it. Mirrors
 *  the server's soc_error, so the page can say it before the set-up check answers. */
export function socError(meta: { soc?: boolean; magnetic?: boolean }, includeSoc: boolean): string {
  return includeSoc && !meta.soc && !meta.magnetic ? SOC_NEEDS_SOC_RUN : "";
}

/** The server's warning (products/skfitter.py SOC_NOT_DETERMINED) for spin-orbit coupling on a collinear magnet
 *  without it: the band window is right, but λ is not determined by the bands (Iron-Magnetic fixes it). */
export const SOC_NOT_DETERMINED = "λ is not determined by this DFT run (no spin-orbit)";

export function socWarning(meta: { soc?: boolean; magnetic?: boolean }, includeSoc: boolean): string {
  return includeSoc && !meta.soc && meta.magnetic ? SOC_NOT_DETERMINED : "";
}

export interface ModelResult {
  param_keys: string[];
  initial: Record<string, number>;
  bounds: Record<string, [number, number]>;
  groups: Record<string, string>;
  info: { base_dim: number; total_dim: number; n_params: number; spacegroup: string; n_target_bands: number; nk: number;
    soc: boolean; magnetic: boolean; tb_nelect: number; n_neighbors: number; n_pairs: number;
    moments?: string;
    site_classes?: SiteClassRow[];   // site_classes = "magnetic": one row per class (SKFitter's site_class_table)
    exchange?: "global" | "class" | "stoner" };
  cfg: Cfg;
  // the built model (skfitter.params.model_environment, for starting values): pair_shells = the neighbour shells of
  // each element pair ({"B-N": [r0, r1, ...] Å}); r0 is the pair's own d0
  env?: { d0: number; hopping_mode?: string; shell_distances?: number[]; pair_shells?: Record<string, number[]>;
    fixed_eta?: number; fit_eta?: boolean };
  // exchange per site class (SKFitter 1.1.1): the per-class keys each global delta_spin_<El>_<x> stands for
  exchange_classes?: Record<string, string[]>;
  site_class_lines?: string[];
  exchange_table?: ExchangeRow[];   // 1.1.2: Δ per magnetic class at the model's default starting values
  advice?: string[];                // 1.1.2: SKFitter's moment advice (workflow.advice_lines)
}

export interface SiteClassRow { class: number; element: string; sites: number[]; moments: number[]; structure_class: number;
  [k: string]: unknown }

export interface ParamRow { group: string; key: string; value: number; lo: number; hi: number; at_bound: boolean; initial: number | null }

export interface FitResult {
  x: number[]; ticks: number[]; tick_labels: string[] | null;
  e_dft: (number | null)[][]; e_tb: number[][];         // [band][k]; null: a DFT state left out of the fit
  rmse_meV: number;
  report: { all?: number | null; near_fermi?: number | null; symmetry_points?: number | null;
    near_fermi_1eV?: number | null };   // the 1 eV window SKFitter's CLI reports ("… meV within 1 eV of E_F")
  cancelled: boolean; stop_reason: string; non_orthogonal: boolean;
  report_extra?: ReportExtra;      // C2: what SKFitter's CLI writes to <seed>_report.json beyond the errors
  spin_bands?: SpinBands | null;   // C5: the bands resolved by spin (a spinful model), null otherwise
  params: Record<string, number>;
  rows: ParamRow[];
  info: ModelResult["info"];
  cfg: Cfg;
  exchange_table?: ExchangeRow[];   // 1.1.2: Δ per magnetic class at the fitted values (exchange class / stoner)
  seed: string;
  convergence: { n: number[]; rmse: number[] } | null;
  figures_file?: string | null;    // the result's plots as PNG + SVG (a zip; runs before 11 Dec 2026 have none)
  files?: Record<string, string>;
  loaded_from?: string;
  class_start?: { filled: number; file: string };   // loaded into a class model: per-class values from SKFitter's class_start
  param_file?: string;
  // Dec 2026: the fitted model saved with its SHA-256 (what a Properties recipe's source.model_sha256 names), the numbers
  // an SKFitter recipe's checks read, and - a fit from a recipe - its checks evaluated
  model_file?: string;
  model_sha256?: string;
  report_data?: Record<string, unknown>;
  recipe?: { name: string; sha256: string; checks: RecipeCheckOutcome[]; notes?: string[] };
}

// -- SKFitter recipes (prayoga-skfitter-recipe; prayoga_sk.recipe, /api/skfitter/recipes/check) ----------------------
export interface RecipeIssue { level: "error" | "warning" | "note"; code: string; where: string; message: string; limit?: unknown }
export interface RecipeStart {
  set?: string; initial?: Record<string, number>; bounds?: Record<string, [number, number]>; fix?: Record<string, number>;
  parameters?: unknown; from?: string; sha256?: string;
}
export interface SkRecipeCheck {
  ok: boolean; issues: RecipeIssue[]; notes: string[];
  recipe: { name: string; seed: string; start: RecipeStart; checks: RecipeCheckSpec[]; [k: string]: unknown } | null;
  text: string | null; sha256: string | null;
  setup: { cfg: Cfg; opts: FitOptions; start: RecipeStart; seed: string } | null;
}
export interface RecipeCheckSpec { quantity: string; kind: string; value?: number; abs?: number; rel?: number; max?: number; source?: string }
export interface RecipeCheckOutcome extends RecipeCheckSpec { passed: boolean; got: number | null; message: string }

/** A skfitter.toml rather than a YAML / JSON recipe: by its name, or by its [model] / [fit] / [dft] tables. */
export function looksLikeToml(text: string, filename?: string): boolean {
  if (filename) return /\.toml$/i.test(filename);
  return /^\s*\[(model|fit|dft)(\.[a-z]+)?\]\s*$/m.test(text) && !/^\s*format\s*:/m.test(text);
}

export const skRecipeCheck = (dftJobId: string, recipe: string, toml: boolean) =>
  post<SkRecipeCheck>("/skfitter/recipes/check", { dft_job_id: dftJobId, recipe, toml });

export const skRecipeExport = (fitJobId: string, fmt: "yaml" | "json" = "yaml") =>
  get<{ text: string; filename: string }>(`/skfitter/fits/${fitJobId}/recipe?fmt=${fmt}`);

/** A recipe's start as the set-up form's fixed values ({parameter: [start, lower, upper]}): a parameter with both a
 *  start and bounds, and a fixed one (+-1e-6, SKFitter's rule). Bounds alone, and starting parameters from a previous
 *  fit, are applied when the recipe itself runs. */
export function recipeOverrides(start: RecipeStart): Record<string, [number, number, number]> {
  const out: Record<string, [number, number, number]> = {};
  for (const [k, v] of Object.entries(start.initial ?? {})) {
    const b = start.bounds?.[k];
    if (b) out[k] = [v, b[0], b[1]];
  }
  for (const [k, v] of Object.entries(start.fix ?? {})) out[k] = [v, v - 1e-6, v + 1e-6];
  return out;
}

/** Save a text (a recipe) as a file in the browser. */
export function saveText(text: string, filename: string, type = "text/yaml") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

// C5 (products/skfitter.py spin_bands): band-major arrays [band][k], eV from E_F; null where not defined
type Bands = (number | null)[][];
export type SpinBands =
  | { kind: "collinear"; dft_up?: Bands; dft_down?: Bands; tb_up?: Bands; tb_down?: Bands; note?: string }
  | { kind: "texture"; tb_e: Bands; tb_s: [Bands, Bands, Bands]; dft_e: Bands; dft_s?: [Bands, Bands, Bands] };

// the fit report (products/skfitter.py fit_report; SKFitter's cli._report): each part null when it does not apply
export interface ExtraErrors { n_k: number; rmse_meV: number | null; near_fermi_meV?: number | null; [k: string]: unknown }
export interface SpinErrors { n_states: number; median_dev: number | null; rms_dev: number | null; aligned: number | null;
  median_cos: number | null }
export interface ReportExtra {
  n_params: number; at_bounds: string[]; stopped: boolean; wall_s: number | null;
  gaps_near_fermi: { rms_meV: number | null; median_relative: number | null; n_pairs: number } | null;
  extra_kpoints: Record<string, ExtraErrors> | null;      // "fit" / "holdout"
  spin_texture: Record<string, SpinErrors> | null;       // "path" / "extra_fit" / "extra_test"; {}: none comparable
  overlap_min_eig: { path?: number | null; bz?: number | null } | null;
}

/** The report panel's lines: [label, value, tone] (tone "warn": amber). */
export function reportLines(rx: ReportExtra): [string, string, "" | "warn"][] {
  const out: [string, string, "" | "warn"][] = [];
  const meV = (v: number | null | undefined) => (v == null ? "–" : `${v.toFixed(2)} meV`);
  if (rx.stopped) out.push(["Stopped early", "the best parameters found so far were kept (not converged)", "warn"]);
  out.push(["Parameters", `${rx.n_params} free${rx.wall_s != null ? ` · fit took ${formatSeconds(rx.wall_s)}` : ""}`, ""]);
  out.push(["At a bound", rx.at_bounds.length ? `${rx.at_bounds.length}: ${rx.at_bounds.join(", ")}` : "none",
    rx.at_bounds.length ? "warn" : ""]);
  const g = rx.gaps_near_fermi;
  if (g) out.push(["Gaps near E_F", g.n_pairs ? `${meV(g.rms_meV)} RMS, median relative error ${g.median_relative == null ? "–"
    : `${Math.round(100 * g.median_relative)} %`} (${g.n_pairs} pairs within 0.5 eV)` : "no levels near E_F", ""]);
  const x = rx.extra_kpoints;
  if (x) for (const [w, d] of Object.entries(x)) {
    out.push([w === "holdout" ? "Off-path, held out" : "Off-path, fitted", `${meV(d.rmse_meV)} RMS over ${d.n_k} k-points`
      + (d.near_fermi_meV != null ? `, ${meV(d.near_fermi_meV)} within 1 eV of E_F` : ""), ""]);
  }
  const st = rx.spin_texture;
  if (st) {
    const parts = Object.entries(st);
    if (!parts.length) out.push(["Spin texture", "no state near E_F outside a degenerate pair: nothing to compare", ""]);
    for (const [w, d] of parts) {
      out.push([`Spin texture (${w === "path" ? "path" : w === "extra_fit" ? "off-path, fitted" : "off-path, held out"})`,
        `median |Δσ| ${d.median_dev == null ? "–" : d.median_dev.toFixed(3)} over ${d.n_states} states`
        + (d.aligned != null ? `, ${Math.round(100 * d.aligned)} % aligned with DFT` : ""), d.aligned != null && d.aligned < 0.8 ? "warn" : ""]);
    }
  }
  const o = rx.overlap_min_eig;
  if (o) {
    const low = Math.min(o.path ?? 1, o.bz ?? 1);
    out.push(["Overlap S(k), smallest eigenvalue", `path ${o.path == null ? "–" : o.path.toFixed(4)}, zone ${o.bz == null ? "–" : o.bz.toFixed(4)}`,
      low < 0.05 ? "warn" : ""]);
  }
  return out;
}

export function formatSeconds(s: number): string {
  if (s < 90) return `${s.toFixed(s < 10 ? 1 : 0)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${(s / 3600).toFixed(1)} h`;
}

/** A table row as edited: raw text in each cell. */
export interface TableRow { key: string; group: string; start: string; lo: string; hi: string; src?: "set" | "default";
  fixed?: boolean }                // fixed: held at its start value (sent as bounds start ± FIX_HALF_WIDTH, as SKFitter's [fit.fix])
/** Half-width of the bounds of a fixed parameter (SKFitter's [fit.fix] uses ± 1e-6). */
export const FIX_HALF_WIDTH = 1e-6;

/** What the project remembers (project.settings.skfitter). */
export interface SkMemory {
  code: string;
  files: Record<string, string>;
  seed: string;
  // DFT data from uploaded files, or imported from a run of a DFT project ("generate": made with SKFitter's former
  // "Generate with Quantum ESPRESSO", now the DFT module)
  dft_source?: "upload" | "import" | "generate";
  qe?: { recipe: Record<string, any>; template?: string | null; changed?: boolean };   // (former "Generate": its recipe)
  imported_from?: { project_id: string; job_id: string };   // the DFT run the Quantum ESPRESSO files were copied from
  auto_read?: boolean;             // read the files as soon as the project opens (made with "Use in SKFitter")
  dft_job?: string;
  cfg?: Cfg;
  opts?: FitOptions;
  model_job?: string;
  start_set?: string;              // the parameter set the starting values come from ("default": the model's defaults)
  table?: TableRow[];
  table_sig?: string;
  fit_job?: string;
  step?: number;
  export?: { job: string; fit_job: string };
  props_job?: string;             // the band check (or a property run made before M3f, still viewable)
  // an illustrative project (examples/skfitter/<id>): its id, the starting values it fixes on top of the parameter
  // set ({parameter: [start, lower, upper]}), the Wannier export k-mesh and what it continues with in Properties
  example?: string;
  overrides?: Record<string, [number, number, number]>;
  export_kmesh?: number[];
  props_continue?: string;
  suggest_job?: string;           // the last "Suggest orbitals" job (skfitter.suggest)
  confidence?: Record<string, string>;   // fit job id -> its last confidence job (skfitter.confidence)
}

// the confidence checks of a saved fit (skfitter.confidence = SKFitter's confidence.report): M1-M4, M7
export type Grade = "green" | "amber" | "red" | "n/a";
export interface ConfidenceResult {
  metrics: Record<"M1" | "M2" | "M3" | "M4" | "M7", { title: string; grade: Grade; [k: string]: unknown }>;
  overall: Grade; limited_by: string[]; flags: string[]; notes: string[]; lines: string[];
  window_eV: number; energy_window_eV: number[]; window_reference: string;
  off_path: { given: boolean; fitted: boolean; held_out: number };
  param_file: string;
}
export const GRADE_COLOR: Record<Grade, string> = { green: "green", amber: "yellow", red: "red", "n/a": "gray" };

/** The summary line of a metric ("M1 ...", without the trailing "[grade]"), from SKFitter's summary_lines. */
export function metricLine(r: ConfidenceResult, key: string): string {
  const line = r.lines.find((l) => l.startsWith(key + " "));
  return line ? line.replace(/\s*\[(green|amber|red|n\/a)\]\s*$/, "").slice(key.length + 1) : "";
}

/** The hand-off warning for an amber / red model ("" when green or unchecked): it never blocks. */
export function confidenceWarning(r: ConfidenceResult | undefined): string {
  if (!r || (r.overall !== "amber" && r.overall !== "red")) return "";
  return `Confidence ${r.overall.toUpperCase()}${r.limited_by.length ? `, limited by ${r.limited_by.join(", ")}` : ""}: Berry-phase `
    + "results (AHC, SHC, Berry curvature) from this model may be off. You can still use it.";
}

// "Suggest orbitals" (skfitter.suggest = SKFitter's suggest_orbitals): one row per element and orbital family
export interface SuggestChannel {
  channel: string; element: string; family: string; in_model: boolean;
  absolute: number; weighted: number; average: number; missing_share: number | null;
  centre_eV: number | null; electrons: number; filled: number;
  extra_parameters?: number | null; extra_parameters_error?: string;
  symmetry?: { groups: string[]; mixing: number; site_symmetry: string[] };
}
export interface SuggestResult {
  channels: SuggestChannel[]; candidates: string[]; model_channels: string[]; cutoff: number;
  suggested: { absolute: string[]; weighted: string[] };
  suggested_config: { absolute: Record<string, string[]>; weighted: Record<string, string[]> };
  missing_average: number; unassigned_average: number; unprojected: Record<string, string[]>;
  unprojected_note: string | null; extra_sites: Record<string, string[]>; band_numbers: number[]; n_k: number;
  states: number; states_left_out: number; model_parameters: number; energy_floor: number;
  weights: { fermi_weight: number; fermi_window: number }; cfg: Cfg;
}

/** The suggestion's rows: families the model lacks first (largest share of what it misses), then the rest. */
export function suggestRows(r: SuggestResult): SuggestChannel[] {
  return [...r.channels].sort((a, b) => Number(a.in_model) - Number(b.in_model)
    || (b.missing_share ?? 0) - (a.missing_share ?? 0) || b.absolute - a.absolute);
}

/** The set-up with one more orbital family on an element (extra sites, magnetic orbitals and the rest kept). */
export function addFamily(cfg: Cfg, element: string, family: string): Cfg {
  const have = cfg.orbital_config[element] ?? [];
  return have.includes(family) ? cfg : { ...cfg, orbital_config: { ...cfg.orbital_config, [element]: [...have, family] } };
}

/** The set-up with the orbitals a suggestion method gives (only elements of the DFT cell and extra sites change). */
export function applySuggested(cfg: Cfg, orbitals: Record<string, string[]>): Cfg {
  return Object.entries(orbitals).reduce((c, [el, fams]) => fams.reduce((c2, f) => addFamily(c2, el, f), c), cfg);
}

export function useSkForms() {
  return useQuery({ queryKey: ["skfitter-forms"], queryFn: () => get<SkForms>("/skfitter/forms"), staleTime: Infinity });
}

export const bandView = (body: { job_id: string; color_by: string; atoms: string; orbital: string; emin: number; emax: number; spin_view: string }) =>
  post<BandView>("/skfitter/bands", body);
export const setupView = (job_id: string, cfg: Cfg, opts: FitOptions) => post<SetupView>("/skfitter/setup", { job_id, cfg, opts });
/** Orbital character of the bands selected for the fit at one k-point of the DFT path (DFT projections). */
export interface CharacterView {
  points: { label: string; index: number; frac: number[] }[];        // high-symmetry points of the DFT path
  k: { index: number; frac: number[]; label: string | null; asked: number[] | null; distance: number; x: number } | null;
  channels: string[];                                                 // "<element> <family>", "other", "unassigned"
  rows: { band: number; E: number; spin: "up" | "down" | null; weights: Record<string, number>; total: number }[];
  error: string;
}
export const characterView = (job_id: string, cfg: Cfg, sel: { point?: string; k?: number[] }) =>
  post<CharacterView>("/skfitter/character", { job_id, cfg, ...sel });

/** Γ for G in a k-path label ("G'" -> "Γ′"). */
export const kLabel = (l: string) => l.replace(/^G(?=$|'|\d)/, "Γ").replace(/'/g, "′");

/** Horizontal stacked bars: one bar per fitted band (E - E_F), one colour per element and orbital family. */
export function characterFigure(cv: CharacterView, colors: string[]) {
  const rows = cv.rows;
  const name = (r: CharacterView["rows"][number]) => `${r.E >= 0 ? "+" : ""}${r.E.toFixed(3)} eV${r.spin ? (r.spin === "up" ? " ↑" : " ↓") : ""} · ${r.band + 1}`;
  const y = rows.map(name);
  let ci = 0;
  const data = cv.channels.map((c) => ({
    type: "bar", orientation: "h", name: c, y, x: rows.map((r) => r.weights[c] ?? 0),
    marker: { color: c === "unassigned" ? "#d4d2ca" : c === "other" ? "#9a9992" : colors[ci++ % colors.length],
      line: { color: "white", width: 0.5 } },
    hovertemplate: `${c}: %{x:.3f}<br>%{y}<extra></extra>`,
  }));
  const k = cv.k;
  const where = k ? (k.label ? kLabel(k.label) : `k = (${k.frac.map((v) => v.toFixed(3)).join(", ")})`) : "";
  return {
    data,
    layout: {
      barmode: "stack", bargap: 0.18,
      title: { text: `Orbital character at ${where}`, font: { size: 13 } },
      xaxis: { title: { text: "orbital weight (DFT projections)" }, range: [0, 1.02], zeroline: false },
      yaxis: { title: { text: "band at this k: E − E<sub>F</sub> · band number" }, autorange: true, type: "category", automargin: true,
        tickfont: { size: 10 } },
      legend: { orientation: "h", y: -0.18, x: 0, font: { size: 10 }, traceorder: "normal" },
      margin: { l: 10, r: 10, t: 40, b: 60 },
    },
  };
}

/** A saved fit's parameters; with the built model's job, a fit saved by the old engine comes back converted to the
 *  model's parameter names (``legacy``: names still old, ``note`` says what to do), and for a model with site classes /
 *  exchange per class the per-class values SKFitter's class_start fills from it (``class_filled``: how many), and for a
 *  per-shell model started from a decay-law fit the per-shell integrals of SKFitter's shell_start_from_decay
 *  (``shell_filled``). */
export const readParamFile = (file_id: string, model_job_id?: string) =>
  post<{ ok: boolean; error?: string; params?: Record<string, number>; legacy?: boolean; converted?: boolean; note?: string;
    class_filled?: number; shell_filled?: number }>(
    "/skfitter/paramfile", model_job_id ? { file_id, model_job_id } : { file_id });

// -- helpers ---------------------------------------------------------------------------------------------------
// files of the off-path run carry "extra" (or "offpath") in their names; the others must not
const OFF = "(?:extra|off.?path)";
const GUESS: Record<string, RegExp> = {
  vasprun: /vasprun.*\.xml$/i,
  kpoints: /^kpoints/i,
  qe_xml: new RegExp(`^(?!vasprun)(?!.*${OFF}).*\\.xml$`, "i"),
  qe_bands_in: new RegExp(`^(?!.*${OFF})(?:.*band.*\\.(in|pwi|inp)|.*\\.pwi)$`, "i"),
  qe_scf: /scf.*\.(out|log|xml)$/i,
  qe_projwfc: new RegExp(`^(?!.*${OFF}).*projwfc_up$`, "i"),
  qe_projwfc_down: /projwfc_down$/i,
  extra_xml: new RegExp(`${OFF}.*\\.xml$`, "i"),
  extra_bands_in: new RegExp(`${OFF}.*\\.(in|pwi|inp)$`, "i"),
  extra_projwfc: new RegExp(`${OFF}.*projwfc_up$`, "i"),
};
// the spin texture: a bands.x filband file is the one whose .1, .2 and .3 were uploaded too
const SPIN_SETS: Record<string, { base: string; off: boolean }> = {
  qe_spin: { base: "", off: false }, qe_spin_1: { base: "qe_spin", off: false }, qe_spin_2: { base: "qe_spin", off: false },
  qe_spin_3: { base: "qe_spin", off: false }, extra_spin: { base: "", off: true }, extra_spin_1: { base: "extra_spin", off: true },
  extra_spin_2: { base: "extra_spin", off: true }, extra_spin_3: { base: "extra_spin", off: true },
};
const offName = (name: string) => new RegExp(OFF, "i").test(name);

function guessSpin(role: string, uploads: StoredFile[], out: Record<string, string>): StoredFile | undefined {
  const set = SPIN_SETS[role];
  const names = new Set(uploads.map((f) => f.name));
  if (!set.base) {
    return uploads.find((f) => offName(f.name) === set.off && [1, 2, 3].every((i) => names.has(`${f.name}.${i}`))
      && !Object.values(out).includes(f.id));
  }
  const base = uploads.find((f) => f.id === out[set.base]);
  return base && uploads.find((f) => f.name === `${base.name}.${role.slice(-1)}`);
}

/** Which uploaded file is which DFT file, guessed from the names (newest first); keeps choices already made. */
export function guessFiles(roles: FileRole[], uploads: StoredFile[], current: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  const byNewest = [...uploads].sort((a, b) => b.created_at.localeCompare(a.created_at));
  for (const r of roles) {
    if (current[r.role] && uploads.some((f) => f.id === current[r.role])) { out[r.role] = current[r.role]; continue; }
    const re = GUESS[r.role];
    const hit = r.role in SPIN_SETS ? guessSpin(r.role, byNewest, out)
      : re && byNewest.find((f) => re.test(f.name) && !Object.values(out).includes(f.id));
    if (hit) out[r.role] = hit.id;
  }
  return out;
}

export function seedFrom(name: string): string {
  return name.trim().replace(/[^A-Za-z0-9_.-]+/g, "_").replace(/^[._-]+|[._-]+$/g, "").replace(/-/g, "_").toLowerCase() || "fit";
}

/** Magnetic orbitals can be chosen: spin-split bands, a non-collinear run with moments in its MAGMOM, or a compensated
 *  magnet (SKFitter's workflow.magnetic_possible, from the DFT data's magnetism). */
export function magneticPossible(m: { magnetic?: boolean; magnetism?: Magnetism | null }): boolean {
  return !!(m.magnetic || m.magnetism?.magnetic);
}

/** The set-up the desktop starts from for this DFT data (its SetupPage.populate). */
export function defaultCfg(forms: SkForms, dft: DftResult): Cfg {
  return {
    ...forms.setup_defaults,
    orbital_config: Object.fromEntries(dft.elements.map((e) => [e.symbol, [...e.default_orbitals]])),
    magnetic_orbitals: dft.meta.magnetic ? Object.fromEntries(dft.elements.map((e) => [e.symbol, [...e.default_magnetic]])) : {},
    include_soc: dft.meta.soc,
  };
}

/** The part of the set-up the parameter list depends on (the desktop's config_signature). */
export function cfgSignature(cfg: Cfg): string {
  const keep = ["orbital_config", "magnetic_orbitals", "n_bands_below", "n_bands_above", "n_neighbors", "symprec", "fit_eta",
    "fixed_eta", "include_soc", "non_orthogonal", "tb_nelect"] as const;
  const sig: unknown[] = keep.map((k) => [k, cfg[k]]);
  if ((cfg.hopping_mode ?? "decay") !== "decay") sig.push(["hopping_mode", cfg.hopping_mode]);   // decay: as before
  if (cfg.onsite_mixing?.length) sig.push(["onsite_mixing", [...cfg.onsite_mixing].sort()]);         // none: as before
  // SKFitter 1.1 / 1.1.1 options: only when not the default, so the signatures of older set-ups stay the same
  if (cfg.soc_orbitals && Object.values(cfg.soc_orbitals).some((v) => v.length)) sig.push(["soc_orbitals", cfg.soc_orbitals]);
  if (cfg.extra_sites && Object.keys(cfg.extra_sites).length) sig.push(["extra_sites", cfg.extra_sites]);
  if ((cfg.site_classes ?? "structure") !== "structure") {
    sig.push(["site_classes", cfg.site_classes]);
    if (cfg.moment_tol != null && cfg.moment_tol !== 0.05) sig.push(["moment_tol", cfg.moment_tol]);
    if (cfg.site_moments?.length) sig.push(["site_moments", cfg.site_moments]);
  }
  if ((cfg.exchange ?? "global") !== "global") sig.push(["exchange", cfg.exchange]);
  if (cfg.exchange === "stoner" && cfg.stoner_orbitals) sig.push(["stoner_orbitals", cfg.stoner_orbitals]);
  return JSON.stringify(sig);
}

export function tableFromModel(m: ModelResult): TableRow[] {
  return m.param_keys.map((k) => ({ key: k, group: m.groups[k] ?? "", start: fmt(m.initial[k]), lo: fmt(m.bounds[k][0]), hi: fmt(m.bounds[k][1]) }));
}

// -- starting values from published parameter sets (DFTB.org, NIST, Harrison, NRL) ------------------------------
export interface ParamSetInfo {
  id: string; name: string; kind: "dftb" | "nist" | "harrison" | "nrl"; description: string; source: string; url: string;
  licence: string; citation: string; version: string; notes: string; elements: string[];
  provides: { onsite: boolean; hopping: boolean; overlap: boolean };
  coverage?: { covered: string[]; missing: string[] };
  model_coverage?: ModelCoverage;                       // with a built model: its parameters the set gives
}
/** How many of a built model's parameters (SKFitter's element-pair names) a set gives, per group and in all. */
export interface ModelCoverage { groups: Record<string, [number, number]>; taken: number; total: number; percent: number; error?: string }
export interface StartValues {
  set: string; name: string; initial: Record<string, number>; bounds: Record<string, [number, number]>;
  source: Record<string, "set" | "default">; shift: number; alignment: "dft" | "fermi" | "none";
  coverage: Record<string, [number, number]>; notes: string[]; citation: string; licence: string;
  model_coverage?: ModelCoverage;
}
export const DEFAULT_START = "default";

/** The enabled parameter sets; with the built model's job also each set's coverage of that model's parameters. */
export function listParamSets(elements: string[], modelJobId?: string) {
  return get<ParamSetInfo[]>(`/skfitter/paramsets?elements=${encodeURIComponent(elements.join(","))}` +
    (modelJobId ? `&model_job_id=${encodeURIComponent(modelJobId)}` : ""));
}

/** "DFTB mio (Slater-Koster tables) - 80 % of the model's parameters" / "- no N" / "- none of the elements". */
export function setChoiceLabel(s: ParamSetInfo, elements: string[], kindLabel: string): { label: string; disabled: boolean } {
  const miss = s.coverage?.missing ?? [];
  const none = elements.length > 0 && miss.length === elements.length;
  const mc = s.model_coverage;
  const cov = none ? " - none of the elements"
    : mc && mc.total > 0 ? ` - ${Math.round(mc.percent)} % of the model's parameters${miss.length ? ` (no ${miss.join(", ")})` : ""}`
    : miss.length ? ` - no ${miss.join(", ")}` : "";
  return { label: `${s.name} (${kindLabel})${cov}`, disabled: none };
}

export function startValues(modelJobId: string, setId: string) {
  return post<StartValues>("/skfitter/startvalues", { model_job_id: modelJobId, set_id: setId });
}

/** The model's parameter table with a set's starting values and bounds (defaults where the set has nothing). */
export function tableFromStart(m: ModelResult, s: StartValues): TableRow[] {
  return m.param_keys.map((k) => {
    const b = s.bounds[k] ?? m.bounds[k];
    return { key: k, group: m.groups[k] ?? "", start: fmt(s.initial[k] ?? m.initial[k]), lo: fmt(b[0]), hi: fmt(b[1]),
      src: s.source[k] === "set" ? "set" : "default" };
  });
}

/** Values written for the global exchange (delta_spin_<El>_<x>) given to every per-class key it stands for (the
 *  model's ``exchange_classes``, from the server's SKFitter call); a per-class key named explicitly wins. */
export function expandExchange<T>(values: Record<string, T>, classes?: Record<string, string[]>): Record<string, T> {
  if (!classes) return values;
  const out: Record<string, T> = {};
  for (const [k, v] of Object.entries(values)) for (const c of classes[k] ?? []) out[c] = v;
  return { ...out, ...Object.fromEntries(Object.entries(values).filter(([k]) => !classes[k])) };
}

/** The starting values / bounds an illustrative project fixes, on top of the table (rows of other models are kept);
 *  with exchange per site class a global Δ value applies to every class (``classes``: the model's exchange_classes). */
export function applyOverrides(rows: TableRow[], overrides?: Record<string, [number, number, number]>,
  classes?: Record<string, string[]>): TableRow[] {
  if (!overrides) return rows;
  const all = expandExchange(overrides, classes);
  return rows.map((r) => {
    const o = all[r.key];
    return o ? { ...r, start: fmt(o[0]), lo: fmt(o[1]), hi: fmt(o[2]) } : r;
  });
}

/** "3 of 4 on-site energies, 5 of 5 integrals" */
export function coverageText(c: StartValues["coverage"]): string {
  const names: Record<string, string> = { onsite: "on-site energies", hopping: "integrals", overlap: "overlaps", decay: "decay exponents" };
  return Object.entries(c).map(([g, [n, t]]) => `${n} of ${t} ${names[g] ?? g}`).join(", ");
}

export const fmt = (v: number | null | undefined) => (v == null || !Number.isFinite(v) ? "" : String(Number(v.toPrecision(6))));

/** Starting values and bounds from the table (the desktop's read_table): errors per row, starts clipped into bounds. */
export function readTable(rows: TableRow[]): { initial: Record<string, number>; bounds: Record<string, [number, number]>; errors: Record<string, string> } {
  const initial: Record<string, number> = {};
  const bounds: Record<string, [number, number]> = {};
  const errors: Record<string, string> = {};
  for (const r of rows) {
    if (r.fixed) {
      const v = r.start.trim() === "" ? NaN : Number(r.start);
      if (!Number.isFinite(v)) { errors[r.key] = "a fixed parameter needs a start value"; continue; }
      initial[r.key] = v;
      bounds[r.key] = [v - FIX_HALF_WIDTH, v + FIX_HALF_WIDTH];
      continue;
    }
    const [v, lo, hi] = [r.start, r.lo, r.hi].map((t) => (t.trim() === "" ? NaN : Number(t)));
    if (![v, lo, hi].every(Number.isFinite)) { errors[r.key] = "start, lower and upper must be numbers"; continue; }
    if (!(lo < hi)) { errors[r.key] = "the lower bound must be smaller than the upper bound"; continue; }
    initial[r.key] = Math.min(Math.max(v, lo), hi);
    bounds[r.key] = [lo, hi];
  }
  return { initial, bounds, errors };
}

/** Put a saved fit's values into the "Start" column; returns the new rows and how many were taken. */
export function applySaved(rows: TableRow[], params: Record<string, number>,
  classes?: Record<string, string[]>): [TableRow[], number] {
  const all = expandExchange(params, classes);
  let n = 0;
  const next = rows.map((r) => (r.key in all ? (n++, { ...r, start: fmt(all[r.key]) }) : r));
  return [next, n];
}

// -- SKFitter's parameter names (1.0rc5+: integrals per element pair) ------------------------------------------------
/** A two-centre integral key as SKFitter names it: v_<El1>_<o1>-<El2>_<o2>_<integral>[_<n>] (s_ for overlaps), e.g.
 *  'v_B_pz-N_pz_ppp_1'. Mirrors skfitter.core.parse_integral_key; null for anything else. */
export interface IntegralKey { pre: "v" | "s"; el1: string; tag1: string; el2: string; tag2: string; label: string;
  shell: number | null; btype: string; pair: string }
const INTEGRAL_RE = /^(v|s)_([A-Z][a-z]?)_([^_\-]+)-([A-Z][a-z]?)_([^_\-]+)_([spdf*]+)(?:_(\d+))?$/;
/** The unordered element pair of two elements, as SKFitter labels it ('Mn', 'Ir' -> 'Ir-Mn'). */
export const elementPair = (a: string, b: string) => [a, b].sort().join("-");
export function parseIntegralKey(key: string): IntegralKey | null {
  const m = INTEGRAL_RE.exec(key);
  if (!m) return null;
  const [, pre, el1, tag1, el2, tag2, label, n] = m;
  return { pre: pre as "v" | "s", el1, tag1, el2, tag2, label, shell: n === undefined ? null : Number(n),
    btype: `${el1}_${tag1}-${el2}_${tag2}_${label}`, pair: elementPair(el1, el2) };
}
const BOND_SYMBOL: Record<string, string> = { s: "σ", p: "π", d: "δ", f: "φ" };
/** 'B pz–N pz π' for an integral key (or bond type) - skfitter.structure.integral_label. */
export function integralLabel(key: string): string {
  const p = parseIntegralKey(key) ?? parseIntegralKey(`v_${key}`);
  if (!p) return key;
  const m = p.label[p.label.length - 1];
  return `${p.el1} ${p.tag1}–${p.el2} ${p.tag2} ${BOND_SYMBOL[m] ?? m}`;
}
/** A readable name for a parameter of the table: integrals with their pair shell, η of a pair's integral; '' for the
 *  rest (on-site, λ, Δ keys are readable as they are). Old keys (v_dds_0) are not parsed: they come only from files of
 *  the old engine, which the server converts. */
export function paramLabel(key: string): string {
  const p = parseIntegralKey(key);
  if (p) return `${p.pre === "s" ? "overlap " : ""}${integralLabel(key)}${p.shell === null ? "" : ` · ${p.pair.replace("-", "–")} shell ${p.shell + 1}`}`;
  const e = /^eta_(s_)?(.+)$/.exec(key);
  if (e && parseIntegralKey(`v_${e[2]}`)) return `η ${e[1] ? "overlap " : ""}${integralLabel(e[2])}`;
  return "";
}


export const FIT_FILE = /(_fit\.json|_fit\.txt|_params\.json|_params\.txt)$/;

// -- step 4: Wannier export, its band check, and the way to Properties ----------------------------------------------
// (Berry curvature, AHC and SHC moved to Properties in M3f; property runs made before stay viewable as PropItems)
export interface PropItem {
  tag: string; label: string; spec: Record<string, unknown>; error?: string; traceback?: string; elapsed?: number;
  summary?: [string, string][]; notes?: string[];
  table?: { headers: string[]; rows: string[][]; n_total: number; step?: number };
  png?: string; dat?: string;
}

export interface PropResult { seed: string; items: PropItem[]; total: number; stopped?: string; unit_hint?: string }
// the Wannier90 export and its band check (C4): written model vs SKFitter (path, random k) and both vs DFT on the path
export interface BandCheckSet { n_k: number; rms_meV: number; max_meV: number; rms_near_fermi_meV: number; max_near_fermi_meV: number }
export interface BandCheck {
  num_wann: number; n_R: number; sets: Record<string, BandCheckSet>;
  vs_dft_path: { skfitter_rmse_meV: number; written_rmse_meV: number; skfitter_near_fermi_meV?: number; written_near_fermi_meV?: number };
  worst_rms_near_fermi_meV: number; tolerance_meV: number; passed: boolean;
}
type ExportFiles = { tb: string; hr: string; centres: string; check?: string; png?: string; zip?: string };
export interface ExportResult { seed: string; kmesh: number[] | "auto"; files: ExportFiles; names: ExportFiles;
  mesh_used?: number[] | null; exact?: boolean; mesh_note?: string; mesh_scan?: { mesh: number[]; rms_near_fermi_meV: number; n_R: number }[];
  check?: BandCheck }

/** How the export sampled H(R): exact (orthogonal), or the Löwdin H(R) on the mesh used (and how it was chosen). */
export function exportMeshText(r: ExportResult): string {
  if (r.exact) return "exact H(R) (orthogonal model)";
  const used = r.mesh_used ?? (Array.isArray(r.kmesh) ? r.kmesh : null);
  const how = r.kmesh === "auto" ? `automatic: ${r.mesh_scan?.length ?? 0} mesh${(r.mesh_scan?.length ?? 0) === 1 ? "" : "es"} tried` : "given";
  return used ? `Löwdin H(R) on a ${used.join("×")} k-mesh (${how})` : "Löwdin H(R)";
}

/** Layered cell (long c axis, as the desktop's guess_export_kmesh): 12×12×1 export; otherwise 8×8×8. */
export function isLayered(lattice: number[][]): boolean {
  const len = lattice.map((v) => Math.hypot(...v));
  return len[2] > 2.5 * Math.max(len[0], len[1]);
}

export function exportKmesh(lattice: number[][]): number[] {
  return isLayered(lattice) ? [12, 12, 1] : [8, 8, 8];
}

// -- SKFitter 1.1 / 1.1.1 set-up options (Phase B) ---------------------------------------------------------------------
/** A saved set-up still fits the DFT data: orbitals for exactly its elements, plus any extra (non-atomic) sites. */
export function cfgFits(cfg: Cfg | undefined, elements: string[]): cfg is Cfg {
  if (!cfg) return false;
  const extra = new Set(Object.keys(cfg.extra_sites ?? {}));
  const keys = Object.keys(cfg.orbital_config);
  return elements.every((e) => keys.includes(e)) && keys.every((k) => elements.includes(k) || extra.has(k));
}

/** The spin-orbit choices of an element's orbital set: its p / d / f families and their symmetry subshells
 *  (``family`` gives an orbital group's family, from the form's orbital layout). */
export function socChoices(orbitals: string[], family: (o: string) => string): string[] {
  const fams = [...new Set(orbitals.map(family))].filter((f) => ["p", "d", "f"].includes(f));
  const subs = orbitals.filter((o) => family(o) !== o && ["p", "d", "f"].includes(family(o)));
  return [...fams, ...subs];
}

/** soc_orbitals with one entry switched on / off; an element left with nothing is removed. */
export function toggleSoc(soc: Record<string, string[]>, el: string, entry: string, on: boolean): Record<string, string[]> {
  const cur = new Set(soc[el] ?? []);
  if (on) cur.add(entry); else cur.delete(entry);
  const out = { ...soc, [el]: [...cur] };
  if (!out[el].length) delete out[el];
  return out;
}

/** "X", "X2", ... - a label for a new extra site that is not taken (labels must not be element symbols). */
export function newExtraLabel(cfg: Cfg): string {
  const taken = new Set([...Object.keys(cfg.orbital_config), ...Object.keys(cfg.extra_sites ?? {})]);
  for (let n = 1; ; n++) { const l = n === 1 ? "X" : `X${n}`; if (!taken.has(l)) return l; }
}

/** The set-up with one more extra site (label, fractional position); a new label gets an s orbital. */
export function addExtraSite(cfg: Cfg, label: string, frac: number[]): Cfg {
  const sites = { ...(cfg.extra_sites ?? {}) };
  sites[label] = [...(sites[label] ?? []), frac];
  const oc = label in cfg.orbital_config ? cfg.orbital_config : { ...cfg.orbital_config, [label]: ["s"] };
  return { ...cfg, extra_sites: sites, orbital_config: oc };
}

/** The set-up without the i-th position of ``label``; the last one removes the label and its orbitals. */
export function removeExtraSite(cfg: Cfg, label: string, i: number): Cfg {
  const sites = { ...(cfg.extra_sites ?? {}) };
  const left = (sites[label] ?? []).filter((_, j) => j !== i);
  const oc = { ...cfg.orbital_config };
  const soc = cfg.soc_orbitals ? { ...cfg.soc_orbitals } : undefined;
  if (left.length) sites[label] = left;
  else { delete sites[label]; delete oc[label]; if (soc) delete soc[label]; }
  const out: Cfg = { ...cfg, orbital_config: oc, extra_sites: Object.keys(sites).length ? sites : undefined };
  if (cfg.soc_orbitals) out.soc_orbitals = soc && Object.keys(soc).length ? soc : undefined;
  return out;
}

/** Can the model fit the DFT spin texture: Quantum ESPRESSO with the bands.x spin files read in the DFT step, or a
 *  VASP non-collinear run (vasprun.xml) - in both cases a model with spin-orbit coupling. */
export function spinTexturePossible(dft: DftResult): boolean {
  return dft.meta.dft_code === "espresso" ? !!dft.dft.files.qe_spin : !!dft.meta.soc;
}

/** The set-up's off-path k-points and spin texture for these DFT data: extra_kpoints only with the off-path file (its
 *  defaults when new), spin_texture only where it can be fitted (on by default when the spin files were given). */
export function withSideData(cfg: Cfg, dft: DftResult): Cfg {
  const out: Cfg = { ...cfg };
  if (!dft.dft.files.extra_xml) delete out.extra_kpoints;
  else if (cfg.extra_kpoints !== null) out.extra_kpoints = { ...EXTRA_KPOINTS_DEFAULTS, ...(cfg.extra_kpoints ?? {}) };
  if (!spinTexturePossible(dft) || !cfg.include_soc) delete out.spin_texture;
  else if (out.spin_texture === undefined) out.spin_texture = dft.meta.dft_code === "espresso";
  return out;
}

/** The set-up as the server takes it: optional keys that are unset or at their default left out. */
export function cleanCfg(cfg: Cfg): Cfg {
  const out: Cfg = { ...cfg };
  if (!out.include_soc || !out.soc_orbitals || !Object.keys(out.soc_orbitals).length) delete out.soc_orbitals;
  if (!out.extra_sites || !Object.keys(out.extra_sites).length) delete out.extra_sites;
  if ((out.site_classes ?? "structure") === "structure") { delete out.site_classes; delete out.moment_tol; delete out.site_moments; }
  if ((out.exchange ?? "global") === "global") delete out.exchange;
  // Stoner families: only with exchange = "stoner", only magnetic orbitals of the element, none listed = all
  if (out.exchange !== "stoner" || !out.stoner_orbitals) delete out.stoner_orbitals;
  else {
    const so = Object.fromEntries(Object.entries(out.stoner_orbitals)
      .map(([e, xs]) => [e, xs.filter((x) => (out.magnetic_orbitals[e] ?? []).includes(x))]).filter(([, xs]) => xs.length));
    if (Object.keys(so).length) out.stoner_orbitals = so; else delete out.stoner_orbitals;
  }
  return out;
}
