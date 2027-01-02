// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module (Quantum ESPRESSO runs; running is Advanced plan): the server's routes
// (server/prayoga_server/api/dft.py), helpers that read and change a recipe (docs/QE_RECIPES.md), and the way from a
// finished run into SKFitter ("Import from a DFT project", "Use in SKFitter").
import { useQuery } from "@tanstack/react-query";
import { del, get, post, put, type Project } from "./api";
import type { StructureView } from "./lattice";

export type Recipe = Record<string, any>;

export interface QeTemplate { id: string; name: string; description: string; file: string }

export interface QeStatus {
  available: boolean;              // a QE worker is deployed on this server
  allowed: boolean;                // the user's plan includes Quantum ESPRESSO runs
  limits: Record<string, { value: number | boolean; label: string; unit: string }>;
  templates: QeTemplate[];
  library: { files: number; elements: string[]; sources: string[] };
  libraries?: QeLibrary[];         // the pseudopotential libraries a recipe can take its files from
  protocols?: { id: ProtocolId; label: string; about: string; library: string | null }[];
  nprocs: number;
  budget?: QeBudget;               // the user's Quantum ESPRESSO hours this month (UTC)
  queue: { running: number; queued: number };
  /** each QE queue's load (1.0.1): small is null where the server has no small worker */
  queues?: { main: QueueLoad; small: QueueLoad | null };
  /** the Run section's Queue: shown only when true (plan limit dft.queue_choice, site admins, a small worker) */
  queue_choice?: boolean;
  my_jobs: { id: string; status: string; position: number | null; project_id: string | null }[];
}

export interface QueueLoad { running: number; queued: number }
export type QueueChoice = "auto" | "main" | "small";
/** One queue's load, as the Run section shows it next to the Queue choice. */
export const fmtQueueLoad = (l: QueueLoad) => `${l.running} running, ${l.queued} waiting`;
/** The run card's queue line: the queue used, and whether it was chosen. */
export interface QueueRecord { queue: string; label: string; chosen: boolean }

/** dft.qe_hours_month: hours of the plan (or the admin's override), used and left this month. */
export interface QeBudget { hours: number; used: number; left: number }

/** Hours as "3 h 05 min" / "40 min". */
export function fmtHours(h: number): string {
  const m = Math.round(h * 60);
  return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`;
}

export type ProtocolId = "fast" | "balanced" | "precise";
/** A pseudopotential library of the server (a source table: SSSP, PseudoDojo, ...). */
export interface QeLibrary {
  name: string; description: string; family: string; functional: string; relativistic: string; accuracy: string;
  url: string; licence: string; citation: string; elements: number; files: number; levels: string[];
}
/** A recipe's protocol (how it was made): fast / balanced / precise with a library. */
export interface RecipeProtocol { name: ProtocolId | null; library: string | null }
export const recipeProtocol = (r: Recipe | null | undefined): RecipeProtocol | null =>
  r?.protocol ? { name: r.protocol.name ?? null, library: r.protocol.library ?? null } : null;

/** A UPF file uploaded to a DFT project: what it is, or why it cannot be used. */
export interface UserPseudo {
  file_id: string; name: string; size: number; problem: string | null; element?: string; pseudo_type?: string;
  relativistic?: string; functional?: string; z_valence?: number | null; orbitals?: string; ecutwfc?: number | null;
}
export const USER_PSEUDO_MAX_BYTES = 10 * 1024 * 1024;

export interface PseudoOption {
  file: string; element: string; source: string; ecutwfc: number; ecutrho: number; relativistic: string;
  pseudo_type: string; functional: string; z_valence: number | null; orbitals: string; projections: boolean;
  recommended: boolean; notes: string[];
}

export interface PseudoTable {
  spin: string;
  options: Record<string, PseudoOption[]>;
  missing: string[];
  recommended_cutoffs: { ecutwfc: number; ecutrho: number };
}

export interface QeIssue { level: "error" | "warning" | "note"; code: string; where: string; message: string }

export interface QeEstimate {
  atoms: number; volume_A3: number | null; plane_waves: number | null; fft_grid: number[] | null;
  kpoints_scf: number | null; kpoints_bands: number; bands: number | null; spinor: number; spins: number;
  memory_mb: number | null; work: number | null;
  fft_smooth?: number[] | null; kpoints_scf_irr?: number | null; bands_scf?: number | null;
  serial_seconds?: number | null;                // the run-time model's time on one process (prayoga_dft.qe.estimate_size)
}

export interface QeCheck {
  ok: boolean; allowed: boolean; issues: QeIssue[]; estimate: QeEstimate | null; expected_outputs: string[] | null;
  inputs: Record<string, string> | null; yaml: string;
  /** The recipe's phonons as the server would run them (P3; null / absent without a phonons block). */
  phonons?: PhononPlan | null;
  /** Where the run goes, as the dispatcher sends it: the small or the main QE worker, its processes, the rough time
   * of the whole run (every part of a phonon run in parts). */
  lane?: QeLane | null;
  /** With from_run: does the recipe (as edited - the form, the YAML tab, a file) still match that run's SCF? The same
   * test the run makes; message: why not. */
  scf_from?: { ok: boolean; job_id: string; mode: ScfMode; message?: string } | null;
}

export interface QeLane { queue: string; label: string; nprocs: number; seconds: number | null; parts: number | null; chosen?: boolean;
  /** pw.x / ph.x k-point pools (-nk) per step, only those over 1 (1.0.1) */
  pools?: Record<string, number>;
  /** the time scaled by this server's own finished runs on the queue (1.0.1): seconds is the calibrated time */
  calibration?: TimeCalibration; seconds_model?: number | null }
export interface TimeCalibration { factor: number; runs: number; queue: string }

/** " · k-point pools: scf 4, bands 2" (empty when none) */
export function fmtPools(pools?: Record<string, number> | null): string {
  const e = Object.entries(pools ?? {}).filter(([, k]) => k > 1);
  return e.length ? ` · k-point pools: ${e.map(([st, k]) => `${st} ${k}`).join(", ")}` : "";
}

/** " (calibrated on 12 runs here: ×1.4)" (empty without a calibration) */
export function fmtCalibration(c?: TimeCalibration | null): string {
  return c ? ` (calibrated on ${c.runs} run${c.runs > 1 ? "s" : ""} here: ×${c.factor.toFixed(c.factor < 1 ? 2 : 1)})` : "";
}

/** POST /dft/check "phonons": q-points after symmetry, perturbations, ph.x's rough seconds on the worker's processes,
 * the parts of whole q-points [[first, last], ...] (null: one q-point does not fit in a job). */
export interface PhononPlan {
  qmesh: number[] | null; q_irreducible: number | null; perturbations: number | null; dielectric: boolean;
  seconds: number | null; seconds_rest: number | null; nprocs: number; time_limit_s: number | null;
  parts: number[][] | null; relax: boolean;
  /** the worker it goes to ("small queue" / "main queue"; every part of a run in parts goes there) */
  lane?: string;
  /** finite displacements (P4): the supercell, its atoms, the displaced supercells, one supercell's SCF (seconds,
   * memory); items 1..N the supercells and N + 1 the cell's own run, cut into parts; a smaller supercell to offer */
  method?: "dfpt" | "finite_displacement";
  supercell?: number[][]; supercell_atoms?: number; displacements?: number; description?: string | null;
  seconds_each?: number | null; memory_mb?: number | null; items?: number | null;
  nac?: { mode: "dfpt" | "given" | "off"; reason: string };
  smaller?: { matrix: number[][]; description: string; atoms: number; memory_mb: number | null; exact: string[];
    interpolated: string[] } | null;
}

/** A run's phonons (GET /dft/runs/{job}/phonons, format prayoga-qe-phonons): frequencies in cm-1. */
export interface QePhonons {
  format: string; version: number; qmesh: number[] | null; q_irreducible: number | null; asr: string; dielectric: boolean;
  /** finite displacements (P4): phonopy's supercell, the displaced supercells, how the force constants and the LO-TO
   * term were made */
  method?: "dfpt" | "finite_displacement"; supercell?: number[][]; supercell_atoms?: number; displacements?: number;
  displacement?: number; force_constants?: string; nac?: "dfpt" | "given" | "off";
  /** breaks: indices where the path starts again after a jump (K|U): the curves are not joined there */
  dispersion?: { x: number[]; branches: number[][]; ticks: { x: number; label: string }[]; breaks?: number[] };
  dos?: { frequencies_cm1: number[]; total: number[]; atoms: number[][] };
  /** Gamma: frequencies with the acoustic sum rule (raw: ph.x's own), epsilon_inf, Born charges per atom */
  gamma?: { frequencies_cm1: number[]; raw_frequencies_cm1?: number[]; asr_applied?: boolean;
    epsilon: number[][] | null; born: { atom: number; Z: number[][] }[] | null; born_raw?: { atom: number; Z: number[][] }[] | null };
  imaginary: { min_cm1: number; x: number } | null;
}

/** The phonons line of a run's summary (qe.phonons). */
export interface PhononSummary {
  qmesh: number[] | null; q_irreducible: number | null; max_cm1: number | null; min_cm1: number | null;
  gamma_cm1: number[]; gamma_raw_cm1?: number[]; imaginary: { min_cm1: number; x: number } | null; epsilon_inf?: number;
  q_done?: number[]; part?: { start_q: number; last_q: number } | null;
  /** finite displacements (P4): the supercell, its atoms (runs after 22 Dec), the displaced supercells, each one's SCF */
  method?: "dfpt" | "finite_displacement"; supercell?: number[][]; supercell_atoms?: number; displacements?: number;
  seconds_per_supercell?: number[]; nac?: string;
}

/** A part of a phonon run in parts (job result phonon_part). */
export interface PhononPart { index: number; parts: number[][] | number; start_q: number; last_q: number; final: boolean }

export type PhononUnit = "cm-1" | "THz" | "meV";
export const PHONON_UNITS: { value: PhononUnit; label: string }[] = [
  { value: "cm-1", label: "cm⁻¹" }, { value: "THz", label: "THz" }, { value: "meV", label: "meV" }];
/** cm-1 in another unit (1 THz = 33.35641 cm-1, 1 meV = 8.065544 cm-1). */
export function fromCm1(v: number, unit: PhononUnit): number {
  return unit === "THz" ? v / 33.35641 : unit === "meV" ? v / 8.065544 : v;
}

/** The recipe's phonons block on (DFPT with the defaults: qspacing 0.5, tr2_ph 1e-14, asr crystal, dielectric auto)
 * or off; `patch` changes its fields (undefined removes one). */
/** The phonons block's fields of each method (the server refuses the other method's). */
export const PHONON_DFPT_FIELDS = ["qmesh", "qspacing", "tr2_ph", "asr", "dielectric", "alpha_mix"];
export const PHONON_FD_FIELDS = ["supercell", "supercell_min_length", "displacement", "nac"];

/** The block with another method: that method's fields only (path and dos kept). */
export function withPhononMethod(r: Recipe, method: "dfpt" | "finite_displacement"): Recipe {
  const old = (typeof r.phonons === "object" && r.phonons ? r.phonons : {}) as Record<string, unknown>;
  const drop = method === "dfpt" ? PHONON_FD_FIELDS : PHONON_DFPT_FIELDS;
  const next: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(old)) if (!drop.includes(k) && k !== "method") next[k] = v;
  if (method === "finite_displacement") next.method = method;
  return { ...r, phonons: next };
}

export function withPhonons(r: Recipe, on: boolean, patch: Record<string, unknown> = {}): Recipe {
  const { phonons: old, ...rest } = r;
  if (!on) return rest;
  const base: Record<string, unknown> = typeof old === "object" && old ? { ...(old as Record<string, unknown>) } : {};
  for (const [k, v] of Object.entries(patch)) {
    if (v === undefined) delete base[k]; else base[k] = v;
  }
  return { ...rest, phonons: base };
}

/** "3 q-points · ≤ 18 perturbations · ph.x about 40 s · 2 jobs" from the Check's phonon plan; for finite
 * displacements "64 atoms · 1 displaced supercell · pw.x about 5 min each · about 5.6 GB". */
export function fmtPhononPlan(p: PhononPlan): string {
  if (p.method === "finite_displacement") {
    const out = [`supercell ${p.description ?? "?"}: ${p.supercell_atoms ?? "?"} atoms`,
      `${p.displacements ?? "?"} displaced supercell${p.displacements === 1 ? "" : "s"}`];
    if (p.seconds_each != null) out.push(`pw.x ${roughFromSeconds(p.seconds_each)} each`);
    if (p.memory_mb != null) out.push(`about ${(p.memory_mb / 1024).toFixed(1)} GB`);
    if (p.parts && p.parts.length > 1) out.push(`${p.parts.length} jobs one after another`);
    return out.join(" · ");
  }
  const out = [`${p.q_irreducible ?? "?"} q-point${p.q_irreducible === 1 ? "" : "s"}`, `≤ ${p.perturbations} perturbations`];
  if (p.seconds != null) out.push(`ph.x ${roughFromSeconds(p.seconds)}`);
  if (p.parts && p.parts.length > 1) out.push(`${p.parts.length} jobs one after another`);
  return out.join(" · ");
}

/** "about 40 s" / "about 3 min" / "about 1.5 h". */
export function roughFromSeconds(seconds: number): string {
  if (seconds < 90) return `about ${Math.max(10, Math.round(seconds / 10) * 10)} s`;
  if (seconds < 5400) return `about ${Math.round(seconds / 60)} min`;
  return `about ${(seconds / 3600).toFixed(1)} h`;
}

/** Notes grouped by the recipe section they are about (from `where`: "phonons", "bands.path" -> "bands", ...), in the
 * order the sections first appear. */
export function notesBySection(notes: QeIssue[]): { section: string; notes: QeIssue[] }[] {
  const names: Record<string, string> = { phonons: "Phonons", bands: "Bands", scf: "SCF", structure: "Structure", species: "Pseudopotentials",
    pseudo: "Pseudopotentials", relax: "Relaxation", dos: "Density of states", spin: "Spin", hubbard: "DFT+U", defect: "Defect",
    surface: "Surface", electrons: "Electrons", cutoffs: "Cutoffs", estimate: "Size and time", occupations: "Occupations",
    magnetism: "Magnetism", spin_texture: "Spin texture", projwfc: "Projections" };
  const out: { section: string; notes: QeIssue[] }[] = [];
  for (const n of notes) {
    const key = (n.where || n.code || "").split(/[.[]/)[0];
    const section = names[key] ?? (key ? key[0].toUpperCase() + key.slice(1).replace(/_/g, " ") : "General");
    const g = out.find((x) => x.section === section);
    if (g) g.notes.push(n); else out.push({ section, notes: [n] });
  }
  return out;
}

/** What a dft.qe job adds to the DFT result. */
export interface QeSummary {
  qe_version: string | null; fermi_energy_eV: number | null; fermi_source: string | null; gap_eV: number | null;
  kpoints_path: number; bands: number; electrons: number; lsda: boolean; noncolin: boolean; spinorbit: boolean;
  seconds: number; steps: Record<string, { seconds: number; iterations?: number; bfgs_steps?: number }>; warnings: string[]; nprocs: number;
  recipe: string | null; template: string | null; pdos_files?: number; queue?: QueueRecord;
  gap_direct?: boolean | null; total_magnetization?: number | null; absolute_magnetization?: number | null; site_moments?: number[] | null;
  hubbard_moments?: { definition: string; projector: string;
    atoms: { atom: number; label?: string; up: number; down: number; total: number; moment: number }[] } | null;
  hubbard_v?: { pairs: number; pw_table: number; mismatch: string[] } | null;
  dos?: { points: number; emin_eV: number; emax_eV: number; spin: boolean; projections: string[]; kmesh: number[]; degauss_Ry: number } | null;
  relax?: RelaxSummary | null;
  phonons?: PhononSummary | null;
  scf_convergence?: ScfLadder | null;
}

/** The SCF convergence ladder's record (recipe field convergence): the level accepted and the energy over the tail. */
export interface ScfLadder {
  target_Ry: number; accepted_Ry: number | null; median_Ry?: number | null;
  /** the iterations the median is taken over: the stalled window, or the last 50 at max_iterations */
  median_iterations?: number; iterations: number;
  stopped: "converged" | "stall" | "max_iterations"; energy_eV?: number; spread_meV?: number; mean_eV?: number;
  std_meV?: number; tail_iterations?: number; finishing_pass?: { seconds: number; returncode: number };
}

/** The relaxation of a run (recipe field relax; pw.x 'relax' before the SCF). */
export interface RelaxSummary {
  converged: boolean; bfgs_steps: number; scf_cycles: number; energy_start_eV: number | null; energy_final_eV: number | null;
  energy_change_eV: number; total_force_Ry_bohr: number | null; forc_conv_thr: number | null; atoms: number; fixed_atoms: number;
  max_displacement_A: number; displacements: { atom: number; species: string; d_A: number }[]; all_displacements_A?: number[];
  /** A variable-cell relaxation (relax.cell, pw.x vc-relax): the cell before and after. */
  cell?: RelaxCell;
}
export interface RelaxCellParams { a: number; b: number; c: number; alpha: number; beta: number; gamma: number; volume_A3: number }
export interface RelaxCell {
  cell_dofree: string; press_target_kbar: number; press_conv_thr_kbar: number; initial: RelaxCellParams; final: RelaxCellParams;
  volume_change_pct: number; length_change_pct: { a: number; b: number; c: number }; pressure_kbar: number | null;
  lattice_A: number[][];
}

/** A run's density of states (GET /dft/runs/{job}/dos): eV, states / eV / cell. */
export interface QeDos {
  energies: number[]; spin: boolean; fermi_eV: number | null; fermi_nscf_eV?: number | null; kmesh?: number[]; degauss_Ry?: number;
  total: { dos?: number[]; up?: number[]; down?: number[] };
  projected: { element: string; species: string[]; l: string; dos?: number[]; up?: number[]; down?: number[] }[];
  /** a defect supercell's DOS on its atoms and neighbour shells (D-2) */
  groups?: { name: string; atoms: number[]; dos?: number[]; up?: number[]; down?: number[] }[];
}
/** One run of a DFT project (GET /dft/projects/{id}/runs). */
export interface QeRun {
  job_id: string; status: string; seed: string | null; name: string | null; template: string | null; created_at: string | null;
  wall_seconds: number | null; error: string; settings: Record<string, string | null | undefined>;
  gap_eV: number | null; fermi_energy_eV: number | null; seconds: number | null; has_dos: boolean; has_bands: boolean;
  provenance_file: string | null; zip_file: string | null;
  /** It has a spin texture (bands.x lsigma). */
  has_spin?: boolean;
  /** It has phonons (qe_phonons.json); a part of a phonon run in parts; why the next part was not queued. */
  has_phonons?: boolean;
  phonon_part?: { index: number; start_q: number; last_q: number; final: boolean; parts: number } | null;
  phonons_stopped?: string | null;
  /** Its SCF (charge density and SCF output) is still kept: a new run can start from it (from_run). */
  scf_kept?: boolean;
  /** The kept SCF converged (false: pw.x stopped it unconverged at electron_maxstep; null: not known). */
  scf_converged?: boolean | null;
  /** Its last estimated SCF accuracy (Ry), for an SCF that did not converge. */
  scf_accuracy_Ry?: number | null;
  /** Why no SCF is kept (an illustrative run, a run from another run's SCF, expired, did not finish); null when kept
   * or still running. */
  scf_missing?: string | null;
}
/** GET /dft/runs/{job}/spin_texture (format prayoga-qe-spin-texture): sigma along the Cartesian axes of the cell. */
export interface QeSpinMapGrid {
  plane: string; n: number; extent_inv_A: number; centre_frac: number[]; centre_cart_inv_A: number[];
  /** Offsets from the centre (1/Angstrom); point j * n + i is (kx_inv_A[i], ky_inv_A[j]). */
  kx_inv_A: number[]; ky_inv_A: number[];
}
export interface QeSpinTexture {
  format: string; version: number; layout: string;
  /** layout "grid" (a spin map, spin_texture.map): the square kx-ky grid. */
  grid?: QeSpinMapGrid;
  frame: { spin_axes: string; lattice_A: number[][]; reciprocal_inv_A: number[][] };
  x: number[]; ticks: [number, string][]; k_frac: number[][];
  band_index: number[]; bands_total: number; energy_reference: string; energies_eV: number[][];
  fermi_eV: number | null; sx: number[][]; sy: number[][]; sz: number[][]; window_eV: [number, number];
  pairs: { rule: "PT" | "threshold"; pair_tol_meV: number; by_k: [number, number][][]; max_split_meV: number;
    marked_states: number; kramers_at_trim: boolean; symmetry?: { pt: boolean | null; magnetic: boolean; note?: string } };
}
/** POST /dft/compare: the runs' bands (E - E_F, one x axis) and the settings, one row each. */
export interface QeCompare {
  runs: { job_id: string; seed: string | null; name: string | null; fermi_eV: number; x: number[]; ticks: [number, string][];
    lsda: boolean; bands?: number[][]; up?: number[][]; down?: number[][] }[];
  rows: { key: string; label: string; values: string[]; differs: boolean; result: boolean }[];
  same_path: boolean; note: string;
}

export type CellChoice = "primitive" | "conventional" | "as_given";
export interface StructureOptions { cell: CellChoice; scale: number; vacuum: number | null }

/** What the server says about a structure file it read into a recipe (POST /dft/structure/read). */
export interface StructureInfo {
  format: string; filename: string; formula: string; spacegroup: { symbol: string; number: number }; cell: CellChoice;
  atoms: { file: number; primitive: number; conventional: number; used: number };
  abc: number[]; angles: number[]; vacuum_axes: number[]; vacuum_gap: number | null; dimensionality: string;
  path_labels: string[]; kmesh: number[]; missing_pseudos: string[]; warnings: string[]; notes: string[];
  protocol?: RecipeProtocol | null;
}

/** A DFT project's memory (project.settings.dft): the recipe being prepared or last run, the seedname, the last job,
 * and the structure file it was made from (kept when small, so the cell can be chosen again). */
export interface DftMemory {
  seed: string;
  qe?: { recipe: Record<string, any>; template?: string | null; changed?: boolean;
    /** The run whose SCF this recipe's runs start from: its density as it is (mode "reuse", the default: no SCF of
     * their own, only bands / DOS / projections change) or its SCF continued from that density ("continue", P2). */
    from_run?: FromRun | null };
  job?: string;
  structure_file?: { name: string; text: string | null; options: StructureOptions; info: StructureInfo; source?: DbSource };
}

// == structure databases (COD, OPTIMADE providers, the Materials Project) =============================================
export type DbId = "cod" | "optimade" | "mp";
export type DbKind = "formula" | "elements" | "id" | "text";
/** Where a structure came from (an entry of a database). */
export interface DbSource { database: DbId; provider?: string; id: string; url: string; label: string }
export interface DbInfo {
  databases: { id: DbId; name: string; available: boolean; enabled?: boolean; providers?: string[]; key?: "site" | "project" | null;
    about: string }[];
  project_key: { stored: boolean; hint?: string; readable?: boolean; updated_at?: string | null };
}
export interface DbRow {
  id: string; formula: string | null; name: string; spacegroup: string | null; abc: (number | null)[] | null;
  angles: (number | null)[] | null; nsites: number | null; detail: string; temperature_K?: number | null;
  usable: boolean; problem: string | null; url: string | null;
}
export interface DbQuery { database: DbId; provider?: string | null; project_id?: string; kind: DbKind; value: string; only: boolean }
export const dbList = (projectId: string) => get<DbInfo>(`/dft/databases?project_id=${encodeURIComponent(projectId)}`);
export const dbSearch = (q: DbQuery) => post<{ total: number; results: DbRow[]; more?: boolean }>("/dft/databases/search", q);
export const dbFetch = (q: { database: DbId; provider?: string | null; project_id?: string; id: string }) =>
  post<{ filename: string; text: string; source: DbSource }>("/dft/databases/fetch", q);
export const setProjectMpKey = (projectId: string, key: string) => put<DbInfo["project_key"]>(`/dft/projects/${projectId}/mp_key`, { key });
export const removeProjectMpKey = (projectId: string) => del<{ removed: boolean }>(`/dft/projects/${projectId}/mp_key`);
export const STRUCTURE_TEXT_KEPT = 200_000;   // characters of a structure file kept in the project's memory

/** A finished DFT run, as SKFitter's "Import from a DFT project" lists it (GET /dft/runs). */
export interface DftRun {
  project_id: string; project_name: string; job_id: string; code: string; seed: string | null; recipe: string | null;
  template: string | null; formula: string | null; spacegroup: string | null; gap_eV: number | null;
  fermi_energy_eV: number | null; kpoints: number | null; bands: number | null; soc: boolean | null;
  magnetic: boolean | null; has_projection: boolean | null; roles: string[]; created_at: string | null;
}

export const SPIN_MODES = [
  { value: "none", label: "No spin" }, { value: "collinear", label: "Collinear (magnetic)" },
  { value: "noncollinear", label: "Non-collinear" }, { value: "soc", label: "Spin-orbit coupling" },
];
export const SMEARINGS = [
  { value: "mv", label: "Marzari-Vanderbilt (cold)" }, { value: "gaussian", label: "Gaussian" },
  { value: "mp", label: "Methfessel-Paxton" }, { value: "fd", label: "Fermi-Dirac" },
];

export function useQeStatus() {
  return useQuery({ queryKey: ["qe-status"], queryFn: () => get<QeStatus>("/dft"), staleTime: 30_000 });
}
export const qeTemplate = (id: string) => get<{ id: string; recipe: Recipe; yaml: string }>(`/dft/templates/${id}`);
export const qeCheck = (recipe: Recipe, projectId?: string, fromRun?: { job_id: string; mode?: ScfMode } | null,
  queue: QueueChoice = "auto") =>
  post<QeCheck>("/dft/check", { recipe, ...(projectId ? { project_id: projectId } : {}),
    ...(fromRun ? { from_run: fromRun.job_id, scf: fromRun.mode ?? "reuse" } : {}), ...(queue !== "auto" ? { queue } : {}) });
export const qeProtocol = (recipe: Recipe, protocol: ProtocolId, library: string | null) =>
  post<{ recipe: Recipe; yaml: string; notes: string[] }>("/dft/protocol", { recipe, protocol, library });
export const projectPseudos = (projectId: string) => get<UserPseudo[]>(`/dft/projects/${projectId}/pseudos`);
export const qeParse = (text: string, fmt?: "yaml" | "json") =>
  post<{ recipe: Recipe; yaml: string }>("/dft/parse", { text, fmt: fmt ?? null });
export const qeImport = (scf: string, bands: string | null, name = "") =>
  post<{ recipe: Recipe; yaml: string; issues: QeIssue[] }>("/dft/import", { scf, bands, name });
export const qePseudos = (elements: string[], spin: string, library?: string | null, projectId?: string) =>
  get<PseudoTable>(`/dft/pseudos?elements=${encodeURIComponent(elements.join(","))}&spin=${encodeURIComponent(spin)}`
    + (library ? `&library=${encodeURIComponent(library)}` : "") + (projectId ? `&project_id=${encodeURIComponent(projectId)}` : ""));

// -- reading a recipe -------------------------------------------------------------------------------------------
export interface SpeciesRow { label: string; element: string; pseudo: string; count: number }

/** The element symbol of a species label ("Fe1" -> "Fe", "Mn_" -> "Mn"), as prayoga_dft.qe.element_of. */
export const structureRead = (text: string, filename: string, o: StructureOptions, spin = "none", source = "",
  protocol: RecipeProtocol | null = null) =>
  post<{ recipe: Recipe; yaml: string; info: StructureInfo }>("/dft/structure/read",
    { text, filename, cell: o.cell, scale: o.scale, vacuum: o.vacuum, spin, source,
      ...(protocol?.name ? { protocol: protocol.name, library: protocol.library } : {}) });
export const recipeStructureView = (recipe: Recipe) => post<StructureView>("/dft/structure/view", { recipe });
export const dftRuns = () => get<DftRun[]>("/dft/runs");
/** Copies of a run's files in an SKFitter project, as uploaded Quantum ESPRESSO files. */
export const importDftRun = (projectId: string, jobId: string) =>
  post<{ code: string; files: Record<string, string>; seed: string }>("/skfitter/import_dft", { project_id: projectId, job_id: jobId });
/** "Use in SKFitter": a new SKFitter project with copies of the run's files, set up to read them. */
export const runToSkfitter = (jobId: string) => post<Project>(`/dft/runs/${jobId}/to_skfitter`, {});
export const qeRuns = (projectId: string) => get<QeRun[]>(`/dft/projects/${projectId}/runs`);
export const qeDos = (jobId: string) => get<QeDos>(`/dft/runs/${jobId}/dos`);
export const qePhonons = (jobId: string) => get<QePhonons>(`/dft/runs/${jobId}/phonons`);
/** A run's spin texture (bands.x lsigma), the bands within [emin, emax] eV of E_F (band_index keeps pw.x's numbers). */
export const qeSpinTexture = (jobId: string, emin: number, emax: number) =>
  get<QeSpinTexture>(`/dft/runs/${jobId}/spin_texture?emin=${emin}&emax=${emax}`);
export const qeCompare = (jobIds: string[], emin: number, emax: number) =>
  post<QeCompare>("/dft/compare", { job_ids: jobIds, emin, emax });

/** Spin texture (bands.x lsigma) on or off; only spin-orbit / non-collinear runs have one. */
export const SPIN_TEXTURE_SPINS = ["soc", "noncollinear"];
export function withSpinTexture(r: Recipe, on: boolean): Recipe {
  const out = { ...r };
  delete out.spin_texture;
  return on ? { ...out, spin_texture: true } : out;
}

/** The recipe's density of states: on (with the default k-spacing) or off. */
export function withDos(r: Recipe, on: boolean, kspacing?: number): Recipe {
  const { dos: _old, ...rest } = r;
  return on ? { ...rest, dos: { ...(typeof _old === "object" && _old ? _old : {}), ...(kspacing ? { kspacing } : {}) } } : rest;
}

/** The DOS curves to draw (E - E_F): the total and one per element (all orbitals) or per element and orbital;
 * spin-polarised runs give up (positive) and down (negative). */
export function dosCurves(d: QeDos, by: "element" | "orbital" | "defect"): { name: string; y: number[]; spin: "up" | "down" | null }[] {
  const out: { name: string; y: number[]; spin: "up" | "down" | null }[] = [];
  const add = (name: string, src: { dos?: number[]; up?: number[]; down?: number[] }) => {
    if (d.spin) {
      out.push({ name: `${name} ↑`, y: src.up ?? [], spin: "up" });
      out.push({ name: `${name} ↓`, y: (src.down ?? []).map((v) => -v), spin: "down" });
    } else out.push({ name, y: src.dos ?? [], spin: null });
  };
  add("Total", d.total);
  if (by === "defect") (d.groups ?? []).forEach((g) => add(`${g.name[0].toUpperCase()}${g.name.slice(1)} (${g.atoms.length} atom${g.atoms.length > 1 ? "s" : ""})`, g));
  else if (by === "orbital") d.projected.forEach((p) => add(`${p.element} ${p.l}`, p));
  else {
    const els = [...new Set(d.projected.map((p) => p.element))];
    for (const el of els) {
      const parts = d.projected.filter((p) => p.element === el);
      const sum = (k: "dos" | "up" | "down") => d.energies.map((_, i) => parts.reduce((a, p) => a + (p[k]?.[i] ?? 0), 0));
      add(el, d.spin ? { up: sum("up"), down: sum("down") } : { dos: sum("dos") });
    }
  }
  return out;
}

export function elementOf(label: string): string {
  const m = /^([A-Z][a-z]?)/.exec(label ?? "");
  return m ? m[1] : label;
}

/** The species of a recipe (mapping or list form), with how many atoms each has. */
export function speciesRows(r: Recipe): SpeciesRow[] {
  const sp = r?.species;
  const list: { label: string; pseudo?: string }[] = Array.isArray(sp)
    ? sp.map((s: any) => (typeof s === "object" ? { label: String(s.label), pseudo: s.pseudo } : { label: String(s) }))
    : Object.entries(sp ?? {}).map(([label, v]: [string, any]) => ({ label, pseudo: typeof v === "string" ? v : v?.pseudo }));
  const atoms: any[] = r?.structure?.atoms ?? [];
  return list.map((s) => ({
    label: s.label, element: elementOf(s.label), pseudo: s.pseudo ?? "",
    count: atoms.filter((a) => (Array.isArray(a) ? a[0] : a?.species) === s.label).length,
  }));
}

export function uniqueElements(rows: SpeciesRow[]): string[] {
  return [...new Set(rows.map((r) => r.element))];
}

/** A copy of the recipe with one value changed (path of keys; missing objects are made). undefined removes it. */
export function setIn(r: Recipe, path: (string | number)[], value: unknown): Recipe {
  const out = structuredClone(r ?? {});
  let o: any = out;
  for (const k of path.slice(0, -1)) {
    if (o[k] == null || typeof o[k] !== "object") o[k] = {};
    o = o[k];
  }
  const last = path[path.length - 1];
  if (value === undefined) delete o[last];
  else o[last] = value;
  return out;
}

export function getIn(r: Recipe, path: (string | number)[]): any {
  return path.reduce((o: any, k) => (o == null ? undefined : o[k]), r);
}

/** The recipe with species `label` using pseudopotential `file` (either form of the species list). */
export function setPseudo(r: Recipe, label: string, file: string): Recipe {
  if (Array.isArray(r.species)) {
    const out = structuredClone(r);
    out.species = out.species.map((s: any) => (s?.label === label ? { ...s, pseudo: file } : s));
    return out;
  }
  const cur = r.species?.[label];
  return setIn(r, ["species", label], typeof cur === "object" && cur ? { ...cur, pseudo: file } : { pseudo: file });
}

/** Cutoffs for a choice of files: the largest recommended values; ecutrho at least 8 x ecutwfc with PAW /
 * ultrasoft files, 4 x otherwise, in whole Rydbergs (as prayoga_dft.qe_library.cutoffs_for). null when nothing is known. */
export function cutoffsFor(chosen: PseudoOption[]): { ecutwfc: number; ecutrho: number } | null {
  let ew = 0, er = 0, hard = false;
  for (const o of chosen) {
    ew = Math.max(ew, o.ecutwfc || 0);
    er = Math.max(er, o.ecutrho || 0);
    hard ||= ["US", "PAW"].includes((o.pseudo_type || "").toUpperCase());
  }
  if (!ew) return null;
  // whole Rydbergs, rounded up: ecutwfc first, then ecutrho from it (the ratio still holds: 46.65 / 373.2 -> 47 / 376)
  const wfc = Math.ceil(ew - 1e-9);
  return { ecutwfc: wfc, ecutrho: Math.max(Math.ceil(er - 1e-9), (hard ? 8 : 4) * wfc) };
}

/** Number of k-points on the recipe's band path (the counts of all nodes but the last, plus one). */
export function pathPoints(r: Recipe): number {
  const pts: any[] = r?.bands?.path?.points ?? [];
  if (!pts.length) return 0;
  const n = (p: any) => Number(Array.isArray(p) ? p[3] : p?.n ?? 1) || 0;
  return pts.slice(0, -1).reduce((s, p) => s + n(p), 0) + 1;
}

export function pathLabels(r: Recipe): string {
  const pts: any[] = r?.bands?.path?.points ?? [];
  return pts.map((p) => (Array.isArray(p) ? p[4] : p?.label) || "·").map((l) => (l === "G" ? "Γ" : l)).join(" – ");
}

/** Issues by level, errors first. */
export function groupIssues(issues: QeIssue[]): Record<QeIssue["level"], QeIssue[]> {
  const out: Record<QeIssue["level"], QeIssue[]> = { error: [], warning: [], note: [] };
  for (const i of issues) (out[i.level] ?? out.note).push(i);
  return out;
}

// prayoga_dft.qe's run-time model (calibrated in the QE-5 pilot): seconds = TIME_BASE_S + serial_seconds / nprocs^EXP.
// Keep these two in step with TIME_BASE_S and TIME_PARALLEL_EXP in dft/prayoga_dft/qe.py.
export const QE_TIME_BASE_S = 5;
export const QE_TIME_PARALLEL_EXP = 0.5;

/** Seconds of the whole run (SCF, bands, projections) on `nprocs` MPI processes; null without an estimate. */
export function roughSeconds(e: QeEstimate | null, nprocs: number): number | null {
  if (e?.serial_seconds == null) return null;
  return QE_TIME_BASE_S + e.serial_seconds / Math.pow(Math.max(1, nprocs), QE_TIME_PARALLEL_EXP);
}

/** "about 2 min" etc. from the run-time model; only a rough guide (within a factor of about 1.5 in the pilot). */
export function roughTime(e: QeEstimate | null, nprocs: number): string | null {
  const seconds = roughSeconds(e, nprocs);
  if (seconds == null) return null;
  if (seconds < 90) return `about ${Math.round(seconds / 10) * 10} s`;
  if (seconds < 5400) return `about ${Math.round(seconds / 60)} min`;
  return `about ${(seconds / 3600).toFixed(1)} h`;
}

export function fmtEstimate(e: QeEstimate): string {
  const parts = [`${e.atoms} atom${e.atoms === 1 ? "" : "s"}`];
  if (e.plane_waves) parts.push(`~${e.plane_waves.toLocaleString()} plane waves`);
  if (e.kpoints_scf_irr && e.kpoints_scf) parts.push(`${e.kpoints_scf_irr} SCF k-points (${e.kpoints_scf} before symmetry)`);
  else if (e.kpoints_scf) parts.push(`${e.kpoints_scf} SCF k-points (before symmetry)`);
  parts.push(`${e.kpoints_bands} on the path`);
  if (e.bands) parts.push(`${e.bands} ${e.spinor === 2 ? "spinor " : ""}bands`);
  if (e.memory_mb) parts.push(`~${Math.round(e.memory_mb)} MB`);
  return parts.join(" · ");
}

// == the atoms of a recipe (the Structure tab's table) ==================================================================
export interface AtomRow { label: string; x: number; y: number; z: number }

/** The recipe's atoms as rows ([species, x, y, z] or {species, position}). */
export function atomRows(r: Recipe): AtomRow[] {
  return (r.structure?.atoms ?? []).map((a: any) => {
    const [label, x, y, z] = Array.isArray(a) ? a : [a.species, ...(a.position ?? [])];
    return { label: String(label), x: Number(x), y: Number(y), z: Number(z) };
  });
}

/** The recipe with these atoms. A new element gets a species of its own (its pseudopotential is then chosen in the
 * table); a species left without atoms is removed. */
export function withAtoms(r: Recipe, rows: AtomRow[]): Recipe {
  const species: Record<string, any> = { ...(r.species ?? {}) };
  for (const row of rows) if (!(row.label in species)) species[row.label] = { pseudo: null };
  const used = new Set(rows.map((row) => row.label));
  for (const label of Object.keys(species)) if (!used.has(label)) delete species[label];
  return { ...r, species, structure: { ...(r.structure ?? {}), atoms: rows.map((row) => [row.label, row.x, row.y, row.z]) } };
}
// == physics tools (G-3): moments, magnetic orders, supercell, DFT+U, the band path ===================================
export interface SiteMoment { m: number; theta: number | null; phi: number | null }
export interface MagneticOrder { name: string; kind: "FM" | "AFM" | "FiM"; signs: number[]; moments: number[]; spacegroup: string }
export interface HubbardRow { species: string; element: string; manifold: string; u: number | null; suggested: number | null; source: string }
export interface KpointChoices {
  points: { label: string; k: number[]; in_plane: boolean }[];
  standard: any[]; reciprocal: number[][]; dimensionality: string;
}
export const HUBBARD_PROJECTORS = ["ortho-atomic", "atomic", "norm-atomic"];

export const editMoments = (recipe: Recipe, moments: (number | SiteMoment | null)[]) =>
  post<{ recipe: Recipe; notes: string[]; moments: SiteMoment[] }>("/dft/edit/moments", { recipe, moments });
export const editOrders = (recipe: Recipe, elements: string[], magnitude: number) =>
  post<{ sites: number[]; orders: MagneticOrder[]; notes: string[] }>("/dft/edit/orders", { recipe, elements, magnitude });
export const editSupercell = (recipe: Recipe, matrix: number[] | number[][]) =>
  post<{ recipe: Recipe; notes: string[] }>("/dft/edit/supercell", { recipe, matrix });
export const editHubbard = (recipe: Recipe) => post<{ species: HubbardRow[] }>("/dft/edit/hubbard", { recipe });
export const editKpoints = (recipe: Recipe) => post<KpointChoices>("/dft/edit/kpoints", { recipe });
/** DFT+U+V: a V rule - a manifold pair and a shell (1 = nearest) or a cutoff (Angstrom); pw.x's V lines come from it. */
export interface HubbardV { pair: [string, string]; shell?: number; cutoff?: number; value: number }
export interface HubbardVRow { pairs: number; distances: number[]; error: string | null }
export const editHubbardV = (recipe: Recipe) =>
  post<{ rules: HubbardVRow[]; issues: { level: string; where: string; message: string }[] }>("/dft/edit/hubbard_v", { recipe });

/** The starting magnetisation of each atom (from its species). */
export function siteMoments(r: Recipe): SiteMoment[] {
  const sp = r.species ?? {};
  const get = (label: string) => (Array.isArray(sp) ? sp.find((s: any) => s?.label === label) : sp[label]) ?? {};
  return atomRows(r).map((a) => {
    const s = get(a.label);
    return { m: Number(s.starting_magnetization ?? 0) || 0, theta: s.angle1 ?? null, phi: s.angle2 ?? null };
  });
}

/** The recipe with these DFT+U values (species-manifold -> U; empty or 0 leaves a species out); the V rules and the
 * source of the values are kept (``v`` replaces the rules when given). No U and no V: no hubbard section. */
export function withHubbard(r: Recipe, projector: string, u: Record<string, number | null>, v?: HubbardV[]): Recipe {
  const kept = Object.fromEntries(Object.entries(u).filter(([, x]) => x != null && x > 0)) as Record<string, number>;
  const rules = v ?? (r.hubbard?.v as HubbardV[] | undefined) ?? [];
  const out = { ...r };
  if (Object.keys(kept).length || rules.length) {
    out.hubbard = { projector, u: kept, ...(rules.length ? { v: rules } : {}),
      ...(r.hubbard?.source ? { source: r.hubbard.source } : {}) };
  } else delete out.hubbard;
  return out;
}

export interface PathRow { label: string; k: number[]; n: number }
/** The band path's nodes (crystal_b); [] for another unit. */
export function pathRows(r: Recipe): PathRow[] {
  const p = r?.bands?.path;
  if (!p || (p.units ?? "crystal_b") !== "crystal_b") return [];
  return (p.points ?? []).map((x: any) => Array.isArray(x)
    ? { k: [Number(x[0]), Number(x[1]), Number(x[2])], n: Number(x[3] ?? 1), label: String(x[4] ?? "") }
    : { k: (x.k ?? [0, 0, 0]).map(Number), n: Number(x.n ?? 1), label: String(x.label ?? "") });
}
export const withPath = (r: Recipe, rows: PathRow[]): Recipe => ({
  ...r, bands: { ...(r.bands ?? {}), path: { units: "crystal_b", points: rows.map((x) => [...x.k, x.n, x.label]) } },
});

/** A run whose kept SCF a new run starts from (see DftMemory.qe.from_run). */
export interface FromRun {
  job_id: string; seed: string | null; converged?: boolean | null; accuracy_Ry?: number | null;
  mode?: ScfMode;
}
/** A run from an earlier SCF: "reuse" its density (no SCF, the default) or "continue" its SCF from that density. */
export type ScfMode = "reuse" | "continue";
/** The job parameters for a run from an earlier SCF (the server's from_run / scf). */
export const fromRunParams = (f: FromRun) => (f.mode === "continue" ? { from_run: f.job_id, scf: "continue" as const } : { from_run: f.job_id });

/** The seedname suggested for a run that continues an earlier run's SCF: "<seed>_scf2", "_scf3", ... (as nextBandsSeed). */
export function nextScfSeed(seed: string | null | undefined, taken: (string | null | undefined)[]): string {
  const base = (seed || "run").replace(/_(scf|bands)\d+$/, "").slice(0, 52);
  const used = new Set(taken.filter(Boolean));
  for (let n = 2; ; n++) if (!used.has(`${base}_scf${n}`)) return `${base}_scf${n}`;
}

/** The seedname suggested for a run from an earlier run's SCF: "<seed>_bands2", "_bands3", ... - the first not used
 * by a run of the project (a "_bandsN" ending of the earlier seed is replaced, not stacked); at most 60 characters. */
export function nextBandsSeed(seed: string | null | undefined, taken: (string | null | undefined)[]): string {
  const base = (seed || "run").replace(/_bands\d+$/, "").slice(0, 50);
  const used = new Set(taken.filter(Boolean));
  for (let n = 2; ; n++) if (!used.has(`${base}_bands${n}`)) return `${base}_bands${n}`;
}

/** A list of k-points read from a text file, as band-path nodes (crystal coordinates, fractions of the reciprocal
 * lattice vectors). Takes:
 * - plain lines "k1 k2 k3", optionally followed by a weight or a points-to-the-next count and a label
 *   ("0 0.25 0.5 K1", "0 0 0 1 G", "0.5,0,0,X" - commas, tabs, "!" or "#" before a label all work);
 * - Quantum ESPRESSO's K_POINTS card in crystal or crystal_b units (the count line after it is skipped);
 * - recipe rows "- [k1, k2, k3, n, label]" (YAML) or a JSON list of such rows.
 * A plain list (or a K_POINTS crystal card, whose 4th number is a weight) becomes one node per point with n = 1: pw.x
 * then computes exactly those points, as for an off-path grid. A crystal_b card keeps its counts. Lines starting
 * with # or ! are comments; tpiba / cartesian cards are refused (their units need the lattice). */
export function parseKpointList(text: string): { rows: PathRow[]; kept_counts: boolean; skipped: number } {
  const lines = text.replace(/\r/g, "").split("\n");
  let mode: "plain" | "crystal" | "crystal_b" = "plain";
  let skipCount = false;
  const rows: PathRow[] = [];
  let skipped = 0;
  for (const raw of lines) {
    const line = raw.trim();
    if (!line || /^[#!]/.test(line)) continue;
    const card = line.match(/^K_POINTS\s*[({]?\s*([a-z_]+)?/i);
    if (card) {
      const u = (card[1] ?? "tpiba").toLowerCase();
      if (u === "crystal" || u === "crystal_b") { mode = u; skipCount = true; continue; }
      throw new Error(`K_POINTS ${u}: only crystal or crystal_b coordinates can be read (fractions of the reciprocal vectors)`);
    }
    if (/^(&|ATOMIC_|CELL_|\/)/i.test(line)) { if (mode !== "plain") break; continue; }
    const [body, comment] = line.split(/\s*[!#]\s*/, 2);
    const parts = body.replace(/[[\],;]/g, " ").replace(/^-\s+/, "").replace(/["']/g, " ").trim().split(/\s+/).filter(Boolean);
    if (skipCount && parts.length === 1 && /^\d+$/.test(parts[0])) { skipCount = false; continue; }
    skipCount = false;
    const nums: number[] = [];
    let label = "";
    for (const p of parts) {
      if (label === "" && /^[-+]?(\d+\.?\d*|\.\d+)([eEdD][-+]?\d+)?$/.test(p)) nums.push(Number(p.replace(/[dD]/, "e")));
      else label = label ? `${label} ${p}` : p;
    }
    if (nums.length < 3 || nums.slice(0, 3).some((v) => !Number.isFinite(v))) { skipped += 1; continue; }
    label = label || (comment ?? "").trim();
    const n = mode === "crystal_b" && nums.length >= 4 ? Math.max(1, Math.round(nums[3])) : 1;
    rows.push({ k: nums.slice(0, 3), n, label: label || `P${rows.length + 1}` });
  }
  if (!rows.length) throw new Error("no k-points found: one point per line, \"k1 k2 k3 [label]\" in crystal coordinates");
  if (rows.length > 2000) throw new Error(`${rows.length} k-points: at most 2000 in one bands run`);
  rows[rows.length - 1] = { ...rows[rows.length - 1], n: 1 };
  return { rows, kept_counts: mode === "crystal_b", skipped };
}

/** Shares ``total`` k-points over the segments by their length (a segment ending a branch - n = 1 - stays a jump). */
export function spreadPoints(rows: PathRow[], reciprocal: number[][], total: number): PathRow[] {
  const cart = (k: number[]) => [0, 1, 2].map((j) => k[0] * reciprocal[0][j] + k[1] * reciprocal[1][j] + k[2] * reciprocal[2][j]);
  const len = rows.map((r, i) => (i < rows.length - 1 && r.n !== 1
    ? Math.hypot(...cart(rows[i + 1].k).map((v, j) => v - cart(r.k)[j])) : 0));
  const sum = len.reduce((a, b) => a + b, 0) || 1;
  return rows.map((r, i) => (i === rows.length - 1 ? { ...r, n: 1 } : r.n === 1 ? r
    : { ...r, n: Math.max(2, Math.round((total * len[i]) / sum)) }));
}

// == defects (D-1) =======================================================================================================
export interface SiteClass {
  id: string; species: string; element: string; wyckoff: string; count: number; atoms: number[]; representative: number;
  frac: number[]; neighbours: { distance_A: number | null; species: Record<string, number> };
}
export interface Interstitial {
  id: string; frac: number[]; radius_A: number; count: number; neighbours: Record<string, number>; kind: string; saddle: boolean;
}
export interface SupercellOption {
  matrix: number[][]; cells: number; atoms: number; image_distance_A: number; lengths_A: number[]; diagonal: boolean;
  label: string; recommended: boolean; over_limit: boolean;
}
export interface DefectSites {
  sites: { spacegroup: string; number: number; classes: SiteClass[]; atoms: number; dimensionality: string };
  interstitials: Interstitial[];
  supercells: { recommended: SupercellOption; options: SupercellOption[]; host_atoms: number; host_image_distance_A: number;
    dimensionality: string; min_distance_A: number; max_atoms: number };
}
export type DefectKind = "vacancy" | "substitution" | "antisite" | "interstitial";
export interface DefectOp { kind: DefectKind; site?: number; atom?: number; element?: string; position?: number[] }
export interface DefectInfo {
  label: string; host: string; host_atoms: number; supercell: number[][]; cells: number; image_distance_A: number;
  operations: (DefectOp & { label: string; host_element: string | null; host_site?: number })[];
  center: number[] | null; atoms: number[]; vacancies: number[][]; atoms_total: number;
  shells?: number[][]; reference?: boolean; host_recipe?: Recipe;
  spin?: { on: "shell" | "defect"; start: number; moment: number | null; atoms: number[]; species: Record<string, string> };
  distortion?: { amplitude_A: number; seed: number; atoms: number[] };
  charge?: number;
}
/** Spins on a defect (D-2): collinear, a starting moment on its atoms and / or nearest neighbours; moment: the total fixed. */
export interface SpinSettings { on?: "shell" | "defect"; start?: number; moment?: number }
/** Symmetry breaking (D-2, with the relaxation): random displacements of the defect and its nearest neighbours. */
export interface DistortSettings { amplitude?: number; seed?: number }
/** relax.cell: a variable-cell relaxation (pw.x vc-relax); true = every default. */
export interface RelaxCellSettings { cell_dofree?: string; press?: number; press_conv_thr?: number; cell_factor?: number }
export interface RelaxSettings {
  forc_conv_thr?: number; etot_conv_thr?: number; nstep?: number; fixed?: number[]; free_radius?: number; center?: number[];
  cell?: RelaxCellSettings | true;
}

export const defectSites = (recipe: Recipe, minDistance: number) =>
  post<DefectSites>("/dft/defects/sites", { recipe, min_distance: minDistance });
export const defectBuild = (recipe: Recipe, matrix: number[][], operations: DefectOp[], relax: RelaxSettings | null, projectId?: string,
  more?: { spin?: SpinSettings | null; distort?: DistortSettings | null; charge?: number }) =>
  post<{ recipe: Recipe; notes: string[]; defect: DefectInfo }>("/dft/defects/build",
    { recipe, matrix, operations, relax, ...(projectId ? { project_id: projectId } : {}),
      ...(more?.spin ? { spin: more.spin } : {}), ...(more?.distort ? { distort: more.distort } : {}),
      ...(more?.charge ? { charge: more.charge } : {}) });
/** The host reference of a defect supercell (D-2): the perfect supercell with the defect run's settings. */
export const defectReference = (defectRecipe: Recipe, projectId?: string) =>
  post<{ recipe: Recipe; notes: string[]; defect: DefectInfo }>("/dft/defects/reference",
    { recipe: defectRecipe, ...(projectId ? { project_id: projectId } : {}) });

// == defect levels (D-2) =================================================================================================
export interface DefectLevel {
  band: number; channel: "all" | "up" | "down"; energy_eV: number; mean_eV: number; min_rel_eV: number; max_rel_eV: number;
  width_eV: number; occupation: number | null; electrons: number | null; localisation: number; localisation_2: number;
  participation: number; projected: number; where: "gap" | "valence band" | "conduction band"; to_cbm_eV: number;
  character: { element: string; l: string; share: number }[]; atoms: { atom: number; element: string; share: number }[];
  /** vacancies: the band's weight on the shell's element(s) that sits on the shell / the shell's share of those atoms */
  enrichment?: number;
  /** how the level was found: localised on the defect's region, and / or wholly inside the host reference's gap */
  criteria?: ("localised" | "host gap")[];
}
export interface DefectStateRow {
  band: number; energy_eV: number; min_rel_eV: number; max_rel_eV: number; occupation: number | null; localisation: number | null;
  localised: boolean; enrichment?: number; in_host_gap?: boolean;
}
export interface DefectLevels {
  label: string | null; edges_from: string; shift_eV: number; vbm_eV: number; cbm_eV: number; gap_eV: number;
  fermi: { fermi?: number; fermi_up?: number; fermi_down?: number }; levels: DefectLevel[]; in_gap: number;
  states: Record<string, DefectStateRow[]>; spin: boolean;
  /** the highest occupied and lowest empty state of the cell, whatever their character (energies from the host's VBM) */
  frontier?: { homo_eV?: number | null; lumo_eV?: number | null; gap_eV?: number;
    homo?: { band: number; channel: string }; lumo?: { band: number; channel: string };
    /** bands neither filled nor empty (the Fermi level in them): the cell has no gap (no_gap, gap_eV 0) */
    partly_filled?: { band: number; channel: string; occupation: number }[]; no_gap?: boolean;
    /** bands below (above) E_F along the band path that the smearing leaves partly occupied: counted filled (empty) */
    smeared?: { band: number; channel: string; occupation: number; side: "below" | "above" }[] };
  moments: { total?: number; absolute?: number; region?: number | null; region_2?: number | null;
    region_spheres?: number | null; per_atom_sum?: number; method?: "lowdin" | "band path" | "spheres";
    sites?: { atom: number; element: string; moment: number; sphere?: number; where: string }[] };
  region: { defect: number[]; shell1: number[]; shell2: number[] } | null; warnings: string[]; notes: string[];
  host_job: string | null; host_candidates: { job_id: string; name: string | null; created_at: string | null }[];
  alignment?: { method: string; per_element_eV: Record<string, number>; edge_check_eV: { vbm_eV?: number; cbm_eV?: number } };
}
// == formation energies and charge states (D-3) ==========================================================================
export const defectCharge = (recipe: Recipe, charge: number, projectId?: string) =>
  post<{ recipe: Recipe; notes: string[]; defect: DefectInfo }>("/dft/defects/charge",
    { recipe, charge, ...(projectId ? { project_id: projectId } : {}) });
export const defectElement = (recipe: Recipe, element: string, projectId?: string) =>
  post<{ recipe: Recipe; notes: string[] }>("/dft/defects/element", { recipe, element, ...(projectId ? { project_id: projectId } : {}) });
export interface FormationRun { job_id: string; name: string | null; created_at: string | null; atoms: number; q?: number }
export interface FormationSetup {
  label: string; host: string; supercell: number[][]; charges: FormationRun[]; hosts: FormationRun[];
  elements: Record<string, FormationRun[]>; needed: string[]; host_composition: Record<string, number>; impurities: string[];
  dimensionality: string;
}
export interface FormationCorrection {
  e_pc_eV: number; alignment_V: number; e_corr_eV: number; sampled: number; alignment_spread_V?: number; sample_radius_A?: number;
  profile?: { distance_A: number; dft_V: number; model_V: number; sampled: boolean }[];
}
export interface FormationCharge {
  q: number; label: string | null; job_id: string; name: string | null; added: Record<string, number>; e_defect_eV: number;
  e_host_eV: number; chemical_eV: number; q_vbm_eV: number; correction: FormationCorrection; formation_at_vbm_eV: number;
  formation_at_cbm_eV: number;
}
export interface FormationResult {
  label: string; charges: FormationCharge[]; segments: { q: number; from_eV: number; to_eV: number }[];
  transition_levels: { from_q: number; to_q: number; energy_eV: number; below_cbm_eV: number; label: string }[];
  all_pairs: { from_q: number; to_q: number; energy_eV: number; in_gap: boolean }[]; gap_eV: number; vbm_eV: number;
  mu: Record<string, number>; epsilon: number | null; dimensionality: string; warnings: string[]; host_job: string;
  chemical_potentials: Record<string, { mu: number; delta: number | null; ref: number | null; from: string }>;
  formation_enthalpy_eV: number | null; references: { element: string; job_id: string; name: string; energy_per_atom_eV: number }[];
  host_cell: Record<string, number>; rich: string | null;
}
export interface FormationBody {
  job_ids: string[]; host_job?: string | null; references: Record<string, string>; epsilon?: number | null; rich?: string | null;
  delta: Record<string, number>;
}
export const formationSetup = (jobId: string) => get<FormationSetup>(`/dft/runs/${jobId}/formation_setup`);
export const defectFormation = (body: FormationBody) => post<FormationResult>("/dft/defects/formation", body);
/** E_f of a charge state at a Fermi level (eV from the valence top). */
export const formationAt = (c: FormationCharge, ef: number) => c.formation_at_vbm_eV + c.q * ef;

export const qeDefectLevels = (jobId: string, host?: string | null) =>
  get<DefectLevels>(`/dft/runs/${jobId}/defect_levels${host ? `?host=${encodeURIComponent(host)}` : ""}`);

/** The label of a defect operation, as the builder names it: V_Si, C_B, As_Ga, Si_i. */
export function opLabel(op: DefectOp, hostElement?: string | null): string {
  if (op.kind === "vacancy") return `V_${hostElement ?? "?"}`;
  if (op.kind === "interstitial") return `${op.element ?? "?"}_i`;
  return `${op.element ?? "?"}_${hostElement ?? "?"}`;
}

/** The recipe with its relaxation set (null: none), keeping the other fields. */
export function withRelax(r: Recipe, relax: RelaxSettings | null): Recipe {
  const out = { ...r };
  if (relax == null) delete out.relax;
  else out.relax = Object.keys(relax).length ? relax : true;
  return out;
}
export const relaxOf = (r: Recipe): RelaxSettings | null =>
  r.relax == null || r.relax === false ? null : r.relax === true ? {} : (r.relax as RelaxSettings);

// == the Relaxation tab (P1, 20 Dec 2026): relax / vc-relax from the form ===========================================
/** prayoga_dft.qe's defaults (DEFAULTS["relax"], CELL_DEFAULTS): shown in the form, not written unless changed. */
export const RELAX_DEFAULTS = { forc_conv_thr: 1e-3, etot_conv_thr: 1e-4, nstep: 50 };
export const CELL_DEFAULTS = { cell_dofree: "all", press: 0, press_conv_thr: 0.5, cell_factor: 2 };
/** pw.x's cell_dofree choices (prayoga_dft.qe.CELL_DOFREE), with what each lets move. */
export const CELL_DOFREE: { value: string; label: string }[] = [
  { value: "all", label: "all - every cell parameter (3D crystals)" },
  { value: "ibrav", label: "ibrav - keeps the lattice type (ibrav ≠ 0)" },
  { value: "shape", label: "shape - the shape, the volume kept" },
  { value: "volume", label: "volume - the volume, the shape kept (cubic scaling)" },
  { value: "2Dxy", label: "2Dxy - in plane only (layers, slabs: the vacuum kept)" },
  { value: "2Dshape", label: "2Dshape - in-plane shape, the area kept" },
  { value: "x", label: "x - only the x component of a1" }, { value: "y", label: "y - only the y component of a2" },
  { value: "z", label: "z - only the z component of a3" },
  { value: "xy", label: "xy - x of a1 and y of a2" }, { value: "xz", label: "xz - x of a1 and z of a3" },
  { value: "yz", label: "yz - y of a2 and z of a3" }, { value: "xyz", label: "xyz - x, y and z (no shear)" },
  { value: "a", label: "a - the length of a1" }, { value: "b", label: "b - the length of a2" }, { value: "c", label: "c - the length of a3" },
  { value: "fixa", label: "fixa - all but a1" }, { value: "fixb", label: "fixb - all but a2" }, { value: "fixc", label: "fixc - all but a3" },
  { value: "epitaxial_ab", label: "epitaxial_ab - a1, a2 fixed (strained film)" },
  { value: "epitaxial_ac", label: "epitaxial_ac - a1, a3 fixed" }, { value: "epitaxial_bc", label: "epitaxial_bc - a2, a3 fixed" },
];
export type RelaxMode = "off" | "relax" | "vc-relax";
export const relaxModeOf = (r: Recipe): RelaxMode => {
  const rel = relaxOf(r);
  return rel == null ? "off" : rel.cell ? "vc-relax" : "relax";
};
/** The recipe relaxing the atoms (relax), the atoms and the cell (vc-relax), or nothing; the other settings kept. */
export function withRelaxMode(r: Recipe, mode: RelaxMode): Recipe {
  if (mode === "off") return withRelax(r, null);
  const rel: RelaxSettings = { ...(relaxOf(r) ?? {}) };
  if (mode === "relax") delete rel.cell;
  else if (!rel.cell) rel.cell = true;
  return withRelax(r, rel);
}
/** The relaxation with `patch` applied (undefined removes a field; a cell left with no field is `true`). */
export function withRelaxFields(r: Recipe, patch: Partial<Omit<RelaxSettings, "cell">>, cell?: Partial<RelaxCellSettings>): Recipe {
  const rel: RelaxSettings = { ...(relaxOf(r) ?? {}), ...patch };
  for (const k of Object.keys(rel) as (keyof RelaxSettings)[]) if (rel[k] === undefined) delete rel[k];
  if (cell && rel.cell) {
    const c: RelaxCellSettings = { ...(rel.cell === true ? {} : rel.cell), ...cell };
    for (const k of Object.keys(c) as (keyof RelaxCellSettings)[]) if (c[k] === undefined) delete c[k];
    rel.cell = Object.keys(c).length ? c : true;
  }
  return withRelax(r, rel);
}
export const relaxCellOf = (r: Recipe): RelaxCellSettings | null => {
  const c = relaxOf(r)?.cell;
  return c ? (c === true ? {} : c) : null;
};
/** tstress / tprnfor: pw.x's &CONTROL switches, kept in extra.control (false: the line removed). */
export const controlFlag = (r: Recipe, key: "tstress" | "tprnfor"): boolean => !!getIn(r, ["extra", "control", key]);
export function withControlFlag(r: Recipe, key: "tstress" | "tprnfor", on: boolean): Recipe {
  let out = setIn(r, ["extra", "control", key], on ? true : undefined);
  if (!on && out.extra?.control && !Object.keys(out.extra.control).length) {
    out = setIn(out, ["extra", "control"], undefined);
    if (out.extra && !Object.keys(out.extra).length) out = setIn(out, ["extra"], undefined);
  }
  return out;
}
/** Presets for the relaxation. "phonon": what phonons (DFPT or finite displacements) want - near-zero forces and a
 * tight SCF; conv_thr is only tightened (a tighter value already there stays). */
export const RELAX_PRESETS = {
  standard: { label: "Standard", forc_conv_thr: 1e-3, etot_conv_thr: 1e-4, conv_thr: 1e-8, press_conv_thr: 0.5,
    about: "forces below 1e-3 Ry/bohr (~0.026 eV/Å), energy 1e-4 Ry, SCF 1e-8 Ry per atom; the pressure within 0.5 kbar" },
  phonon: { label: "Phonon-grade", forc_conv_thr: 1e-5, etot_conv_thr: 1e-6, conv_thr: 1e-12, press_conv_thr: 0.1,
    about: "forces below 1e-5 Ry/bohr, energy 1e-6 Ry, SCF 1e-12 Ry (written to pw.x as given), the pressure within 0.1 kbar: " +
      "phonons need the structure at its minimum, or soft and imaginary modes appear" },
} as const;
export type RelaxPreset = keyof typeof RELAX_PRESETS;
export function withRelaxPreset(r: Recipe, preset: RelaxPreset): Recipe {
  const p = RELAX_PRESETS[preset];
  const nat = Math.max(1, (r.structure?.atoms ?? []).length);
  let out = withRelaxFields(r.relax ? r : withRelaxMode(r, "relax"), { forc_conv_thr: p.forc_conv_thr, etot_conv_thr: p.etot_conv_thr },
    { press_conv_thr: p.press_conv_thr });
  const want = preset === "standard" ? p.conv_thr * nat : p.conv_thr;
  const now = Number(getIn(out, ["electrons", "conv_thr"]));
  if (!(now > 0) || now > want) out = setIn(out, ["electrons", "conv_thr"], want);
  return out;
}
/** A preset's SCF part only (conv_thr, only ever tightened), for a continued SCF: no relaxation turned on. */
export function withScfPreset(r: Recipe, preset: RelaxPreset): Recipe {
  const p = RELAX_PRESETS[preset];
  const nat = Math.max(1, (r.structure?.atoms ?? []).length);
  const want = preset === "standard" ? p.conv_thr * nat : p.conv_thr;
  const now = Number(getIn(r, ["electrons", "conv_thr"]));
  return !(now > 0) || now > want ? setIn(r, ["electrons", "conv_thr"], want) : r;
}
/** A run's relaxed recipe for the next run: the relaxed structure; `relax` = the settings to relax again with (or none). */
export function fromRelaxed(relaxed: Recipe, relax?: RelaxSettings | true | null): Recipe {
  const out: Recipe = structuredClone(relaxed);
  delete out.relax;
  if (relax) out.relax = structuredClone(relax);
  return out;
}


// == surfaces and adsorbates (D-4) =======================================================================================
export interface Termination {
  index: number; shift: number; top: string; bottom: string; symmetric: boolean; stoichiometric: boolean;
  polar: boolean | null; dipole_e_per_A: number | null; atoms: number; layers: number; formula: string; thickness_A: number;
}
export interface SurfaceOptions {
  miller: number[]; miller_primitive: number[]; area_A2: number; in_plane: { a_A: number; b_A: number; gamma_deg: number };
  planes_per_unit: number; unit_height_A: number; terminations: Termination[]; units: number; bulk: string;
  symmetric_requested: boolean;
}
export interface Adsorbate { species: string; site?: string | null; kind: string; height_A: number; atoms: number[]; xy_A: number[] }
export interface SurfaceInfo {
  kind: "slab" | "bulk" | "adsorbate" | "molecule"; label: string; host: string; miller?: number[]; termination?: number;
  symmetric?: boolean; stoichiometric?: boolean; polar?: boolean | null; top?: string; bottom?: string; supercell?: number[][];
  cells?: number; layers?: number; layer_z_A?: number[]; layer_atoms?: number[][]; top_layer?: number[]; fixed_layers?: number[];
  fix?: "bottom" | "middle" | "none"; area_A2?: number; vacuum_A?: number; thickness_A?: number; slab_z?: number[];
  dipole?: { emaxpos: number; eopreg: number } | null; atoms_total?: number; adsorbates?: Adsorbate[]; coverage_ML?: number;
  adsorbate_label?: string; reference?: boolean; species?: string; host_recipe?: Recipe; slab_atoms?: number;
}
export interface AdsorptionSite {
  id: string; kind: "ontop" | "bridge" | "fcc" | "hcp" | "hollow"; frac: number[]; xy_A: number[]; height_A: number;
  coordination: number; neighbours: number[]; nearest_A: number; below_layer: number | null; surface_element: string;
}
export interface AdsorbateIn { species: string; site?: string; position?: number[]; height?: number }
export interface SlabSettings {
  miller: number[]; layers: number; vacuum: number; termination: number; symmetric: boolean; supercell: number[][];
  fix: "bottom" | "middle" | "none"; fixed_layers?: number | null; relax: RelaxSettings | null; dipole?: boolean | null;
}
type Built = { recipe: Recipe; notes: string[]; surface: SurfaceInfo };
const pid = (projectId?: string) => (projectId ? { project_id: projectId } : {});
export const surfaceOptions = (recipe: Recipe, miller: number[], layers: number, symmetric: boolean) =>
  post<SurfaceOptions>("/dft/surfaces/options", { recipe, miller, layers, symmetric });
export const surfaceBuild = (recipe: Recipe, s: SlabSettings, projectId?: string) =>
  post<Built>("/dft/surfaces/build", { recipe, ...s, ...pid(projectId) });
export const surfaceSites = (recipe: Recipe) => post<{ sites: AdsorptionSite[]; top_layer: number[]; top_z_A: number;
  area_A2: number; top_atoms: number }>("/dft/surfaces/sites", { recipe });
export const surfaceAdsorbate = (recipe: Recipe, adsorbates: AdsorbateIn[], relax: RelaxSettings | null, projectId?: string) =>
  post<Built>("/dft/surfaces/adsorbate", { recipe, adsorbates, relax: relax ?? {}, ...pid(projectId) });
export const surfaceReference = (recipe: Recipe, kind: "bulk" | "clean" | "molecule", species?: string, projectId?: string) =>
  post<{ recipe: Recipe; notes: string[]; surface: SurfaceInfo | null }>("/dft/surfaces/reference",
    { recipe, kind, ...(species ? { species } : {}), ...pid(projectId) });
export const MOLECULES = ["CO", "NO", "OH", "CN", "NH3", "CH3", "H2O"];

export interface WorkFunction {
  profile: { z_A: number[]; v_eV: number[]; c_A: number; points: number };
  work_function: {
    fermi_eV: number; vacuum_top_eV: number; vacuum_bottom_eV: number; work_function_eV: number; work_function_top_eV: number;
    work_function_bottom_eV: number; step_eV: number; dipole_correction: boolean; warnings: string[];
    plateaus: { top: { level_eV: number; spread_eV: number; from_A: number; to_A: number }; bottom: { level_eV: number; spread_eV: number; from_A: number; to_A: number } };
  };
  slab_z: number[]; kind: string;
  surface: Partial<SurfaceInfo>;
}
export const qeWorkFunction = (jobId: string) => get<WorkFunction>(`/dft/runs/${jobId}/work_function`);
export interface SurfaceRun { job_id: string; name: string | null; created_at: string | null; atoms: number; layers?: number;
  reference?: boolean; adsorbates?: string[]; label?: string }
export interface SurfaceSetup {
  bulk: SurfaceRun[]; clean: SurfaceRun[]; adsorbate: SurfaceRun[]; molecules: Record<string, SurfaceRun[]>;
  elements: Record<string, SurfaceRun[]>; kind: string; needed: string[];
}
export const surfaceSetup = (jobId: string) => get<SurfaceSetup>(`/dft/runs/${jobId}/surface_setup`);
export interface SurfaceEnergy {
  bulk_units: number; area_A2: number; unrelaxed_eV_A2: number; unrelaxed_J_m2: number; relaxation_eV: number;
  relaxed_eV_A2: number; relaxed_J_m2: number; faces: string; slab_job: string; bulk_job: string; label: string; host: string;
  warnings: string[];
}
export const surfaceEnergy = (slabJob: string, bulkJob?: string | null) =>
  post<SurfaceEnergy>("/dft/surfaces/energy", { slab_job: slabJob, ...(bulkJob ? { bulk_job: bulkJob } : {}) });
export interface AdsorptionResult {
  adsorption_eV: number; adsorbates: number; references: Record<string, number>; total_eV: number;
  work_function_change_eV?: number; job_id: string; clean_job: string; label: string; coverage_ML: number; sites: string[];
  reference_runs: { species: string; job_id: string; name: string | null; energy_eV: number }[]; warnings: string[];
}
export const adsorptionEnergy = (jobId: string, cleanJob?: string | null, references: Record<string, string> = {}) =>
  post<AdsorptionResult>("/dft/surfaces/adsorption", { job_id: jobId, ...(cleanJob ? { clean_job: cleanJob } : {}), references });
