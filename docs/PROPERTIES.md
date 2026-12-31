# Properties (`prayoga_properties`)

Physical properties of any common tight-binding model (`prayoga_tb`): an SKFitter fit, a Wannier90 model, an uploaded
model, with or without modifiers (fields, on-site shifts, scissor). Design: the Properties module design note
(LaTeX, `Claude outputs/properties-design/`). Phase M3a (this package) holds the framework, the shared services and
the first two families; the server (M3b) and the web workspace (M3c) followed; SKFitter's step 4 property calculations
moved here in M3f.

```python
from prayoga_tb import load_model
import prayoga_properties as P

model = load_model("hbn_model.json")
P.eligible(model)                                   # {calculator id: [issues]}; an "error" issue: not suitable
r = P.run(model, "geometric.chern", {"nk": 60})     # a prayoga-property-result (plain JSON)
r["summary"], r["views"], r["warnings"]
P.save_result(r, "results/")                        # results/geometric_chern.json + one CSV per view
rs = P.run_many(model, [("electronic.bands", {}), ("geometric.berry_curvature", {})])   # one shared kernel
```

## Recipes

The calculations of a model in one file (`prayoga-properties-recipe`): check, run (also on the web, one job per
run of same-family calculations), export, and regression / validation checks of the results. See
`docs/PROPERTIES_RECIPES.md`.

## Calculators

| id | What | Needs |
| --- | --- | --- |
| `electronic.bands` | bands along a path (`auto`: the DFT run's path when the model records one - SKFitter fits, Wannier runs - else the crystal's Setyawan-Curtarolo path carried over to the model's cell, Γ-X-Γ for a wire; the result's notes say which), weights by element / atom / l / orbital / spin, ⟨σz⟩ | – |
| `electronic.dos` | DOS and projected DOS (linear tetrahedra, triangles in 2D, or Gaussian), electrons per cell below E | – |
| `electronic.edges` | VBM, CBM, gap type, smallest direct gap, valleys K, K′ | a gap (or n_occupied) |
| `electronic.masses` | effective-mass tensor (perturbation theory on exact ∂H, ∂²H; finite differences for degenerate bands), principal masses | – |
| `electronic.compare` | bands of several models on one path, RMS difference near E_F | other model files |
| `electronic.fermi_lines` | Fermi lines (bands crossing an energy) in the b1-b2 plane at fixed k3, as polylines (marching squares, `services/contour.py`); a layer cell in kx-ky, a 3D cell in the plane's own coordinates | 2D / 3D |
| `geometric.berry_curvature` | Ω_n(k) along the path or as a k-plane map; sums over chosen and occupied bands | 2D / 3D |
| `geometric.spin_berry` | spin Berry curvature along the path (Kramers pairs summed) or as a k-plane map (the Fermi-sea sum) | spinful |
| `geometric.wilson` | Berry phases of circles around K and K′ | hexagonal 2D layer |
| `geometric.chern` | Chern numbers (Fukui–Hatsugai–Suzuki); valley Chern numbers for hexagonal zones | 2D layer in xy |
| `geometric.ahc` | anomalous Hall conductivity vs E_F (S/cm; 2D also sheet, e²/h), adaptive refinement | broken time reversal (warning) |
| `optical.kubo` | interband optical conductivity σ_ab(ħω) (symmetric / absorptive, antisymmetric / optical Hall), JDOS - postw90.x only | a Wannier run's postw90 files |
| `boltzmann.transport` | σ, Seebeck S, κ_e and the power factor vs μ or doping (per cell or per cm³, intrinsic carriers in a gap) at several T (constant τ). Engines: native (default; any model) and postw90 (BoltzWann: vs μ only, evenly spaced T, its K in place of κ_e) | any model (native); a Wannier run's postw90 files (postw90) |
| `boltzmann.hopping` | Hopping conductivity between localised states (atomic levels, or localised Γ states of a supercell): Marcus or Miller–Abrahams rates, resistor network (percolation), σ(T), activation energy, Mott fit, Seebeck estimate | any model (native) |
| `geometric.shc` | spin Hall conductivity vs E_F, or vs temperature with shifted meshes ((ħ/e) S/cm) | spinful |

`P.registry()` lists every calculator with its typed inputs (the web form is generated from them), requirements and
engines; `P.get(id).describe()` one of them. Bands inputs: `"all"`, `"occupied"`, `"edges"` or a list of indices
(0 = lowest); `n_occupied` (0: the bands below E_F; needed for a metal).

"Broken time reversal" (AHC): a model counts as magnetic when it says so (`is_magnetic`), carries a Zeeman or
exchange modifier, or has on-site exchange - the largest |tr(H_ii σ_a)| / tr(σ_a²) over its sites (σ the functions'
own σ(R = 0), or the basis'), which is T-odd and so vanishes for a time-reversal-symmetric model, is above 1 meV
(`core.calculator.exchange_splitting`). A magnetic Wannier model (Fe, Mn3Ir; EuMn2Bi2, whose bands P·T keeps
degenerate) no longer gets the "looks time-reversal symmetric" warning; the bands alone could not tell.

## On the web server (phase M3b)

Product `properties` (`server/prayoga_server/products/properties.py`, `api/properties.py`):

* Jobs `properties.electronic` and `properties.geometric`: `{"model_file": <file id>, "calculations": [{"calculator":
  "geometric.chern", "inputs": {...}}, ...]}` - up to 8 calculations of one family sharing one kernel. Inputs are
  checked when the job is queued; the model's requirements and the cost when it runs. `electronic.compare` names its
  other models by file id. The result holds every prayoga-property-result, its JSON / CSV files and a zip.
* `GET /api/properties/registry`: families (installed, allowed by the plan), calculators with inputs and requirements,
  the plan's Properties limits. `POST /api/properties/check {model_file, calculations}`: the model summary, every
  calculator's issues for it, and each calculation's inputs and cost against the plan (refused: the reason and limit).
* Limits: `properties.enabled`, `properties.electronic.enabled` (Base and Advanced), `properties.geometric.enabled`
  (Advanced; was `skfitter.properties`), `properties.max_kpoints` (64 000 / 2 000 000; was
  `skfitter.max_property_kpoints`), `properties.max_matrix` (48 / 400 orbitals), `properties.max_sweep_points`
  (Fermi energies or temperatures of an AHC / SHC: 401 / 5001). The renamed values (plans, users' overrides, access
  requests) move with `entitlements.rename`; SKFitter's Wannier export uses the new keys, and an
  SKFitter illustrative project with Advanced resources is boosted for them.
* Model files the API reads (the calculation forms' check, the recipe check, NEGF's device view;
  `server/prayoga_server/model_files.py`): an **uploaded** model can be at most `PRAYOGA_MODEL_UPLOAD_MAX_MB` (20).
  A model made or imported on the server (a Wannier run, a fit, Modify model, a Wannier import, a copy of one) has no
  size limit: it is the server's own. What does limit a read is memory (about 8 × the file; the 393 MB EuMn2Bi2 O2
  model about 3 GB): a read that would not fit in `PRAYOGA_MODEL_LOAD_MAX_MB` (0, the default: half of the memory free
  at that moment - the container's limit or MemAvailable on Linux, GlobalMemoryStatusEx on Windows, vm_stat on macOS;
  4 GB when it cannot be found, which the message says) is refused with those numbers. A model is read once and kept (`PRAYOGA_MODEL_CACHE` models, 2), so
  the checks of a form do not read it again. The workers read the model without a size limit; running out of memory
  there gives a message with the model's size (reading) or its orbitals and cells (a calculation). The calculations'
  own limits are the plan's (`properties.max_matrix`, `properties.max_kpoints`) and WannierBerri's memory budget.

## Figures for downloads (v1.0, 11 Dec 2026)

Every plotted view of a result (curve, bands, map, lines; not tables, whose CSV is the result) is also drawn as a
figure: a PNG at 300 dpi for sharing and an SVG (text kept as text) for papers, named as its CSV
(`1_optical_kubo_1_re_absorptive_diagonal.png`). They are drawn with matplotlib from the result's views
(`prayoga_core.figures`, the same for every product), not from the page: the same title, axis labels with units,
legend and series as the web plot; a light theme with a different line style (and markers on short curves) for every
series, so a figure printed in grey stays readable; a footer line with the calculation, the recipe's name, the
model's hash and (on the server) the project and the run. Where they come out:

- the web: a run's **Download data (.zip)** (JSON + CSV, as before) and **Download figures (.zip)** (the PNG and SVG
  files; `result.figures_file`, `properties_figures.zip` in the project - so also in the project's zip);
- the command line: `python -m prayoga_properties.recipe run recipe.yaml --out results/ --figures`;
- Python: `P.save_result(r, "results/", figures=True)` (``footer=`` to set the line yourself).

Runs made before the figures (11 Dec 2026) show **Make figures** instead: the server draws them from the views kept
in the stored result - the same renderer, names and footer - and saves them with the run (`POST
/api/jobs/{id}/figures`; the run's `figures_possible` says whether it can), then "Download figures" appears. The same
button is on older SKFitter fits, DFT runs (from the kept bands XML, DOS, spin texture, potential files) and Wannier
runs (from the kept summary and band files). Older NEGF Transport runs keep "Download data" only: their plots were
drawn in the run and not kept as data to draw again (their data zip has the PNGs as they were drawn). A view that cannot be drawn is logged and skipped; the data
stand without it.

## On the web (phase M3c)

A **Properties** project (`web/src/pages/properties/`):

1. **Model** - the model step of NEGF Transport (an SKFitter fit, Wannier90 files or a model file; "Modify model" for
   Zeeman fields, exchange, Rashba, sublattice mass, on-site shifts and scissor), run as the project's own jobs `properties.model` and
   `properties.modify`; `GET /api/properties/fits` lists the fits.
2. **Properties** - the family (installed ones; the others are listed as coming), the calculators (those the model
   does not qualify for are greyed, with the reason and the fix in a tooltip), the help and formula, the form generated
   from the calculator's inputs (advanced ones folded), and the cost against the plan from `/properties/check` (k-points,
   orbitals, an estimated time; a refusal and its limit). Results: curves (totals, per-band series, ticks of the path,
   a second axis for sheet values), bands (fat bands by element / atom / l / orbital, ⟨σz⟩ colours, comparison
   overlays), k-plane maps (symmetric colour scale, zone outline), tables; the summary, warnings and notes; the files.

Formulas are typeset with KaTeX (`web/src/components/Formula.tsx`, loaded on first use as a separate chunk; readable
Unicode text from `prettyFormula` until it has loaded or if it cannot load). Every calculator declares a formula; a web
test typesets all of them with `throwOnError`.

## From SKFitter (phase M3f)

SKFitter's step 4 is now "Export & properties": the Wannier90 export with its band check stays there;
Berry curvature, spin Berry curvature, Wilson loops, Chern numbers, AHC and SHC are computed here (new
`skfitter.properties` specs of those kinds are refused with a pointer; runs made before stay viewable).

* "Open in Properties →" on the fit result and "Properties of this model →" on step 4 call `POST
  /api/properties/continue {fit_job}`: a new Properties project, its `properties.model` job queued from the fit.
* A fit made in the user's copy of a Tight Binding illustrative project **continues the example** ("Continue in
  Properties →"): `example.json properties_continue` - `{what, calculations: [{calculator, inputs}]}` - fills in the
  calculations (shown as numbered buttons above the families, inputs set) and the project records
  `settings.continued_from` (server-only), so it keeps the example's "Advanced plan" resources (the Base plan has no
  Berry-phase family). `server/tests/test_examples.py` checks that each example's calculations ask for the same
  settings as the step-4 boxes they replace.
* The bands below E_F ("occupied", `n_occupied` = 0) are counted with the kernel's eigenvalues on the whole mesh
  (count_valence's rule; 26 s → 0.1 s for bcc Fe with SOC).

## Illustrative projects (phase M3g)

"Properties - Illustrative Projects" (`examples/properties/props-<id>/`; see examples/README.md): thirteen
ready-made projects (fifteen since M3h) - textbook models with their variations (Haldane, Kane-Mele, graphene with fields, MoS₂ three
band, cubic s band) and the fits of the Tight Binding illustrative projects carried on here. Opening one gives a project
whose calculations are set up (numbered step buttons with what to look for); "Try this" makes a new one with the
model or a calculation changed.

**Textbook model** source of the Model step: `prayoga_tb.textbook.CATALOGUE` (parameters with labels, defaults, units,
ranges; `GET /api/properties/textbook`), built by `properties.model {"textbook": {name, params}}`
(`textbook.build`, checked by `textbook.check`).

## Graphene with Rashba: the quantum anomalous Hall effect (phase M3h)

A complete Quantum ESPRESSO → SKFitter → Properties project that completes the graphene family (graphene-soc shows
the SHC; this one the AHC).

* **DFT** (`tools/qe_2d/run_qe_2d.sh graphene_efield`): graphene with SOC in a perpendicular sawtooth field
  (0.3 V/Å). At K the four Dirac levels sit at −34, −1, +2, +32 μeV (0 V/Å: −5, −4, +4, +5 μeV), so λ_R ≈ 11 μeV
  (3.7 μeV per V/nm; Gmitra et al. find about 5).
* **Tight Binding project** `graphene-rashba` (s + p with SOC, λ(C, p) fixed at 8.2 meV). The fit's Rashba is μeV,
  too small to show anything; *Continue in Properties* carries `properties_continue.modifiers` (Rashba 0.1 eV,
  exchange 0.2 eV along z), which a banner applies with `properties.modify` ("Apply these changes").
* **Modifiers** (`prayoga_tb.modifiers`, both make the model spinful):
  * `exchange` - `{energy, direction, element?, sites?, orbitals?}`: + E n·σ on the selected orbitals (a
    ferromagnetic substrate's proximity exchange).
  * `rashba` - `{lam, orbitals = ["pz"], element?}`: i λ_R (σ × d̂)_z on the nearest-neighbour bonds between the
    selected orbitals (the distance is found from the bonds and recorded). At K the Dirac states go to 0, 0, ±3λ_R.
* **Physics** (Qiao et al., PRB 82, 161414, 2010): Rashba + exchange open a gap at K and K′ with the same Chern
  number +1 each: C = +2, σ_xy = −2 e²/h (σ = −C e²/h). With λ_R = 0.1, E = 0.2 eV: gap 0.23-0.25 eV, the AHC plateau
  −2.00 e²/h across ±0.1 eV. Reversed exchange gives C = −2, in-plane exchange C = 0, either term alone σ = 0.
* **Properties examples**: `props-graphene-qah` (textbook graphene; tries: reverse, in-plane, no Rashba, no
  exchange, strong Rashba) and `props-graphene-rashba` (the fit; tries: the DFT-sized λ_R - C = 2 on the mesh but a
  μeV gap - weaker couplings, no exchange, reversed).
* Web: "Modify model" has Exchange and Rashba cards.

## Engines (phase M3e; WannierBerri's routes tb and w90)

Every calculator runs on the native (numpy) engine. `geometric.berry_curvature` (path and map), `geometric.ahc`,
`geometric.shc` and `geometric.spin_berry` can also run on **WannierBerri**:

```python
P.run(model, "geometric.ahc", {"mesh": [60, 60, 1]}, engine="wannierberri")
P.run(model, "geometric.shc", {"mesh": [40, 40, 40], "spin_current": "auto"}, engine="wannierberri", w90=w90)
P.registry()["engines"]      # {"native": {ok, ...}, "wannierberri": {ok, title, version, flavour, message, driver}}
```

### WannierBerri runs as a separate program (prayoga-wb)

WannierBerri is GPL-2.0-only and is not imported into PRAYOGA (AGPL-3.0-or-later; docs/LICENSES.md). Every WannierBerri call runs in **prayoga-wb** (`wbdriver/`, GPL-2.0-or-later), which PRAYOGA starts as
`python -m prayoga_wb serve`: one per worker process, started on first use and reused by the next jobs. The two
exchange JSON messages and files only. Results record the driver's version in `engine_info.driver`.

* Install it next to prayoga-core: `pip install ./wbdriver` (from a checkout; `pip install prayoga-wb` once released).
  It brings WannierBerri 26.x with numba and fortio, and not irrep or ray (docs/LICENSES.md, "WannierBerri boundary");
  prayoga-core itself does not depend on WannierBerri. A source checkout also finds the repository's `wbdriver/`
  without installing it, but WannierBerri must then be installed in that Python (or in another one named by
  `PRAYOGA_WB_PYTHON`). An environment installed before this change has WannierBerri 1.8 and an old prayoga-core
  that lists it: `pip install ".[test]" ./wbdriver` again (Python 3.11 or newer).
* A cancelled job (or one at its time limit) stops the driver's request within about a second; a driver that does not
  stop within 10 s is killed with its process group, and the next job starts a new one. A driver killed mid-run (out of
  memory) fails that calculation with "The WannierBerri driver stopped (...)"; the worker keeps running.
* Settings: `PRAYOGA_WB_KEEP` (loaded systems kept between jobs, default 1; 0 frees each one at once - a kept O2 V4
  system holds about 4 GB), `PRAYOGA_WB_IDLE_S` (an idle driver exits after this many seconds, default 900),
  `PRAYOGA_WB_LOG_DIR` (where WannierBerri's own output goes, `prayoga-wb-<pid>.log`; default the temporary folder),
  `PRAYOGA_WB_PYTHON` (another interpreter or venv for the driver), `PRAYOGA_WB_MEMORY_GB` (the memory budget, as
  before), `PRAYOGA_WB_THREADS` (BLAS / OpenMP threads of each driver, i.e. of each WannierBerri job; default 1, so
  that WORKER_CONCURRENCY jobs use as many cores; more speeds up the basis rotations; 0 passes this process's
  OMP / OPENBLAS / MKL_NUM_THREADS on unchanged; both Docker stacks pass `WB_THREADS` with default 2, the server image's
  own thread setting, with which the WannierBerri reference results so far were computed; keep `WB_THREADS` ×
  `WORKER_CONCURRENCY` ≤ the worker's cores), `PRAYOGA_WB_EINSUM` (`numpy`,
  the default, or `wannierberri`; below). The local stack passes them as `WB_THREADS` / `WB_EINSUM`.
* **The einsum path (26 Nov 2026).** WannierBerri 26.x does its basis rotations through opt_einsum, which for these
  k-batched contractions falls back to a single-core loop: an O2 V4 SHC took 7332 s with 26.11 against 1591 s with
  1.8 at the same batch, with identical results. prayoga-wb puts back 1.8's way for the large contractions - numpy's
  contraction path, run as batched matrix products (BLAS) - and keeps 26.x's own call for the small ones
  (`prayoga_wb.einsum`). Each contraction equals WannierBerri's own to rounding (~1e-14); a refined run picks the
  batches with the largest values, and where two are equal up to rounding (symmetry-equivalent batches at the cut)
  the pick, and so a refined total, can differ slightly from 26.x's own, as between 1.8 and 26.x. The BLAS thread
  count does the same (checked 26 Nov: the Haldane AHC with kT 0.05 and 3 refinement levels is 95.40 on one thread and
  94.57 on four at E = 0, with the shim on or off alike; the shim itself changes nothing there, as the Haldane
  contractions are all below the threshold): refined values at such ties depend on `PRAYOGA_WB_THREADS` at the ~1%
  level; unrefined values and values away from ties agree to rounding. Every result records
  it (`engine_info.einsum`: `numpy path`, or `WannierBerri default` when switched off with `PRAYOGA_WB_EINSUM=wannierberri`
  or when a WannierBerri release has changed the internals - then the driver runs unpatched) and the driver's threads
  (`engine_info.threads`).
* There is no other way: PRAYOGA's earlier in-process engine was removed once the two had agreed bit for bit on every
  calculation (step 6, 28 Nov 2026; `PRAYOGA_WB_BACKEND=inprocess` is refused with the reason). The numbers of that
  comparison are regression data (`tests/test_wb_regression.py`): textbook models through the calculators and the
  driver, bcc Fe from real Wannier90 files (`PRAYOGA_WB_FE_W90`), and, opt-in and slow, the EuMn2Bi2 numbers
  (`PRAYOGA_EUMN2BI2_O0_W90`, `PRAYOGA_EUMN2BI2_O2V4_W90`). Symmetrisation (`wb_symmetrize`) is off in this version
  (irrep's licence; see `wb_symmetrize` below).

### kT = 0 on an uneven Fermi-energy grid (fixed 24 Nov 2026; audit of older jobs)

WannierBerri's Fermi-sea calculators without tetrahedra (AHC, SHC) take the Fermi energies as evenly spaced: they bin
each state at ceil((E − E0) / dE) with dE = E1 − E0. Releases up to 26.10 do not check; 26.11 refuses an uneven list.
Properties add E_F = 0 to the energy grid (`linspace(min, max, n)` and 0), so the list is uneven whenever 0 is not a
point of the linspace - the default −2 … 2 eV with n = 200 is such a grid. At kT = 0 every value from the first
irregular point on then belonged to another energy (on the default grid: one step, 0.02 eV, above E_F; up to 13 % of
the largest σ on a Haldane model). Both engines now run such a list on the coarsest even grid that holds every point
and read the asked points back. Runs with kT > 0 were never affected (they sum on an even fine grid), nor were the
native engine and postw90.

Exposed before the fix: every WannierBerri AHC / SHC of the old engine (7 Oct - 8 Nov 2026, until commit 44a93fc6 it
ran T = 0 whatever kT said) and later WannierBerri runs with kT = 0. `tools/wb_audit/kt0_uneven_grids.py` lists such
jobs on a server, read-only, with each grid and a verdict (affected / not affected / check) taken from what the job
ran (the energies in its result, `engine_info.kT`), and the first wrong energy; tools/wb_audit/README.md gives the
`docker compose ... cp` / `exec -T api python -u` lines for the live server and the local stacks. Rerun the affected ones.

### The k-mesh asked is the k-mesh run (fixed 25 Nov 2026)

WannierBerri evaluates a mesh in FFT batches. Left to itself (`autoNK`) it rounds the mesh to whole batches of at
least its recommended grid (the span of the model's R vectors, or for a cached w90 system the run's mp_grid in
`prayoga_nkfft_recommended.json`): a 6×6×3 mesh of the EuMn2Bi2 O0 model (R span 13×13×5) became one 13×13×5 batch,
a 7×7×1 mesh of a 3×3 supercell became 8×8×1. The engines took that choice whenever its batch fitted the memory
budget - on Windows and macOS, where the budget was not measured, always - and before eba989c the memory planner
itself could move to "the nearest mesh made of such batches" (52×52×10 or 45×45×12 for 48×48×12). Results
recorded the mesh used (summary "k-mesh", `data.nk`, `engine_info.memory.mesh`, a note), but the WannierBerri-native
comparison ran native on the asked mesh.

Now both engines use only FFT batches that divide the asked mesh (without refinement any batch size is exact:
WannierBerri folds the R vectors onto its FFT grid; with refinement see the next section), check the grid before running and refuse one on another mesh, and read the memory budget
on Windows and macOS too. A comparison (`wb_compare`: native, terms, symmetry) records both meshes
(`engine_info.compare.mesh`, `mesh_other`, `same_mesh`) and says "on the same N×N×N mesh" in the summary. To find
older results on another mesh, compare `inputs.mesh` with `data.nk` in the result JSON.

### Refined results depend on the FFT batch (`wb_fft_batch`, 26 Nov 2026)

With adaptive refinement, a WannierBerri result depends on the FFT batch at the level of a few S/cm: WannierBerri
refines its NKdiv points, each one a whole shifted batch of NKFFT k-points, so another split of the same mesh refines
other points. EuMn2Bi2 O2 σ_yz (48×48×12, three levels): 16×16×6 batches give −57.1 S/cm at E_F, 8×8×3 give −58.4
(1.3 S/cm), RMS 2 S/cm within ±0.5 eV, up to 18 S/cm at peaks - the same on WannierBerri 1.8 and 26.11 for the same
batch. Unrefined results do not depend on the batch. So for refined runs the batch is part of the calculation:
`wb_fft_batch` (three counts that divide the mesh) pins it, and without it the engine takes WannierBerri's own choice
from the system's recommended grid (the run's k-grid when the cache saved it, else the span of the R vectors); either
is refused, never changed, when it does not divide the mesh, breaks a symmetrised system's symmetry or does not fit the
memory. Unrefined runs keep the memory planner. Every result records the batch, the number of batches, the rule and
the recommended grid (`engine_info.memory.batch`, `batches`, `batch_rule`, `recommended_grid`); recipe export writes the
batch of a refined run as `wb_fft_batch`, a refined comparison (`wb_compare` terms or symmetry) runs both sides on the
main run's batch and records `compare.batch`, `batch_other`, `same_batch`. Compare refined results, and apply ±1
regression tolerances, only at the same batch.

When a batch does not fit, the refusal says what would make it fit (27 Nov 2026). The budget is the smaller of the
worker's limit less what it uses (the loaded system included) and the machine's available memory, × 0.85. If the
limit binds, it names a limit above the current one (`WORKER_MEMORY=<n>g`); if the machine binds (on Docker Desktop:
the VM's memory, less what else runs), it says so instead - a larger `WORKER_MEMORY` would not help. For a pinned or
refined batch it also names the largest batch dividing the mesh that fits now (as a suggestion only: another batch
can change a refined result).

Which batches the refinement chose is recorded too (prayoga-wb, 26 Nov 2026): `engine_info.refined_batches` lists every
K-point (whole FFT batch) WannierBerri divided - `after_iteration` (0 = after the unrefined pass), `level`, `shift` and
`size` (reduced coordinates; the batch's k-points are (j + K) / nkfft mod 1, an FFT grid over the zone shifted by
`shift`), `nkfft`, `K` / `dK` as WannierBerri keeps them, and `max`, the contribution that chose it.
`engine_info.refined_record` says "recorded", or why not (a WannierBerri release with other internals: the run is
unchanged, only the record is missing). The choice depends on everything that moves the contributions - the
degeneracy threshold, the batch, the thread count - so two refined runs can refine different parts of the zone; the
record shows where.

A w90 cache that cannot be read - no `done` marker, or no saved k-grid (`prayoga_nkfft_recommended.json`, caches
built before eba989c) - is no longer deleted: it is renamed `<cache>.stale-<UTC time>` (the newest one kept, not counted
against the worker's WB_CACHE_KEEP, removed with its cache) and rebuilt; the new cache's `prayoga_rebuilt.json` and every
result read from it say so (`engine_info.cache`: `cached`, `built_by`, `rebuilt` {reason, old_copy, at}), and the job
that rebuilt it adds a note.

### Two routes, chosen and recorded (`wb_route`: auto | tb | w90)

* **tb** - the model as a Wannier90 `_tb.dat` + `_centres.xyz`, read by prayoga-wb through its version shim `prayoga_wb.compat`
  (WannierBerri 1.5-1.6, 1.7 - which reports "1.8.0" - and 26.x). Any model; the exact form of a Slater-Koster or
  textbook model. An orthogonal model's H(R) is written exactly; a non-orthogonal model's Löwdin H is sampled on a
  k-mesh and Fourier transformed (the result notes the mesh and the band error). The position operator is diagonal
  at the orbital centres (the native gauge). For spin, the model's own σ(R) at every R goes in as SS_R with the
  "simple" spin current ½{σ, v}: the same as native, which `wb_compare: native` checks.
* **w90** - a model from a Wannier run that kept its postw90 files (recipe `postw90.keep_files`): WannierBerri's
  System_w90 from the run's .chk, .eig, .mmn (+ .spn, + .sHu / .sIu), with the full position matrices and Qiao's or
  Ryoo's spin current. The default when the files exist; `w90` is the dict the server passes (`P.run(..., w90=)`:
  {zip or dir, seed, efermi, spin, ryoo, cache, symmetry, unusable}).
* auto falls back to tb, with a warning naming the approximation, when the run kept no files, the files have no .spn
  (SHC, spin Berry curvature), the run is collinear (postw90's DOS and Boltzmann transport take it), or the project's model is not byte for byte the run's own
  (modified, or made again with a hopping cut-off). Asking for w90 then is refused with the reason. A model not from
  a Wannier run goes to tb silently.

### Inputs (the native ones, with the same meaning)

* Energies, mesh, kT, degeneracy threshold (`degen_thresh`, passed to WannierBerri; EuMn2Bi2's P·T pairs split by a
  few meV need ~0.01 eV) and the adaptive refinement (`refine` → WannierBerri's `adpt_num_iter` = `refine_levels`).
* kT: WannierBerri sums at T = 0 on an energy grid of spacing kT/100 (at least kT/20; at most 20001 points over
  ±10 kT beyond the asked range), convolved here with -df/dE. Exact at kT = 0; within ~1e-4 of native at kT > 0.
* `spin_current` (w90): auto = Ryoo when the run kept the .sHu / .sIu, else Qiao; qiao is allowed on a run with the
  Ryoo files (like-for-like comparisons with postw90.x, which has only Qiao); ryoo without them is refused
  (pw2wannier90 writes them only with norm-conserving pseudopotentials).
* `wb_symmetrize` (auto | off). **Not applied in PRAYOGA v1.0** (24 Nov 2026): WannierBerri's symmetrisation uses
  irrep (GPL-3.0), which cannot be combined with WannierBerri (GPL-2.0-only) in one program (docs/LICENSES.md). One
  switch, `properties/prayoga_properties/engines/wb_symmetry.py` (`AVAILABLE`), turns it back on if the licences
  change; until then `auto` (the default, also in old recipes and saved projects) runs unsymmetrised and says why in
  `engine_info.symmetry_note` and the result's note, `on` is refused with that reason, and `wb_compare: symmetry`
  runs the plain calculation with a warning. What follows describes the symmetrisation with the switch on.
  WannierBerri 1.8's real-space symmetrisation (System_R.symmetrize, no .dmn needed)
  from the run's projections, atoms and starting magnetic moments (QE's starting_magnetization with angle1 / angle2)
  and SOC (`engines.wannierberri.symmetry_from_recipes`). There is no `on`: `auto` symmetrises when the run carries
  its DFT input (the QE recipe or scf.in, as Wannier runs made here and imported runs with `dft/scf.in` do) and the
  route is w90, and otherwise runs unsymmetrised; the result's details say which happened (`engine_info.symmetrised`,
  `group`, `symmetry_note` with the reason, and the note "symmetrised (group)" or "not symmetrised"). `off` never
  symmetrises.
  * The atoms go to WannierBerri by **element** (Eu, Mn, Bi), the moments telling the sublattices apart. WannierBerri
    maps an atom only onto atoms of the same name, so the QE labels (Eu1 / Eu2) would forbid every operation that
    exchanges them: for EuMn2Bi2 O0 that leaves 6 operations without inversion or P·T; by element there are 12, with
    P·T, which is what removes the leftover P·T-breaking AHC.
  * Projections by element and expert lines (`projections.expert`, e.g. "Eu1:d;f") are both read; each line's
    orbitals in Wannier90's order (by l). Wannier90 orders the functions by projection line, each line covering its
    label's atoms in file order; when that is not the element-grouped order (O3: Mn1 on the 3rd and 6th atoms) the
    functions are reordered for WannierBerri first (observables do not depend on the order). Refused, with the reason
    in the result, when an element's atoms carry different orbitals, not all of them are projected, or a line uses
    a site by position, rotated local axes (z= / x=) or the l= / mr= syntax.
  * Spinors are taken as interlaced (up, down per orbital: Wannier90 with QE), recorded as `spinor_order`.
  * The group comes from the starting moments. The DFT run's converged moments (its pw.x output: the last
    "atom number N ... magnetization" blocks, or "Magnetic moment per site" for collinear runs) are read by the
    worker and checked: `engine_info.symmetry.moments` has the final moments and the angle each turned from its
    starting direction; a warning when any turned more than 5° (moments below 0.1 μB have no direction to check)
    or an atom carries a moment that was not set at the start.
  * Recorded: symmetrised yes / no with the reason, the group (operations, how many with time reversal, whether it
    has P and P·T), whether the functions were reordered, the projections used. WannierBerri warns that symmetrising
    the Qiao matrices SR / SHR is "not tested".
* `wb_compare`: native (native vs WannierBerri tb: a code check, equal to numerical accuracy), terms (WannierBerri tb
  vs w90: the size of the position-matrix and spin-current terms) or symmetry (w90 symmetrised vs not: the part of
  the model that breaks its magnetic group - on EuMn2Bi2 O0 the P·T artefact, e.g. the leftover AHC); the second
  curve and the max |difference| go into the result.
* E_F: the model's energies are relative to its `efermi` (the run's E_F); the w90 route adds that to the grid. A
  charge-neutral E_F is a separate offset on top.
* use_ws_distance: System_w90 always applies the Wigner-Seitz shifts; a run with use_ws_distance = false gets a warning.

### The symmetry check of an unsymmetrised AHC / SHC (28 Nov 2026)

With symmetrisation off (all of v1.0), every w90-route AHC and SHC is checked against the run's magnetic point group,
so that a component the crystal forbids, and that the Wannier model or the k grid produced anyway, is visible.
`engines/wb_diagnostics.py`; no irrep.

* **Group**: spglib `get_magnetic_symmetry` on the cell (the Wannier run's lattice), the atoms by element and the
  moments as axial vectors; symprec 1e-3 Å, mag_symprec 0.05 μB (moments equal within 0.05 μB count as equal).
  The moments are the DFT run's converged ones (`final_moments`, read from its pw.x output) when the run has them,
  else the starting moments; `moments_from` says which. When both exist and give different groups, both are
  reported (`other_group`, with its forbidden components) and the summary says they differ.
* **Rules** (R the Cartesian rotation, primed = combined with time reversal):
  * AHC, an axial vector odd under time reversal: σ → (−1 if primed) det R · R σ.
  * SHC: the intrinsic (Fermi-sea, time-reversal-even) spin Hall conductivity, σ^s_αβ → det R · R_αα' R_ββ' R_ss'
    σ^s'_α'β', primed operations acting as unprimed ones, no exchange of current and field. **Assumption, stated in
    the result:** a T-odd part (the magnetic spin Hall effect, a Fermi-surface term) is not covered; WannierBerri's
    static SHC is the Fermi-sea term.
  * The projector P is the average of these over the group; a component is forbidden when its row of P is zero
    (1e-6). Reported: the allowed and forbidden components, the largest |forbidden| over the energy grid with its
    component and energy, the same at E_F, the residual |σ − Pσ| (what is not invariant, forbidden or not), all next
    to the allowed scale (the largest |allowed| component on the grid).
* **Validation** (28 Nov 2026):
  * EuMn2Bi2 O0 / O1 / O3 SHC (real runs, |E| ≤ 0.5 eV): largest forbidden 3.4 / 1.0 / 2.6 (ħ/e) S/cm against an
    allowed scale of 207 / 217 / 128 under this rule. Exchanging current and field leaves a residual of the whole
    tensor; a T-odd rule forbids all 27 components (O0) or leaves 10-26 near E_F. O0 gives the ten components (four
    numbers) of the symmetrised O0 run of 13 Nov. Final and starting moments give the same groups for O0, O1, O3.
  * EuMn2Bi2 O2 (moments along x: the group is m_x, 13 SHC components allowed, 14 forbidden, AHC σ_yz only): at the
    1e-3 Fermi-sea tolerance σ^z_zz reaches 138 at −0.31 eV and 169 at −0.44 eV (flagged); at 1e-2, ≤ ~13.
  * fcc Pt (time reversal): AHC all forbidden; SHC the six components σ^z_xy = −σ^z_yx = σ^x_yz = ... (one number).
  * bcc Fe magnetised along z (4/mm'm', 16 operations, 8 primed - the group WannierBerri's own tests impose): AHC
    σ_xy only. WannierBerri's Fe test files (Wannier functions from a 3×3×3 grid) give an unsymmetrised σ_zx of
    −600 S/cm, which WannierBerri's symmetrisation with the same group sets to 0: flagged (opt-in test,
    `PRAYOGA_WB_FE_W90`).
* **Where**: `engine_info.symmetry_check` (group, moments_from, tolerances, rule, assumption, allowed, forbidden,
  max_forbidden {value, component, efermi}, at_fermi, residual, ratio, flagged, other_group); summary rows
  "symmetry check: ..."; a warning (`flagged`) when, **within the window** - |E − E_F| ≤ `wb_symmetry_window` (default
  0.5 eV) and the energies in `wb_symmetry_energies` (a recipe adds its checks' energies) - the largest forbidden value
  or residual is over 10 % of the window's allowed scale and over 10 in the result's unit (S/cm, (ħ/e) S/cm). The floor
  matters when the group forbids every component (AHC under P·T). Outside the window the same test gives a note, not a
  warning: far from E_F the unsymmetrised Fermi-sea sum is noisier (EuMn2Bi2 O0 AHC at aa04415, Windows stack: 0.4 S/cm
  at E_F, 5.9 within ±0.5 eV, −31.4 at −1.49 eV, the grid's edge - not flagged, a note; O2 SHC at 1e-3: σ^z_zz 169 at
  −0.44 eV inside the window - flagged). Recorded: window {half_width_eV, energies_eV, points}, in_window /
  outside_window {worst, component, value, efermi, allowed_scale, ratio}, note_outside, flag_rule; the per-energy
  values in `data.symmetry_check` (forbidden_max, residual, allowed_scale per energy; forbidden_max_all,
  residual_all, forbidden_max_window, residual_window); the web result view (a "Symmetry check" panel). The tb route is not checked (the model has no
  structure with moments), and says so (`why_not`). Symmetrised results are not checked.
* **Recipe checks**: kind `symmetry`, a bound on a `symmetry_check.*` quantity, written as value 0 with `abs`:

  ```yaml
  checks:
    - {quantity: symmetry_check.forbidden_max_window, value: 0, abs: 10, kind: symmetry}
    - {quantity: symmetry_check.forbidden_max_all, value: 0, abs: 40, kind: symmetry}
    - {quantity: symmetry_check.forbidden_max, at: {efermi: 0.0}, value: 0, abs: 2, kind: symmetry}
  ```

### Output

* Units S/cm (AHC) and (ħ/e) S/cm (SHC; tensor index order [current α, field β, spin s], sign checked against native
  and postw90.x). The SHC result keeps the full 3×3×3 tensor (`data.tensor`) besides the asked component.
* `engine_info` in the result file: WannierBerri version, route, spin-current type, symmetrised / group, refinement,
  degeneracy threshold, kT and its method, the E_F shift, the run's files (job, seed, zip id), the comparison.
* AHC: WannierBerri's unit (S/m in recent releases, S/cm in old ones) is read from `wannierberri.factors.factor_ahc`.

### Running it

* The built System_w90 is cached (save_npz) per postw90 zip under `<work root>/wb_cache/<file id>` (the 4 most
  recent kept; built aside and renamed, so two jobs never share a half-written one); the zip is downloaded only when
  its system is not cached.
* A run cannot be stopped once WannierBerri has started (between Berry-curvature chunks it can). Its start-up
  (~2.5 s) is in the cost estimate. Calls are serialised per process, and the working directory is never changed.
* Server: a calculation may carry `"engine": "wannierberri"`; the job's `prepare` looks up the Wannier run behind the
  model file (properties.model's `wannier_run`, through modify / model jobs) and adds `_w90` (never taken from the
  user). Web: the Engine selector, and the new inputs under the advanced ones.

### postw90.x as an engine (`engine: "postw90"`)

* postw90.x (Wannier90 3.1) on the Wannier run's own postw90 files: the w90 route only (refused with the reason
  otherwise). The .chk must come from the same Wannier90 build, so on the server the job goes to the Quantum
  ESPRESSO worker's queue (`route_calculations`: "qe") and runs the postw90.x next to the wannier90.x that made the
  run (qe_bin_dir; under the MPI launcher on qe_processes for an MPI build). Refused where the server has no QE
  worker; the registry shows it so. The job waits behind the QE runs of that queue.
* `engines/postw90.py`: the run's .win with the keywords of postw90 tasks replaced (its blocks kept), berry_task ahc
  (all three components in one run) or eval_shc (one run per component (α, β, s); a spin axis n takes the
  components it needs), berry_kmesh = the mesh, the Fermi energies absolute (the model's E_F added) as a
  fermi_energy_min/max/step scan.
* Same inputs as the other engines where postw90 has them: kT as for WannierBerri (T = 0 on a kT/100 grid convolved
  here); the SHC's Kubo smearing fixed at 1e-4 eV (postw90's default is adaptive, i.e. mesh-dependent); no
  degeneracy threshold (postw90 has none), no adaptive refinement, no symmetrisation, Qiao's spin current only
  (ryoo refused). All recorded in engine_info (engine postw90, runs, kubo_smearing_eV, ...).
* It can be stopped at any time (the program is killed). Cost: ~0.03 s (AHC) / 0.17 s (SHC, per component) per
  k-point for 18 functions on a 10^3 Wannierisation, × (D/18)².
* Tests: a stand-in postw90.x (`tests/test_properties_postw90.py`: the .win, the grid, kT, components, cancel,
  refusals; the server's queue and availability); the real one gives postw90.x's own AHC (spinor Fe, slow), and on a
  converged Pt run (PRAYOGA_PT_W90_DIR) equals WannierBerri-Qiao within 1% on 10^3.

### The rest of postw90 (kpath, kslice, dos, kubo, BoltzWann)

| postw90 module | calculator (engine `postw90`) | what it returns |
| --- | --- | --- |
| kpath, kpath_task = bands | `electronic.bands` | the bands on Wannier90's points of the same path (no weights) |
| kpath, curv | `geometric.berry_curvature` (path) | Ω of the states below E_F, summed (postw90 writes -Ω: the sign is turned back) |
| kpath, shc | `geometric.spin_berry` (path) | Ω^s of the states below E_F, summed; Qiao, fixed Kubo smearing; one run per spin component |
| kslice, curv / shc | `geometric.berry_curvature` / `geometric.spin_berry` (map) | the same on the k-plane map's grid |
| kslice, fermi_lines | `electronic.fermi_lines` | the band energies on the plane, contoured here |
| dos | `electronic.dos` | total DOS: Gaussian σ (Wannier90's width √2σ; its own grid ≤ width/2, as it bins below 2 bins) or its adaptive smearing in place of tetrahedra; no projections |
| berry_task = kubo | `optical.kubo` (postw90 only) | σ^S_ab (xx yy zz xy xz yz) and σ^A_ab (yz zx xy), complex, S/cm; JDOS; adaptive or fixed η |
| boltzwann | `boltzmann.transport` (engine postw90; native is the default) | σ (S/m), S (V/K → μV/K), K (W/m/K) tensors on μ × T; temperatures evenly spaced |

* Paths: `engines.postw90.w90_path` turns the Properties path into Wannier90's kpoint_path and makes its points
  exactly as Wannier90 3.1 does (k_path_get_points: kpath_num_points = the first segment's length / dk, the others in
  proportion; a jump adds no length), so the curves and ticks line up with postw90's output.
* Maps: `slice_points` puts the map's grid ((k1, k2) in [-1/2, 1/2) at k3) into kslice (corner, b1, b2, 2D mesh; its
  (n+1)² points, n² of them kept). Berry and spin-Berry maps need a layer cell, as natively; Fermi lines do not.
* The path and map calculators on postw90 give the Fermi-sea sums only (postw90 has no per-band curvature) and record
  that in their notes; kT and the band selection are not applied there.
* `optical.kubo` has postw90 as its only engine: a job need not name it (the server and the runner take the
  calculator's first engine), and it needs a Wannier model whose run kept its postw90 files. `boltzmann.transport`
  runs natively (any model) unless the job names the postw90 engine (then it needs those files too).
  Plan switches `properties.optical.enabled`, `properties.boltzmann.enabled` (advanced plan); job kinds
  `properties.optical`, `properties.boltzmann`; the QE worker's queue.
* Collinear runs (two spinless channels, `<seed>_up` and `<seed>_dn`; the server's `w90` carries `collinear` and
  `seeds`): `electronic.dos` and `boltzmann.transport` on postw90 run each channel with `num_elec_per_state = 1` and
  add them (`engines.postw90.CollinearSession`). The DOS, σ, σS (`_sigmas.dat`) and K add; S = −σ⁻¹ (σS) of the
  sums, BoltzWann's own formula (the σ-weighted mean of the channels' S tensors). Both also give the channels (DOS up
  / down; σ per channel at the last T). Checked on a collinear bcc Fe run (4³, 9 functions per channel): −σ⁻¹ (σS)
  = postw90's own S to 1e-14, one electron per state halves σ exactly, and the DOS = native's on the same model to
  0.2%. `optical.kubo` (issue 40) adds the channels too: σ^S, σ^A and the JDOS, each channel's kept in the data and
  in two views (Re σ_av and JDOS per channel), and σ^A per channel reported as a check (`engine_info.sigma_A_check`,
  a warning above 1e-3 of σ^S: a spinless channel has time-reversal symmetry). Spin factor, measured with postw90.x
  3.1.0 on silicon sp3 (tests/test_kubo_collinear_real.py): with `num_elec_per_state = 1` postw90 halves its DOS and
  BoltzWann σ but not its kubo σ or JDOS (a spinless run's kubo always counts two electrons per state; the JDOS
  integrates to about 2 × N_occ × N_empty / V, per Å³), so each channel's kubo output is halved before the sum - two
  identical channels then give the spinless run's σ and JDOS exactly. The other postw90 calculations and
  WannierBerri's w90 route still take spinor runs only (refused, or auto falls back to tb, with the reason).
* New native pieces: `geometric.spin_berry` map mode (native and WannierBerri) and `electronic.fermi_lines`.
* Web: a "lines" view (Fermi lines: one colour per band, the zone outline and the reciprocal cell), the postw90 note
  for the postw90-only calculators.
* Checked on the converged Pt run: postw90's bands on its path points equal WannierBerri's w90 energies at
  `w90_path`'s points to 5e-7 eV (the points line up), and the native engine's to 0.06 eV (that model has no
  Wigner-Seitz shifts and a 1 meV hopping cut-off); DOS (Gaussian
  0.1 eV, 12³) within 0.6%, Fermi lines the same 18 lines of bands 6-11; Pt's σ (τ = 10 fs, 300 K) 5.3e6 S/m.

### Benchmark scripts (`tools/wannierberri_bench/`, through prayoga-wb)

* `compare_shc.py RUN_DIR SEED --efermi E [--ryoo] [--mesh 25]`: WannierBerri (Qiao, Ryoo) against postw90.x on the
  same files - the k-resolved Fermi-sea spin Berry curvature along a path (postw90's kpath_task = shc) and σ^z_xy at
  E_F on a mesh.
* `ahc_fe.py RUN_DIR fe --efermi E --mesh 60 --refine 2 [--qe-recipe ...] [--postw90 ...]`: bcc Fe's AHC
  (WannierBerri, symmetrised with the run's group; postw90.x) against Wang et al. 2006 (~750 S/cm).
* `wbdriver/tools/memory_probe.py` (part of prayoga-wb: it imports WannierBerri): the memory of one FFT batch for AHC
  and SHC on a cached w90 system - where prayoga-wb's `BATCH_ARRAYS` come from.
* Literature values are approximate in the scripts: check the paper before quoting.

### Agreement (tests)

* Native = WannierBerri tb: Haldane AHC to 1e-7 S/cm, Ω to 1e-10 Å²; SHC and spin Berry curvature exactly at kT = 0
  on a spinor model with off-site σ(R) (spin x and z), within 2e-4 at kT = 0.05 eV.
* WannierBerri w90 = postw90.x (spinor bcc Fe, 4^3 Wannierisation, the same files and 10^3 mesh): AHC within 0.3%.
  Qiao SHC: the symmetric part (σ^z_xy + σ^z_yx)/2 within 1%, the antisymmetric part - the one bcc Fe's magnetic group
  keeps - 5-8% apart on two runs. Symmetrised (before v1.0, in process), σ_yz = σ_zx = 0 and σ^z_xy = -σ^z_yx
  exactly.
* Pt, coarse (Wannier90's own test data, test-suite `testpostw90_pt_shc`: 4^3 Wannierisation; postw90.x here
  reproduces its benchmark to 1e-4): the k-resolved Fermi-sea spin Berry curvature along the tutorial path from
  WannierBerri-Qiao and postw90.x differs smoothly by 1-3%, and postw90 gives exactly 0 on Γ-X.
* Pt, converged (tutorial 29's inputs on its 10^3 mesh, with PseudoDojo's fully relativistic norm-conserving Pt in
  place of the tutorial's PAW one, so that the .sHu / .sIu can be written; 5s 5p excluded; total spread 26.2 Å²):
  * along the same path postw90.x and WannierBerri-Qiao agree to 0.15-0.2% (median; correlation 0.99999), Γ-X
    included; WannierBerri-Ryoo differs from both by ~3-4%;
  * σ^z_xy(E_F) on 25^3: WannierBerri-Qiao 2250 (T = 0), postw90.x 2257 (fixed smearing 1e-4 eV), WannierBerri-Ryoo
    2292 (ħ/e) S/cm; WannierBerri's σ^z_yx = -σ^z_xy exactly.
  * So the Fe and coarse-Pt gaps come from the coarse Wannierisations (where the two codes' handling of the
    long-range spin-current matrices differs), not from the method: on a converged model postw90.x is a sound
    cross-check of the Qiao route, and Ryoo vs Qiao (~2%) is the size of Qiao's approximation for Pt.
* A two-site antiferromagnet with P·T-breaking noise, symmetrised: AHC exactly 0, σ^z_xy = -σ^z_yx, σ^x_xy = 0. The
  EuMn2Bi2 O0 checks (P·T in the group, AHC 0, the -3m SHC pattern) run with `PRAYOGA_EUMN2BI2_O0_W90`.

## Conventions (written into every result)

* Energies in eV relative to the model's E_F; k in 1/Å (with 2π); Ω in Å²; Ω_z = Ω_xy.
* Bloch phases exp(i k·(R + c_j − c_i)) with the **orbital centres** c (SK orbitals on their atoms, Wannier functions on
  their own centres) — SKFitter's convention for SK models. Ω(k) depends on this choice; band energies, Chern numbers
  and conductivities do not (tested).
* Non-orthogonal models: the Löwdin-orthogonalised H; derivatives by central differences. Orthogonal models: analytic
  ∂H and ∂²H from H(R).
* The Bloch sum Σ_R w(R) e^{ik·R} X(R) is one matrix product, (n_k, n_R) @ (n_R, D²) (`Kernel._sums`): ~20× faster
  than the einsum it replaced on a 72-orbital, 729-R model (2.0 s → 0.09 s for 256 k, same to 1e-14).
  `Kernel.H_dH(k, dirs, spin)` gives H, ∂H along each direction and n·σ(k) from one phase matrix and one product
  (G0 shared), which the Kubo calculators use; a direction is a Cartesian index or any vector v
  (∂_v H = herm(i(G_v + Δ_v∘G0)), G_v = Σ_R (R·v) e^{ik·R} H(R), Δ_v = Σ_a v_a Δ_a). H, ∂H_x, ∂H_y and σ_z for
  256 k on that model: 9.9 s → 0.44 s.
* AHC σ_ab = −(e²/ħ)(1/V N_k) Σ f_n Ω_n,ab (S/cm, V the cell volume, vacuum included for a layer); SHC with
  J_a = ½{σ_s, ∂_a H}: σ = +(e²/ħ)(½)(1/V N_k) Σ f_n Ω^s_n ((ħ/e) S/cm). The same as SKFitter's step 4 and WannierBerri.
* **The spin operator** (`Kernel.spin(k, n)`, any Cartesian axis n: "x", "y", "z" or a vector, e.g. [1, 1, 1] for
  Mn3Ir's frame; the SHC and spin Berry inputs "Spin s" = "along n" with "Spin axis n"). Spinor Wannier models with
  their spin matrices (`TBModel.spin_matrices`, from the run's .spn): n·σ(k) = Σ_R n·σ(i, j, R) e^{ik·(R + c_j − c_i)},
  the same R list (cells where only σ is non-zero join it), orbital centres and `_sum` as H(k), so ½{σ, ∂H} stays in
  one gauge; the Wigner-Seitz degeneracies and images are in σ(R) exactly as in H(R) (the Wannier reader treats both
  alike). Only the axis asked for is built (one H-sized array, kept per axis). Other spinful models: the basis'
  σ (spin-up orbitals, then spin-down). A spinor Wannier model without σ(R) uses the basis' σ with a warning
  (approximate). Each result says which (`Kernel.spin_source`: wannier / basis / basis-approximate). Iron with
  spin-orbit coupling (the illustrative example): the lowest band at Γ has |⟨σ_z⟩| = 0.99 with σ(R), 0.58 with the
  basis' σ (the s functions mix spin); the SHC on the same mesh changes by 5-20 %. Still within the Wannier subspace
  and without the position matrices (the full Qiao / Ryoo treatment needs more matrices from the run: planned).
* Band colouring ⟨σ_z⟩: states closer than 1e-4 eV (Kramers pairs) show their group's mean, as SKFitter does for the
  Berry curvature (one state's spin in a degenerate pair is arbitrary). The SHC and spin curvature sums are gauge
  invariant and need no such rule.

## Layout

```
properties/prayoga_properties/
  core/        calculator base (Requires, Issue, Cost, Result), typed inputs, runner and result file, band selection
  services/    kspace (paths, meshes, planes, BZ, valleys), bloch (kernel: H, ∂H, ∂²H, eig cache, spin, groups),
               occupation, integrate (Gaussian, tetrahedra / triangles), units
  electronic/  bands, dos, edges, masses, compare
  geometric/   kubo (curvature, Fermi-sea sum with refinement), berry, topology (Wilson, Chern), hall (AHC, SHC)
  engines/     optional external engines: status, cost; wannierberri (the model as _tb.dat, a WannierBerri session)
```

Numpy and scipy only (no Kwant, no Qt; WannierBerri is optional). A family not built yet (`boltzmann`, `optical`, `magnetic`) is listed by
`P.families()` as not installed.

## Textbook models (`prayoga_tb.textbook`)

`haldane(t1, t2, phi, M)`, `kane_mele(t1, lam_so, lam_v)`, `cubic_s(t, a)` join `mos2_three_band()` and `atom()`.

## Tests

* `tests/test_properties.py` (12): registry and refusals, result files, kernel derivatives (SK, TB, off-centre
  orbitals, non-orthogonal), DOS sum rule, convention independence of the AHC, bands = eigenvalues, cubic-band mass
  ħ²/(2ta²), edges, model comparison, Haldane C = −1 with σ_xy = +e²/h, two-band Ω = +½ d̂·(∂x d̂ × ∂y d̂), Kane–Mele
  σ^z_xy = −e²/h per sheet, graphene Berry phase π.
* `tests/test_properties_wannier_spin.py` (7): σ(k) has H(k)'s phases (σ blocks = H blocks give σ(k) = H(k), centres
  off the atoms); on-site Pauli σ(R) = the basis' SHC; a random unitary of each site's spinor basis keeps the SHC
  (the basis' σ in the rotated basis does not); any axis (linear in n); the inputs; mean spin of Kramers pairs in the
  colouring; iron spin-orbit |⟨σ_z⟩| of Γ1 = 0.99 ± 0.02, σ(k) Hermitian.
* `tests/test_properties_wannierberri.py` (16): the WannierBerri engine against native (Haldane AHC and Ω path / map,
  bcc Fe with SOC; SHC and spin Berry curvature on the tb route with off-site σ(R), at kT = 0 and kT > 0), the route
  and spin-current rules, the kT convolution, the fallback, the written model (exact; sampled for a non-orthogonal
  one), threads, refusals and units without the package. The w90 route against postw90.x is in the slow
  `tests/test_wannier_postw90_files.py` (spinor Fe).
* `tests/test_properties_regression.py` (7): the same numbers as SKFitter's step 4 on illustrative projects (hBN:
  Berry curvature path and map, Wilson loops, Chern numbers; graphene with SOC: spin Berry curvature; bcc Fe with
  SOC: AHC, SHC, SHC vs T) to ~1e-6.


### Transport moved from SKFitter (Nov 2026)

The native Boltzmann engine (`boltzmann.transport`: doping axis, intrinsic carriers, κ_e) and `boltzmann.hopping` were
written on SKFitter's dev-1.1 branch and never released there; they live here now and SKFitter 1.1 does not ship them
(no `skfitter transport`). Both run on any PRAYOGA model - SK fits (with extra sites) and Wannier models alike
(tests/test_properties_transport_models.py checks the two kinds give the same numbers). Tests:
tests/test_properties_transport.py (exact sums, parabolic limit, Wiedemann-Franz, doping axis, intrinsic μ) and
tests/test_properties_hopping.py (resistor network against closed forms, Heikes, localised states).

## A Wannier run made elsewhere (21 Nov 2026)

Model step, **Wannier run (zip)**: upload a run's "Export for another server" zip (or its run zip with its postw90 zip)
from another server or a laptop. After the import's checks (docs/WANNIER.md, "Moving a run to another server") its
model is used like a run made here: WannierBerri's route w90, symmetrisation from the imported recipes, the Qiao and
Ryoo spin currents when the files are there. Every route-w90 result names the imported files (sha256, date) and repeats
the import's warnings (a band difference between 1 and 50 meV, an administrator's override).

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
