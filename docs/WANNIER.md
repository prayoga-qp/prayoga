# Wannier functions (sub-module of Tight Binding): the engine

`wannier/prayoga_wannier` builds Wannier-function tight-binding models from DFT with Wannier90. It is the engine of
the Wannier sub-module of **Tight Binding** (design: `Claude outputs/wannier-design/wannier_module_design.tex`; the
toolchain check W0: `tools/wannier_w0`). Phase W1: the engine and its command line; W2: the server jobs and routes;
W3a: the web steps and the links from DFT, NEGF Transport and Properties; W3b: the illustrative projects, help,
teaching notes and the views of the results (all below). The models are the common `prayoga_tb.TBModel` (kind `wannier`, file `<seed>_model.json`), so
NEGF Transport and Properties use them as they use Slater-Koster fits.

## Routes

| Route | Input | What runs | Function |
| --- | --- | --- | --- |
| A | a Quantum ESPRESSO recipe (`source.qe_recipe`, as the DFT module runs it) | scf, bands, projections (the DFT module's runner, scratch kept) → nscf on the full mesh (no symmetry, all bands converged tightly) → `wannier90.x -pp` → `pw2wannier90.x` → `wannier90.x` | `run(recipe, workdir, library=...)` |
| B | the user's `.win`, `.amn`, `.mmn`, `.eig` (gzipped or not) | headers checked against the `.win`, then `wannier90.x` | `run_files(win, {"amn", "mmn", "eig"}, workdir, efermi=...)` |
| C | a finished `_hr.dat` (+ `.wout` or `.win` + `_centres.xyz`, `_wsvec.dat`) | only the reader | `prayoga_tb.wannier90.from_wannier` (NEGF's reader, moved to `prayoga_tb`) |
| restart | a finished route A or B folder | `wannier90.x` with `restart = wannierise` from the `.chk` | `restart(workdir, more_iterations={"localise": n})` |

Spin: `none`, `collinear` (one nscf; seeds `<seed>_up` / `<seed>_dn` with `spin_component`; one spin-doubled model) in
routes A and B; `spinor` in routes A and B (W4a: route A from a non-collinear or spin-orbit run; the recipe takes the
DFT run's spin when it gives none; spinor runs also get the spin matrices, see "Spinors" below). Route B needs the `.eig` (the Hamiltonian is written from the
energies). A `.win` of route B gets `write_hr`, `write_xyz` (and `use_ws_distance` unless set) switched on; nothing else
of it is changed. `select_projections` is honoured (the `.amn` then holds more projections than `num_wann`).

## The recipe (`prayoga-wannier-recipe`, version 1)

```yaml
format: prayoga-wannier-recipe
version: 1
seed: si
source: {qe_recipe: {...}}          # route A; {dft_run: "<job>"} (server, W2); {upload: true} (route B)
mesh: [4, 4, 4]                     # mp_grid; the nscf runs on the full mesh (kmesh.pl's list)
spin: none                          # none | collinear | spinor
projections: {Si: [sp3]}            # per element: s p d f, single orbitals (pz, dxy, ...), hybrids (sp sp2 sp3 sp3d sp3d2)
                                    # expert: [Wannier90 projection lines] (then give num_wann)
num_wann: auto                      # counted from the projections and the atoms (x 2 with spinors)
num_bands: 12                       # bands Wannier90 uses (omit: = num_wann)
exclude_bands: []                   # e.g. "1-5" (semicore)
windows:                            # eV relative to E_F of the DFT run; omit for isolated bands
  outer: [-15.0, 12.0]
  frozen: [-15.0, 1.0]
  projectability: {min: 0.01, max: 0.95}   # W4b, route A: states chosen by projectability (outer/frozen optional)
scdm: {entanglement: erfc, mu: 3.5, sigma: 4.0}  # W4b, route A: SCDM projections instead of `projections`
                                    # (isolated | erfc | gaussian; mu from E_F, eV); num_wann a number
iterations: {disentangle: 500, localise: 200}
options: {use_ws_distance: true, guiding_centres: false}
extra: {}                           # allow-listed Wannier90 keywords (conv_tol, dis_mix_ratio, ...)
```

`check_recipe(recipe, structure=..., bands=..., limits=...)` gives errors, warnings and notes (the QE recipes' `Issue`).
On its own: the fields, the projection names (`s*` is refused with a hint), `num_wann` against the projections,
`num_bands ≥ num_wann`, windows needed for disentanglement, the frozen window inside the outer one, the `extra`
allow-list, the plan limits (`wannier.max_kpoints`, `max_wann`, `max_bands`, `max_iterations`). With the DFT bands:
at every k at least `num_wann` bands in the outer window and at most `num_wann` in the frozen window (errors); a
frozen window that leaves out E_F, or whose top is within 20 meV of a band (warnings). When `num_bands` is larger than
the DFT run's bands (after `exclude_bands`), the bands the nscf adds lie above the run's highest band: where the outer
window reaches above it and those bands could make up the shortfall, the check warns (`windows.outer_unverified`)
instead of refusing - how many fall inside cannot be known from the run. Likewise a frozen top above the run's
highest band: the added bands may land in the frozen window and take it past `num_wann`, which the frozen rule cannot
see, so the check warns (`windows.frozen_unverified`) when the run's frozen bands plus the added ones exceed `num_wann`. `suggest_windows(energies,
projectability)` proposes windows from the projections (outer: every state above 0.1; frozen: up to the first state
below 0.9).

## Files of a run

`dft/` (route A: the QE run, as the DFT module writes it), `<seed>.win`, `.wout`, `.chk`, `.eig`, `_hr.dat`,
`_wsvec.dat`, `_tb.dat`, `_centres.xyz`, `_band.dat` (route A: along the recipe's path), `<seed>_model.json`,
`wannier_summary.json` (`prayoga-wannier-summary`: spreads, convergence, the quality report per channel, times,
warnings), `wannier_bands.json` (route A and its restarts, `prayoga-wannier-bands`: the model of each channel along
the DFT run's path next to the DFT bands, E - E_F; `prayoga_wannier.bands`). The large `.amn` / `.mmn` and pw.x's
scratch are removed unless `keep_interface` / `keep_scratch`; the `.eig` stays (small; a restart with
disentanglement needs it). Spinor runs add `<seed>_spin_subspace.npz` (the spin in the disentangled subspace, for
restarts and models made again; the `.spn` itself goes with the interface files). A route-A start from a finished DFT run: `run(..., dft_run={"density_zip", "qe_bands_xml",
"qe_scf_out", "efermi", "prefix"})` unpacks the run's kept charge density and goes straight to the nscf.

**Restarts append to the .wout.** `wannier90.x` with `restart = wannierise` adds its run (a second header, the
lattice and atoms again, its localisation and final state) to the existing `.wout`. The readers take the last run
(`prayoga_tb.wannier90.wout_runs`): the geometry and centres (`parse_wout`), the final state, the localisation and its
convergence (`parse_wout_summary`); the disentanglement, which a restart does not repeat, comes from the run it
restarts (`dis_from_previous_run`). The restart's progress reads only what it appends. (Before: the atoms were read
twice, so the quality report's shortest bond was 0 Å and every function was flagged; the localisation was judged on
the first run.)

**The model's names and path (11 Dec 2026, issues 42 and 43).** Each Wannier function is named after what it was
projected on - `w3:dz2`, `w1:s`, `w7:sp3-2` - and carries its l (s, p, d, f; none for hybrids), so Properties'
projections on s / p / d work on Wannier models. The list comes from the `.nnkp` (`wannier90.x -pp`), else from the
`.win`'s projections block expanded as Wannier90 3.1 does (`prayoga_tb.w90_projections`; the lines in order, within a
line the atoms, l ascending - `Ni:d;s` gives s first - then mr, then spin; checked against `wannier90.x -pp`). A function
whose centre left its projection's atom keeps the name but no l; random and SCDM projections leave `w1`, `w2`, ...
(`electronic.dos` / `electronic.bands` then warn about the `?` group). A route-A model also records the DFT run's band
path (`source.kpath_points`, as SKFitter models do; other routes: the `.win`'s `kpoint_path`), which Properties' `auto`
path follows. Models made before keep `w1`, ... (their hash is recorded): run the Wannierisation again for the names.
**Downloads (v1.0).** The result step's **Download data (.zip)** is the run's zip (as before); **Download figures
(.zip)** holds its plots per spin channel - the model against the DFT bands (frozen window shaded; route B: the mesh
states on the path), the convergence of the spreads and the decay of the hoppings - each as PNG (300 dpi) and SVG,
drawn on the server (`prayoga_core.figures`; `products/wannier.figure_views`) with a footer naming the run, the recipe,
the model's SHA-256 and the project (`result.figures_file`, `<seed>_wannier_figures.zip`; imported runs too). The
centres in the cell are a 3D view and are not drawn.

## The quality report

| Measure | How |
| --- | --- |
| Band error on the mesh | the model against the `.eig` inside the frozen window; should be ~0 (Wannier90 reproduces the frozen states on the mesh exactly) |
| Band error along the path | route A: the model against the DFT bands of the recipe's path inside the frozen window (between mesh points: the interpolation error) |
| Spreads | Ω, Ω_I, Ω_D, Ω_OD and each function's spread (Å²; `length_unit = bohr` is converted) |
| Centres | distance of each centre to its nearest atom |
| Convergence | disentanglement and localisation |
| Locality | max |H(R)| against |R|, the range of hoppings above 1 meV, the largest hopping at the edge of the Wigner-Seitz supercell |
| Reality | max |Im H| / max |H| (models without spin-orbit coupling) |
| Spin degeneracy (W4e) | spinor models: when the DFT states come in degenerate pairs (all within 1 meV: time reversal with inversion), the model's pair splittings along the path (route B: between the mesh points) - largest, RMS, inside the frozen window, and where |

Warnings (design thresholds, to be tuned on the illustrative projects): band error above 10 meV (largest) or 2 meV
(RMS); a spread above 3 × the median or the square of the shortest bond; a centre further than half the shortest bond
from any atom; not converged; edge hoppings above 1 meV ("the k-mesh is too coarse for this model"); an imaginary part
above 1e-2; Kramers pairs split by more than 2 meV (`spin.degeneracy`).

## Command line

```bash
python -m prayoga_wannier check  recipe.yaml
python -m prayoga_wannier win    recipe.yaml --efermi 6.2
python -m prayoga_wannier run    recipe.yaml --out run1 --library ~/qe/pseudo --np 4
python -m prayoga_wannier files  si.win --amn si.amn.gz --mmn si.mmn.gz --eig si.eig.gz --efermi 6.5 --out run2
python -m prayoga_wannier restart run1 --localise 1000
python -m prayoga_wannier report run1
```

## What W1 showed (tests/test_wannier_engine.py)

* Route B on Wannier90's test case 11 (Si, 12 bands → 4 bond-centred functions): Ω = 22.738497 bohr², the benchmark;
  the model reproduces the `.eig` to 3e-5 eV; centres on the bond centres.
* Route A, silicon (8 sp³, 4×4×4, frozen window to E_F + 1 eV): Ω = 14.15 Å² (example 03: 14.50 with another
  pseudopotential), converged; exact on the mesh (1e-5 eV) and equal to Wannier90's own interpolation (`_band.dat`) to
  2e-5 eV. 27 s on one core.
* **The model keeps every hopping by default** (`hop_cutoff = 0`): a 1 meV cut-off alone gives band errors of 11 meV
  on silicon (many small hoppings add up). NEGF's model step uses 1 meV for Wannier90 files; keep that in mind.
* **4×4×4 is coarse for interpolation**: along the path the silicon valence bands are off by up to 0.2 eV and the
  conduction states in the frozen window by 0.5 eV (exact at the mesh points); 8×8×8 brings the valence to 21 meV and
  the conduction to 0.2 eV. The report warns (band error, hoppings of 23 meV at the supercell edge). Collinear bcc Fe
  (6×6×6, frozen to E_F + 2 eV): exact on the mesh for both channels (2e-5 eV), Γ spin splitting 1.9 eV (t₂g) / 2.8 eV
  (e_g), 0.5–1.1 eV between mesh points.
* `wannier90.x` exits with code 0 after an error: the runner reads `.werr`.

## On the server (W2)

`server/prayoga_server/products/wannier.py` (jobs, limits) and `api/wannier.py` (routes). Wannier projects have the
product `wannier`. The first three jobs run on the Quantum ESPRESSO worker (queue `qe`, whose image has
`pw2wannier90.x` and `wannier90.x`; a short route-A run goes to `qe-small` by the DFT page's Automatic rule, or the
queue chosen: `wannier_lane` / `route_wannier`, QE_SERVER.md), one Wannier job per user at a time (`wannier.max_active`). `GET /api/wannier`
reports Wannier90 as available whenever a QE worker is deployed (`PRAYOGA_QE_AVAILABLE`): the API's own image has no
QE, and the QE worker's image ships `wannier90.x` (checked when it is built); only with `PRAYOGA_QE_BIN_DIR` (one
process for everything) is the file itself looked for. (Before 11 Oct the API looked on its own PATH, so the docker
stacks showed "Wannier90 is not on this server" and refused every run.) The QE worker's cores: `QE_CPUS` and
`QE_NPROCS` in `deploy/docker-compose.local.yml` (both 2 by default). Route A's nscf shows its k-points as it goes
("uniform k-mesh (pw.x nscf): k-point n of N") and, when pw.x's Davidson diagonalisation fails ("too many bands are
not converged" - met first on GaAs, 8³ without symmetry), runs once more with `diagonalization = 'cg'`, as the DFT
module's band step does; the run's warnings say so (`tests/test_wannier_nscf_retry.py`). `wannier90.x` itself (not its `-pp`
step) runs under the same MPI launcher when the binary is an MPI build (`ldd` lists libmpi; `WANNIER90_MPI=1` / `0`
forces it): Wannier90 3.x shares the k-points of the disentanglement and the localisation among the processes - the
serial run had been most of a big route-A job (iron on 10³: 13-17 min per spin channel). The job log says which
("[w90] wannier90.x with mpirun -np N" or "on one process"). Ubuntu's wannier90 package (CI) is serial, and so
is the wannier90.x that comes with conda-forge's qe=7.5: the QE worker image therefore compiles Wannier90 3.1.0 with
MPI against its own Open MPI (server/Dockerfile, stage qe) and the CI checks that its wannier90.x links libmpi. Wannier90
3.1.0's MPI build needs `server/docker/wannier90-3.1.0-mpi.patch`: on the nodes other than root it passes
unallocated root-only arrays to the MPI scatter / gather wrappers, which segfaults on 2+ processes once optimised
(the first CI run, silicon route A, exit 139); with 1-element placeholders the parallel run gives the serial result
(silicon Ω = 14.153905683 Å² on 1 and 2 processes). Should a parallel wannier90.x still crash, the step is run
again on one process and the run's warnings say so; the CI's route-A test (`PRAYOGA_EXPECT_W90_MPI=1`) fails then.

A running job writes a heartbeat (`jobs.heartbeat_at`, every 30 s) and the worker host (`jobs.worker`; migration
0006). The reaper (every minute) closes a running job without a heartbeat for 5 minutes - its worker was restarted,
recreated or crashed - and a worker that starts again on the same host closes the jobs it was running at once
(`worker_ready`); before, such jobs stayed "running" until their time limit (48 h on some plans) and held the
user's `wannier.max_active` slot. A job closed while its programs still run (by the reaper or by hand) stops at the
next heartbeat, as a cancel does.

| Job | What | Plan |
| --- | --- | --- |
| `wannier.qe` | route A: `{"recipe"}` with `source.qe_recipe` (or a ready-made recipe's id), or `source.dft_run` / `dft_run` (one of the user's finished DFT runs: its recipe, Fermi energy and kept charge density are looked up on the server; no new SCF unless the density has expired, which the result notes) | `wannier.qe_run` and `dft.qe_run`; its QE time counts in `dft.qe_hours_month` |
| `wannier.w90` | route B: `{"files": {"win", "amn", "mmn", "eig"}, "files_dn"?, "spin", "efermi", "seed"}` (file ids, gzipped or not); the `.win`'s `num_wann`, `num_bands`, `mp_grid` and the upload size are checked against the plan before it is queued | `wannier.enabled` |
| `wannier.restart` | `{"job", "localise"}`: more iterations from a finished run's `.chk` | `wannier.enabled` |
| `wannier.postw90` | `{"job", "spin", "shc_ryoo", "uhu"}`: the postw90 / WannierBerri files of a finished route-A run (the run again from its DFT run with `postw90` in the recipe; a restart's iterations added) | as `wannier.qe` |
| `wannier.model` | `{"job", "hop_cutoff", "max_range"}` (a run's model again) or route C `{"hr", "wout" or "win" + "centres", "wsvec"?, "hr_dn"?, "spin", "efermi"}`; no programs, any worker | `wannier.enabled` |

A run's result: `model_file` (`<seed>_model.json`, for NEGF Transport and Properties), `summary_file`, `bands_file`,
`files` (the run's files and `wannier_run.zip`), `quality` (the report without its long arrays), `converged`,
`warnings`, `times_s`, and for route A `dft_run` / `density_reused`.

| Limit | Base | Advanced |
| --- | --- | --- |
| `wannier.enabled` Wannier functions (routes B, C, restarts) | on | on |
| `wannier.qe_run` route A on the server | off | on |
| `wannier.max_wann` Wannier functions per run (with spin) | 16 | 200 |
| `wannier.max_bands` bands (num_bands + exclude_bands) | 40 | 1000 |
| `wannier.max_kpoints` points of the k-mesh | 400 (W3b: was 216; graphene needs 18 × 18) | 4096 |
| `wannier.max_upload_mb` interface files per run (MB) | 100 | 2000 |
| `wannier.max_iterations` disentanglement + localisation | 5000 (W3b: was 1000) | 20000 |
| `wannier.max_active` Wannier jobs queued or running | 1 | 1 |
| `dft.density_retention_days` a DFT run's charge density kept (days) | 30 | 30 |

| Route | What |
| --- | --- |
| `GET /api/wannier` | Wannier90 on this server, route A allowed, the limits, QE hours, the user's Wannier jobs |
| `POST /api/wannier/check` | `{recipe, dft_run?}`: the issues (with a DFT run: the window rules on its bands, both spins), `num_wann`, `num_bands`, k-points, the `.win` it would write |
| `POST /api/wannier/windows` | `{dft_run, projections}`: windows suggested from the run's projectability onto the chosen orbitals (hybrids by the orbitals they span), and the projectability per band along the path |
| `GET /api/wannier/runs` | the user's finished Wannier models (NEGF Transport and Properties pick theirs here) |
| `GET /api/wannier/projects/{id}/runs` | a Wannier project's runs |
| `GET /api/wannier/runs/{job}/report` | per channel: spreads, centres and their offsets, the decay of the hoppings, band errors, convergence, warnings |
| `GET /api/wannier/runs/{job}/bands` | the band plot (route A and its restarts) |

Tests: `server/tests/test_wannier_web.py` (stand-in pw.x for the DFT side; route B, restart and models with
`wannier90.x` on PATH - the CI installs Ubuntu's `wannier90`; route A end to end with Quantum ESPRESSO and
`PRAYOGA_WANNIER_PSEUDO`).

## In the web app (W3a)

Wannier projects (product `wannier`) are listed and started on the Tight Binding page ("+ New Wannier functions
project"; badge "Tight Binding · Wannier"). The workspace (`web/src/pages/wannier/`, helpers `web/src/lib/wannier.ts`)
has six steps; each change of a route-A recipe is checked on the server (`POST /api/wannier/check`, debounced).

| Step | What |
| --- | --- |
| 1 Source | a finished DFT run (`GET /api/dft/runs`; its spin and projections shown), your interface files (route B: .win/.amn/.mmn/.eig per spin channel, "Pick the uploads by name", E_F), or a finished Wannier90 model (route C: _hr.dat with .wout or .win + _centres.xyz) |
| 2 Mesh | n1 n2 n3 with "Quick" / "Accurate" suggestions from the cell (k-spacing 0.55 / 0.27 Å⁻¹; one point across vacuum - silicon 4³ / 8³), the k-points against the plan, a time range, num_bands and exclude_bands |
| 3 Projections | per element: shells, single p and d orbitals, hybrids (starting from SKFitter's default orbitals); Wannier90 projection lines for experts; num_wann live |
| 4 Windows | isolated bands or disentanglement; the DFT bands coloured by the projectability onto the chosen orbitals (`POST /api/wannier/windows`) with the outer and frozen windows drawn, their four energies, "Use the suggestion" and the window checks |
| 5 Run | the summary, all checks, the recipe that runs (editable text), the `.win` that will run, the QE hours and the queue; Run (route A `wannier.qe`, B `wannier.w90`, C `wannier.model`), progress, Cancel; the project's runs |
| 6 Results | Ω and its parts, band error, range of the hoppings, imaginary part; the quality report's warnings; tabs Bands (model on the DFT bands, frozen window shaded), Spreads and centres, Decay (max \|H(R)\| against \|R\|), Files; more iterations from the .chk, the model again with a cut-off; Model file, the run's zip; **Use in NEGF Transport** / **Continue in Properties** (`POST /api/wannier/runs/{job}/continue`: a new project with a copy of the model) |

**The recipe as text (route A).** A **Wannier recipe** box sits above the steps until the project has a run (so it is
there when a project started from a DFT run opens at the mesh; as the DFT module's *Recipe file* and the SKFitter
recipe box) with **Open a recipe file…** (a `prayoga-wannier-recipe` as .yaml / .json,
read by `POST /api/wannier/parse {text, fmt, dft_run}` -> `{recipe, yaml, notes}`): the steps are set from it
(`memoryFromRecipe`) and the page goes to step 5. A file whose source is not a DFT run (`qe_recipe`, `template`, none)
takes the run chosen in step 1, and the notes say so. Step 5 shows **The recipe that runs**: the YAML of the steps'
recipe (the check returns it as `yaml`) until the user edits it. An edit is read by the server after a pause, sets the
steps where they can show it, and is kept as `settings.wannier.edited {text, recipe, from}`; that recipe - with any keys
the steps do not show - is what the check uses and what `wannier.qe` is sent. `from` is the steps' recipe (keys sorted)
when the text was edited: a later change in the steps rebuilds the text from them (a note says the edits are no longer
used). Run waits while an edit is unread or does not parse. **Rebuild from the steps** drops the edits; **Download**
saves the text.

Links: the DFT results have **Wannierise this run** (a Wannier project with the run as its source); the model step of
NEGF Transport and Properties has a **Wannier run** tab (the model is copied into the project: `negf.model` /
`properties.model` with `{"model_file", "copy": true, "wannier_run"}`), next to "Wannier90 files".

## W3b: illustrative projects, help, teaching

| Folder (`examples/wannier/`) | Shows | Result |
| --- | --- | --- |
| `wannier-graphene-pz` | two p_z functions disentangled from the σ bands they cross; 18 × 18 × 1 (12 × 12 gets stuck: a "try this") | Ω 2.88 Å², 24 meV along the path |
| `wannier-silicon-sp3` | eight sp³ hybrids of the valence and lowest conduction bands; centres on the bonds | Ω 17.35 Å², 12 meV RMS |
| `wannier-copper-ds` | a metal: five d functions on the atom, two interstitial s (Wannier90 example 04), frozen to E_F + 2 eV | Ω 4.79 Å², 42 meV RMS |

Each folder holds the DFT run (`dft/`: what a DFT project keeps, with the charge density) and the Wannier run
(`wannier/`), made by `tools/wannier_examples/make_examples.py` (QE 6.7, Wannier90 3.1.0, SSSP pseudopotentials).
Opening one (`POST /api/examples/{id}/open`) gives a Wannier project of the user's own with both copied in (jobs
`wannier.dft_example` and `wannier.example`, no computing time); "try this" makes a new project with the recipe changed
and its own copy of the DFT run, so route A starts at the nscf (about a minute). They are listed on the Tight Binding
gallery under the Slater-Koster ones. An admin's "Advanced plan" for one boosts its `wannier.*` limits.

Also in W3b:

* **Results:** "Centres in the cell" (the atoms and the Wannier centres in the lattice view, sized by the spread) and
  "Convergence" (Ω_I during the disentanglement, Ω during the localisation, from the .wout); the report route returns
  both (`history`, `structure`).
* **Run:** the spread live while wannier90.x runs (from the job's progress messages).
* **Windows:** the shaded windows can be dragged on the band plot.
* **Help** for routes B and C: how to make the files with Quantum ESPRESSO (kmesh.pl, nscf, `-pp`, pw2wannier90.x)
  and VASP (`LWANNIER90`), and which Wannier90 output a model needs.
* **Teaching notes** (a switch above the steps): gauge freedom, the mesh as a supercell, projections as the starting
  guess, disentanglement, localisation, how to judge a model.
* **References:** `wannier/prayoga_wannier/references/wannier.bib` on the References page.
* Base plan limits raised: `wannier.max_kpoints` 400 (graphene's 18 × 18), `wannier.max_iterations` 5000.

## W4a: spinors from a DFT run, with their spin matrices

Spinor Wannier functions mix spin (each is a two-component function); with spin-orbit coupling they are not purely up
or down along the projections' axis. A Zeeman or exchange field on the model needs their spin operator
sigma_a(R) = <w_m0 | sigma_a | w_nR>:

* **Route A** with a non-collinear or spin-orbit DFT run: `pw2wannier90.x` writes the `.spn` (`write_spn`,
  `spn_formatted`); a recipe without `spin` takes it from the run (`with_dft_spin`: collinear -> two channels,
  non-collinear / spin-orbit -> spinors). The web page's picker accepts such runs (the count of functions doubles).
* **Route B**: an optional `.spn` (formatted or unformatted, gzipped or not) next to the `.amn` / `.mmn` / `.eig`.
* `prayoga_wannier.spin`: `read_chk` (Wannier90 3.x unformatted checkpoint), `read_spn`, `gauge` (V(k) = U_opt(k)
  U(k)), `operator_R` (O(R) = 1/N_k sum_k exp(-2 pi i k.R) V^dagger O(k) V on the `_hr.dat`'s R), `subspace_spin`
  (U_opt^dagger S U_opt, unchanged by a restart) and `spin_R_from_files`. The same transform of the energies gives the
  `_hr.dat` back to 7e-7 eV (a check of the reader).
* The model: `from_wannier(..., spin_hr=sigma)` keeps sigma per site pair and cell as `TBModel.matrices["spin"]`
  (written to the model file as rows {i, j, R, x, y, z}; kept by supercells, `from_model` and the scissor). Zeeman:
  (g muB / 2) B.sigma on each site and, for the elements between sites, as hoppings - exact on the run's mesh.
  Exchange: P sigma P with the function's own sigma. Without matrices a spinor model warns and treats its functions
  as pure up / down.
* The result carries `spin_matrices` (the results page shows "spin matrices sigma(R)").

What it showed (`tests/test_wannier_spin.py`, `server/tests/test_wannier_web.py`): non-collinear silicon, 4³, 16
functions: Ω = 2 × 14.15 Å², sigma(0) = ±1 along z, elements between sites 2e-6; on a mesh k-point a 20 T field splits
every level by g muB B. Platinum with spin-orbit coupling (s, p, d spinors, 18 functions, 6³, 30 bands; frozen window
up to E_F + 2 eV): sigma_z on the functions is 0.976 to 0.999 (the p functions mix most), elements between sites up
to 9e-3. On mesh k-points the model with sigma reproduces the Zeeman-split DFT states to 0.02 meV (the `_hr.dat`'s
own precision); taking the functions as pure up / down is off by up to 0.58 meV on a 2.2 meV splitting. (That
platinum run is not yet localised well - band error 25 meV RMS, p functions spread out - so it is not an
illustrative project.)

## W4b: projectability disentanglement and SCDM

Both are route A only (they need the DFT run's wavefunctions or projwfc.x).

* **Projectability disentanglement** (Qiao, Pizzi and Marzari 2023), `windows.projectability: {min, max}`: projwfc.x
  runs on the Wannier mesh after the nscf (`dft/wannier_projwfc.in`, filproj `wannier_proj`); every state's weight
  on the projections' atomic orbitals (`prayoga_wannier.projectability`: hybrids stand for their orbitals - sp3 for s
  and p -, spin-orbit states by l) decides it: frozen at p >= max, left out at p < min, free between. An outer window
  still leaves out everything outside it, a frozen window freezes its states too.
* Wannier90 3.1 (also in the QE 7.5 worker image) knows only energy windows, so `prayoga_wannier.disentangle` finds the
  subspace itself - Souza, Marzari and Vanderbilt's iteration as Wannier90's dis_extract (projection start with the
  frozen states, Z(k) mixed 0.5, Ω_I converged to 1e-10), with the b-vector weights solved from the .mmn - and rotates
  the interface files into it (the eigenstates of H in the subspace: .eig, .amn, .mmn and, for spinors, the .spn);
  wannier90.x then only localises (`num_bands = num_wann`, `precond = true` - the plain steepest descent ran away once
  on the rotated files, silicon 6³). The DFT .eig is kept as `<seed>_dft.eig` (the report's mesh check); the summary's
  `disentanglement` records Ω_I, iterations and the frozen / kept states per k.
* With energy windows the subspace is Wannier90's own: Ω_I to 1e-6 relative, projectors to 1e-3, and the rotated files
  give its spread (silicon of example 11; `tests/test_wannier_disentangle.py`).
* **SCDM** (Damle, Lin and Ying 2015; Vitale et al. 2020), `scdm: {entanglement, mu, sigma}`: pw2wannier90.x's
  `scdm_proj` makes the .amn, the .win gets `auto_projections` and no projections block. `isolated` needs
  num_bands = num_wann and no windows; `erfc` / `gaussian` usually go with energy windows.
* The page: step 3 "Automatic (SCDM)" (num_wann, bands, μ, σ); step 4 "By projectability" (frozen above / left out
  below, optionally the frozen energy window); the results show which method made the subspace.

What it showed (QE 6.7, Wannier90 3.1.0; band errors along the DFT path, RMS):

| run | Ω (Å²) | valence (≤ E_F) | up to E_F + 2 eV |
|---|---|---|---|
| silicon sp³, 6³, windows outer −15…12, frozen −15…1 | 17.36 | 13.3 meV | 16.0 meV (to E_F + 1) |
| silicon sp³, 6³, projectability 0.01 / 0.95 | 14.50 | 13.5 meV | 18.0 meV (to E_F + 1) |
| copper s p d, 6³, 18 bands, windows outer −12…30, frozen −12…2 | 7.66 | | 13.9 meV |
| copper s p d, projectability 0.01 / 0.95 | 8.43 | 22.5 meV | 24.5 meV |
| copper s d (six functions), windows | 4.89 | | 74 meV |
| copper s d, projectability | 3.40 | 387 meV | |
| silicon valence, SCDM isolated, 4³ | 6.43 | exact on the mesh | |
| silicon 8 functions, SCDM erfc μ = E_F + 3.5, σ = 4, 4³ | 14.62 (sp³ projections: 14.15) | | |

Projectability disentanglement needs no windows and gives more localised functions for silicon, but the bands are
not better than with good windows; it cannot rescue too few orbitals (copper's s d set leaves out the s-p states that
the projectability then cannot freeze). It is offered as the no-windows starting point, with the energy windows kept
as the default.

## W4c: a band plot for route B

Route B's interface files come with no DFT bands along a path. The model is drawn along the .win's `kpoint_path`
block, or without one along the standard path of the structure (Setyawan and Curtarolo on the standard primitive cell,
carried over to the cell, as the DFT module does; in-plane only for a 2D material), and the .eig's states at the mesh
k-points that lie on the path are drawn as points (`wannier_bands.json`: `dft.points` per seed, `dft.source` win /
structure). Inside the frozen window, or for isolated bands, the model goes through them exactly (silicon of example
11: Γ-X-W-K-Γ-L-U-W-L-K|U-X, 11 mesh points on it). Restarts keep the plot. `tests/test_wannier_route_b_bands.py`.

## W4d: position matrices r(R) and a uniform electric field

* Wannier90's `_tb.dat` (route A always wrote it; route B now switches `write_tb` on; route C takes it as an optional
  file) holds r_mn(R) = <m 0 | r | n R> in Å next to H(R). `prayoga_tb.wannier90.parse_tb` reads it, and
  `from_wannier(..., tb=, tb_dn=)` keeps r per site pair and cell as `TBModel.matrices["position"]` (file rows
  {i, j, R, x, y, z}; elements below 1e-4 Å are dropped). Functions moved into another atom's cell change only the
  on-site diagonal (by the translation), so the model sets that diagonal to its orbital centres; supercells,
  `from_model`, the scissor and a spin doubling (r diagonal in spin) keep the matrices.
* The modifier `efield` (`{"kind": "efield", "E": [Ex, Ey, Ez]}` in V/Å, optional `origin`): + E.(r - origin) on
  the electron. With position matrices also between the functions (the interband, Stark terms) - as hoppings
  E.r(i, j, R); without them on the orbital centres only, with a warning (SK models). Only across directions without
  hoppings (a layer's vacuum, across a wire): along a periodic direction a uniform field is not periodic and is
  refused (NEGF Transport's bias and gates). No screening. The page: Model tools - "Electric field".
* Tested on a chain whose second function sits next to the following atom: the model's bands in a field equal those
  of Wannier90's own H(k) + E.r(k) at every k (the translation is a change of basis); the centres alone differ
  (`tests/test_tb_position.py`). Route B of example 11 gets the matrices from its _tb.dat.
* Compared with DFT in a field: W4f below. Parked (Sundeep, 11 Oct): the full r(R) in the Properties module's optical
  matrix elements - decided when optics is built (WannierBerri is still given the diagonal r, the convention its
  Berry curvature shares with the native calculators).

## W4e: the spin-degeneracy check

A spinor model need not keep the Kramers degeneracy of its DFT run between the mesh points: on the mesh the frozen
states are exact, but the spin-up and spin-down functions of Wannier90's localisation are not exact time-reversal
partners, so pairs open up in between. `quality.spin_degeneracy` decides from the DFT states whether pairs are
expected (every pair within 1 meV, `paired`), then measures the model's splittings along the DFT path - or, for
route B, at the points halfway between the mesh points - and the report warns above 2 meV. The results page shows
"Kramers pairs split by" next to the band error.

What it found: non-collinear silicon (no spin-orbit coupling) splits pairs by 11 meV on 4³ and 9.6 meV on 6³ (both
inside the frozen window, localisation not converged on 6³); platinum with spin-orbit coupling by 178 meV, 90 meV in
the frozen window - the poorly localised run of W4a. A Zeeman or exchange splitting smaller than this is not resolved
by such a model; without spin-orbit coupling a spinless run made spinful (the `spinful` modifier) keeps the degeneracy
exactly. `tests/test_wannier_quality_spin.py` (a chain with a spin-dependent hopping t' σ_z: splitting 4 |t'|, the
warning, no warning when the DFT states are not paired).

## W4f: the electric field against DFT in a field

`tools/wannier_efield/compare_bilayer.py` (results in `tools/wannier_efield/results/`): AB-stacked bilayer graphene
(d = 3.35 Å, 20 Å cell, PBE, the four p_z Wannier functions on 18 × 18 × 1, Ω 3.81 Å², with their r(R)), a field E
along z from 0 to 0.3 V/Å, the bands along M'-K-Γ' (a quarter of each side, through K).

* **Bare DFT field**: pw.x 'bands' with `tefield` (sawtooth, edir 3, the drop in the vacuum at 0.95-1.0 of the cell,
  eamp = E / 51.422 V/Å) on the zero-field charge density - the Kohn-Sham Hamiltonian plus the field, no response of
  the electrons. This is what the model's `efield` is, so it is the one to compare with.
* **Screened DFT field**: an SCF in the field (7 meV Gaussian smearing on 36 × 36 - a wider smearing screens the
  small gap like a metal, fixed occupations do not converge) and then the bands.

| E (V/Å) | gap at K: bare DFT | model, full r(R) | model, centres only | screened DFT | smallest gap: bare / model |
|---|---|---|---|---|---|
| 0.05 | 166.56 meV | 166.57 | 168.29 | 19.9 | 142.1 / 142.2 |
| 0.1 | 333.12 | 333.14 | 336.58 | 80.9 | 216.0 / 215.9 |
| 0.2 | 666.22 | 666.28 | 673.16 | 206.4 | 265.4 / 264.3 |
| 0.3 | 999.31 | 999.42 | 1009.74 | 328.0 | 274.8 / 272.3 |

* The model with its position matrices follows the bare DFT field: the gap at K to 0.1 meV, the smallest gap (the
  "Mexican hat" off K) to 2.5 meV, every state's field-induced shift to 0.5 / 1.8 / 5.3 / 8.3 meV at 0.05 / 0.1 / 0.2
  / 0.3 V/Å (the zero-field interpolation error, 36 meV at the far ends of the path, taken out). The orbital centres
  alone put the layers 3.366 Å apart instead of the 3.331 Å the field sees (the interband r terms): 1 % too much gap
  at K (10 meV at 0.3 V/Å), and shifts off by up to 10 meV.
* The electrons screen the field strongly: the self-consistent gap at K is 12 % of the bare one at 0.05 V/Å and
  33 % at 0.3 V/Å (the screening weakens as the gap opens). The model has no screening (stated in the help): for a
  gate field give it the field inside the material, or compare its trend.
* `tests/test_wannier_efield_tool.py` checks the tool's QE inputs, path and gap measure; the full comparison takes
  about 30 minutes on 2 cores (most of it the four screened SCFs).

### The illustrative project and the "Gap vs E" tool

* `examples/wannier/wannier-bilayer-graphene` (Tight Binding → Wannier functions; made by
  `tools/wannier_examples/make_examples.py run --only bilayer` and `pack`): the same bilayer, Ω 3.81 Å², 7 meV along
  the path in the frozen window, with the `_tb.dat` kept (`pack` keeps it for every example) and the position
  matrices in its model. The three older Wannier projects were repacked the same way (11 Oct): their models, rebuilt
  from the kept run files, have the same H(R) to 3e-11 eV and now carry their position matrices and `_tb.dat`. Tries: a 12 × 12 mesh; a frozen window of E_F ± 1 eV.
* Band edges → **Gap vs E** (`prayoga_tb.analysis` "efield", `bands.efield_sweep`; job negf.band_edges, gap_vs_E.csv):
  edges, gap and valley gaps against a field across a 2D material (along its normal), with the warnings that the field
  is unscreened and, for models without position matrices, acts on the centres only. On the bilayer: the smallest gap
  138 / 214 / 261 / 264 meV at 0.05 / 0.1 / 0.2 / 0.3 V/Å (the "Mexican hat" off K), the gap at K 333 meV at
  0.1 V/Å as DFT.
* TBModel.bloch now sums all hopping blocks at once (the elements as flat arrays, built once per model): 25 ms → 0.2 ms
  per k-point for the bilayer's 5450 blocks, which makes edge searches on Wannier models practical.

## Illustrative projects from a server: GaAs and iron (10 Oct)

Made on the local docker stack (Quantum ESPRESSO 7.5, Wannier90 3.1.0, 12 processes) through the web routes, as a
pilot of W2/W3: the DFT illustrative projects' recipes run again (each about 5 minutes) so that their charge densities
are kept, then route A from those runs. `tools/wannier_examples/export_server_runs.py` (run inside the API container)
copies the jobs and their files out; `make_examples.py import` makes `runs/<id>/` from them and `pack --only` the
folders.

| Folder | Functions | Ω (Å²) | Along the path (frozen window) | Time |
| --- | --- | --- | --- | --- |
| `wannier-gaas-sp` | s, p on Ga and As (8), exclude 1-5, 8³ | 17.42 | 9.3 meV RMS, 135 max; valence 2 / 10 meV | 16 min (nscf with cg 11) |
| `wannier-iron-spd` | s, p, d per spin (9 + 9), 10³, frozen E_F + 6 eV | 9.69 / 8.33 | 10.7 / 4.8 meV RMS, about 115 max | 37 min |
| `wannier-iron-soc` | 18 s, p, d spinors, 8³, frozen E_F + 6 eV | 15.67 | 7.3 meV RMS, 80 max | 22 min |

* The collinear Fe disentanglement does not converge (10 000 iterations at dis_conv_tol 1e-9; H(R) up to 5 %
  imaginary; the spin-orbit run's "not converged" was the tolerance written as 0, issue 39 - Ω_I had stopped): the
  d functions are compact (0.4 Å²) and the d bands right; the s and p functions spread (1.4 Å²) away from the atom.
  Collinear Fe on 8³ with the frozen window to E_F + 4 eV was 27 / 12 meV RMS (265 max); to E_F + 8 eV no better than
  + 6 eV. (W1's 6³ run was 0.5-1.1 eV off between mesh points.)
* Ferromagnetic Fe with spin-orbit coupling has no Kramers pairs: `spin_degeneracy` reports `expected: false`.
* **Lean packing** (`make_examples.LEAN_DROP`): the Fe projects leave out the .chk (16 MB per spin, 34 MB with
  spinors), the spinors' subspace spin and the _tb.dat. The page offers "more iterations" only with a .chk; "the model
  again" (`wannier.model` from a run) takes the spin and position matrices from the run's own model when their source
  files are not there (`matrices_from_run_model` in its result).
* Two Wannier jobs at once need two QE workers (`--scale worker-qe=2`) whose processes fit the cores: 2 × 12 on a
  16-core / 22-thread machine made both runs about 30 times slower than one.


## Files for postw90 and WannierBerri (8 Nov)

Recipe option `postw90: {keep_files: true, spin: true, shc_ryoo: true, uhu: false}` (route A; off by default, the
files are large). pw2wannier90.x then also writes, per seed, the `.spn` unformatted (`spn_formatted = .false.`,
Wannier90 3.1's default; without postw90 the .spn stays formatted as before), the `.sHu` / `.sIu` (`shc_ryoo`) and
the `.uHu` (`uhu`), all unformatted. The `.win`, `.nnkp`, `.chk`, `.eig`, `.mmn` and the asked ones go into
`<seed>_postw90_files.zip` (never `.amn` or UNK) with a README: the versions, the `.chk` rule, the keywords to add
(with the run's E_F). The server saves the zip as a file of its own, so the run's normal zip stays small.

* **Rules** (recipe check): `spin` and `shc_ryoo` need spinors; `shc_ryoo` needs `spin`; not with route B; with
  projectability disentanglement only `.spn` (the `.sHu` / `.sIu` / `.uHu` are not rotated into the subspace).
  pw2wannier90.x writes `.sHu`, `.sIu` and `.uHu` only for **norm-conserving** pseudopotentials ("not yet implemented
  with USPP", QE 7.5): an error before the run (`postw90_pseudo_issues`, also in `POST /api/wannier/check`).
* **Size**: the check estimates every file (`postw90_estimate`: `.mmn` num_bands² × nntot × nk complex numbers as
  text, ~37 bytes each; `.spn` 3 × num_bands(num_bands+1)/2 × nk; `.sHu` / `.sIu` 3 × num_bands² × nntot × nk;
  `.uHu` num_bands² × nntot² × nk; complex 16 bytes). nntot comes from the shells of the k-mesh's reciprocal grid as
  kmesh.F90 chooses them (`nntot_estimate`: silicon 8, bcc 12, simple cubic 6, graphene 8). A note always, a
  warning above `wannier.postw90_warn_mb` (2000 MB). The summary has each file's real size (`postw90.files`).
  Measured (spinor Fe, 4³, num_bands 28): estimate within 0.1 % (`.mmn` 22.3 MB, `.uHu` 116 MB).
* **Versions** (`summary.versions`, every run): pw.x and pw2wannier90.x (their banners), Wannier90 (the .wout), and
  the `wannier90.x` / `postw90.x` binaries (path, sha256, MPI, version). The `.chk` is unformatted Fortran: postw90.x
  must be the same build as the wannier90.x that wrote it - the worker image now builds both in the same `make
  wannier post` (server/Dockerfile).
* **Regenerate**: `prayoga_wannier.runner.postw90_files(workdir, flags)` for a run folder that kept pw.x's save folder
  (`keep_scratch`): wannier90.x -pp and pw2wannier90.x again on the same wavefunctions, so the run's own `.chk` fits
  (tested: the same `.mmn` and `.spn`). Without the save folder (always on the server) a new nscf gives the Bloch
  states new phases and the old `.chk` would not fit: the server's `wannier.postw90` job runs the Wannierisation
  again with postw90 in the recipe; its result says so (`postw90_of`: the run it was made for, the spreads before and
  after). Web: Run step "Keep the files for postw90 / WannierBerri"; Results "Files for postw90 / WannierBerri".
* **What reads what** (checked with QE 7.5, Wannier90 3.1.0, WannierBerri 1.8): postw90.x reads the files - berry
  `ahc` on a 10³ mesh runs, `spin_moment` from the `.spn` gives ~2.2 muB for iron. Wannier90 3.1.0's postw90 has
  only Qiao's spin Hall conductivity (no `shc_method`): the `.sHu` / `.sIu` are for WannierBerri
  (`System_w90(..., SHCryoo=True)` reads them, as the `.uHu` with `morb=True`).
* Tests: `tests/test_wannier_postw90_files.py` (rules, nntot, sizes, pw2wannier90 input, the pseudopotential rule,
  the bundle; with the programs: spinor Fe with SOC - files, postw90.x AHC and spin moment, regenerate; non-collinear
  Fe with a norm-conserving pseudopotential - `.sHu`, `.sIu`, `.uHu` read by WannierBerri),
  `server/tests/test_wannier_web.py::test_postw90_files_kept_and_regenerated`.

## Moving a run to another server: export and import (21 Nov 2026)

A Wannier run made on one PRAYOGA server (or a laptop's local stack) can be used on another as if it had run there:
Properties then reads the run's own files (WannierBerri route w90, symmetrisation, the Qiao and Ryoo spin currents).

**Export.** Results step, "Files for postw90 / WannierBerri": **Export for another server** downloads
`<seed>_wannier_export.zip` - the run zip's files (.win, .wout, `_hr.dat`, the model, `wannier_summary.json`,
`recipe.json`, the DFT inputs and outputs), `qe_scf.out` and `qe_recipe.json` of the DFT run (moments and
symmetrisation), `export.json`, and `<seed>_postw90_files.zip` stored as it is. The server makes the zip while it sends
it (nothing is stored); the link is valid for 15 minutes and the browser saves the file straight to disk. Older
downloads work too: the run zip with the postw90 zip, or the project's "Download all" archive.

**Import.** Properties, Model: **Wannier run (zip)** - one or two zips (Advanced plan: `wannier.import`; each file up
to `wannier.max_import_mb`, 8 GB, counted in the storage). Files above 64 MB go in parts of 64 MB, three at a time,
each retried; if the connection breaks, choosing the same files again sends only the missing parts. The files go to
the project "Imported Wannier runs"; a `wannier.import` job checks them (`prayoga_wannier.importer`):

| Check | Outcome |
| --- | --- |
| one seed (or `<seed>_up` / `_dn`); num_wann of the summary, the `.chk` and the model; the cell (1e-4 Å); the spin setting of the summary, the model and every `.win`; the `.chk`, `.eig`, `.mmn` present; the model's canonical sha256 = the run's `model_sha256` (runs from 21 Nov 2026 record it) | refused when any fails |
| the Wannier subspace energies (U_opt U)^+ diag(E) (U_opt U) from the `.chk` and `.eig` against the model, at Γ and up to seven more k-points of the Wannierisation mesh (there the run's own model agrees to ~0.05 meV) | ≤ 1 meV accepted; ≤ 50 meV accepted with a warning that every route-w90 result shows; above refused, unless an administrator imports it with `override` |
| E_F | from `wannier_summary.json`, else the QE output, else the `.win`; a value typed in only when none is there |
| zip safety | no absolute or `..` names, member count and expansion-ratio limits; zips inside zips up to two levels; only the needed files are read |

An accepted import keeps the postw90 zip, the model, the summary, the recipes and `import.json`; it appears in the
runs lists as "Imported" with its files' names, sha256 and date. "Use this model" makes the Properties project's
model from it; every route-w90 result then notes "route w90 from an imported Wannier run (files; sha256; date)".

Command line, before uploading: `python -m prayoga_wannier import-check <zip> [<zip>] [--efermi E] [--json]`.

Tests: `tests/test_wannier_import.py` (the checks on the silicon example; thresholds, override, mismatches, nesting,
E_F, zip safety, the `.chk` reader, the export stream), `server/tests/test_wannier_import_web.py` (plans, upload limit,
the job, Properties route w90, the export link round trip), `server/tests/test_upload_parts.py` (uploads in parts,
local and S3), web `ImportPanel.test.tsx`, `uploadParts.test.ts`.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
