# PRAYOGA web platform

The web platform of PRAYOGA (Platform for Research and Academia: Yoga of Gyana and Application) runs its science core (`prayoga-core`, see `CORE_PACKAGE.md`) for many users on a
server. Browsers set up calculations and show results; the calculations run in background workers.

```
browser ── HTTPS ── Caddy ──┬── /api/*  → api      (FastAPI: login check, limits, projects, files, jobs, admin)
                            ├── /auth/* → keycloak (accounts, passwords, Google/ORCID sign-in)
                            └── /*      → web front end (web/: React, served by Caddy)
api ── PostgreSQL (users, plans, projects, files, jobs, audit)     api ── Redis ── worker (Celery) ── prayoga-core
beat (Celery) → nightly clean-up, stale-job check every 5 min
users' files: the server's disk (volume "files", shared by api / worker / beat), or S3 on AWS
```

## Code

| Path | What |
| --- | --- |
| `server/prayoga_server/config.py` | Settings from `PRAYOGA_*` environment variables; refuses unsafe production settings |
| `server/prayoga_server/models.py` | Tables: `plans`, `users`, `projects`, `files`, `jobs`, `access_requests`, `notifications`, `audit_log` |
| `server/prayoga_server/entitlements.py` | The limits registry, built-in plans (Base, Advanced), effective limits = plan ← user overrides |
| `server/prayoga_server/products/` | One module per product: its limits and job kinds (`__init__.py`: `PRODUCTS`, and `RETIRED_PRODUCTS` - Quantum Transport `transport` and QTetris `tetris`, which left PRAYOGA on 23 Nov 2026: their old projects and jobs stay listed, nothing new starts, and `entitlements.retire_limits` drops their limits from plans, overrides and open access requests). `skfitter.py` has the SKFitter limits, `check_fit_options()` and the jobs `skfitter.dft` (read the DFT files), `skfitter.model` (build the model), `skfitter.fit` and `skfitter.load` (a saved fit without refitting), `skfitter.export` (Wannier files) and `skfitter.properties`, all running the desktop's Qt-free `skfitter_jobs.py` in a project folder laid out like the desktop's; `dft.py` has the DFT module (Quantum ESPRESSO runs, job `dft.qe`, limits `dft.*`); `properties.py` has the Properties module (jobs `properties.electronic`, `properties.geometric`, limits `properties.*`; see docs/PROPERTIES.md); `wannier.py` has the Wannier sub-module of Tight Binding (jobs `wannier.qe`, `wannier.w90`, `wannier.restart`, `wannier.model`, limits `wannier.*`; see docs/WANNIER.md) |
| `server/prayoga_server/quotas.py` | Usage per user; checks before a project, an upload or a job is accepted |
| `server/prayoga_server/auth.py` | Keycloak (OpenID Connect) tokens; dev tokens for local work |
| `server/prayoga_server/storage.py` | Local folder (the pilot's default) or S3; upload and download links |
| `server/prayoga_server/jobs.py` | Running a job: progress, cancel, time limit, CPU accounting, result files |
| `server/prayoga_server/worker.py` | Celery app, queues `high` and `normal`, beat schedule |
| `server/prayoga_server/cleanup.py` | Retention: expiry warnings, deletion, stale uploads and jobs |
| `server/prayoga_server/api/` | HTTP API; interactive documentation at `/api/docs` |
| `server/alembic/` | Database migrations |
| `deploy/` | Docker Compose for the pilot server, Keycloak realm, Caddy (HTTPS) |
| `web/` | The web front end (React + TypeScript + Vite, Mantine components, Plotly plots, keycloak-js login) |

## Web front end

| Page | What |
| --- | --- |
| Home | The **modules** as cards in the order of the workflow - DFT → Tight Binding → Properties or NEGF Transport - each with the question it answers, what it covers (Tight Binding: "Wannier functions · coming"), the user's number of projects and illustrative projects and the latest project; a card opens the module's home page. Below: "Continue where you left off" (recent projects across modules with their module badge and last calculation) and "New to PRAYOGA?" (one illustrative project per module to start with); plan and usage in one line (details on My plan & usage) |
| Module home page (`/m/<module>`) | Trail Home › module; the module's header with **+ New <module> project** (a project of this module; disabled when the plan does not include it) and **Illustrative projects (n)**; **My <module> projects** (last calculation, created, updated); **What you can do here** and **Questions you can answer**; **Works with** (where the inputs come from and where the results go, linked to those modules; Properties also its engines); the **sub-modules** (Properties: its families from `/properties/registry`, "available" or "coming", with their calculators; Tight Binding: Slater-Koster and Wannier functions; DFT, NEGF: what they run, their steps); four illustrative projects and "See all". Texts, colours and order: `web/src/lib/modules.ts` |
| Left menu | Home · **Modules** (one entry per module with its colour and the user's project count; a project's page lights up its module) · My work (All projects, Jobs) · Help (References, My plan & usage, Admin) |
| Module names | Display names only (`web/src/lib/modules.ts`, the server's product names and job labels): `skfitter` is shown as **Tight Binding** (its fits as Slater-Koster fits); product keys, job kinds, plan limits and addresses inside a project are unchanged. Colours follow the rainbow in module order: DFT violet, Tight Binding indigo, Properties blue, NEGF green (yellow, orange and red kept for the next modules). A project or job of a module that left PRAYOGA (Spin-Valley Qubits, QTetris) shows "This module is not in this version" with its files and calculations (`RETIRED_PRODUCTS` in `modules.ts`) |
| Illustrative projects of a module (`/m/<module>/examples`, one project `/m/<module>/examples/<id>`) | The galleries below, under their module's trail; the earlier addresses `/examples`, `/dft-examples`, `/negf-examples`, `/properties-examples` (and `/<...>/<id>`) redirect here |
| Projects / project | Create, rename, delete; upload files (drag and drop, progress), download, zip of the project, when each file will be deleted |
| Tight Binding project (`skfitter`, Slater-Koster fit) | SKFitter's workflow as steps. **1 DFT data**: VASP (vasprun.xml + KPOINTS) or Quantum ESPRESSO (pw.x XML, bands input, SCF output, projwfc.x projections) files chosen from the project's uploads (guessed from their names), seedname, "Read the DFT data"; the band structure coloured by orbital family, element or one orbital, spin panels, energy window, the desktop's warnings. **2 Fit set-up**: orbitals per element (with presets and the overlap check), spin-orbit coupling, magnetic families, bands below / above E_F with the fitted window plotted, model (non-orthogonal, neighbour shells, symmetry tolerance, η, TB electrons), optimiser (least squares / differential evolution, starts, generations, population, k-stride, polish, seed, symmetry and E_F weights) checked against the plan; "Build model" lists the free parameters with editable starting values and bounds; **starting values and bounds from a published parameter set** (DFTB.org mio / 3ob / pbc / matsci Slater-Koster tables, NIST atomic reference data, Harrison's universal integrals with NIST on-site energies, NRL tight-binding files imported by the admin - see `docs/PARAMETER_SETS.md`), or from a saved fit; "Use saved parameters (no refit)"; "Run fit" with live progress and convergence plot; Cancel = "Stop and keep the best so far" (reaching the plan's time limit does the same). **3 Fit result**: DFT vs tight-binding bands with RMSE, errors near E_F and at high-symmetry points, fitted parameters (at a bound in orange), copy table, the desktop's output files (`<seed>_fit.json/.txt/.png`, `<seed>_gui.json`) as a zip and in the project, earlier fits. **4 Export & properties** (Advanced plan for the export): Wannier90 export with its band check in one job (`_tb.dat`, `_hr.dat`, `_centres.xyz`; exact H(R) for an orthogonal model, the Löwdin H(R) of a non-orthogonal one on a given or automatic k-mesh raised until the bands within 1 eV of E_F agree to the tolerance; then SKFitter's `compare_bands` on the written model - written vs fit on the path and at random k-points, both vs DFT - as `_wannier_check.json` and `_wannier_bands.png`, every file in one zip; no WannierBerri needed); **Properties of this model →** (an illustrative project: **Continue in Properties →** with the example's calculations) makes a Properties project of the fit (`POST /api/properties/continue`), where Berry curvature, spin Berry curvature, Wilson loops, Chern numbers, AHC and SHC are computed since M3f (the property boxes are retired; runs made before stay viewable). Band checks run before the export checked itself (a separate step-4 job) stay viewable |
| DFT - Illustrative Projects | Ten finished Quantum ESPRESSO runs of the G-6 pilot (examples/dft/dft-<id>/: Si, diamond, GaAs, MgO, ZnO, Cu, Fe, NiO, MoS2, Bi2Se3), each with its result against a reference, a guide (choices and lessons learned) and "Try this" variations. **Open** gives a DFT project of the user's own whose run is the finished one (job `dft.example`: the files are copied and read, no Quantum ESPRESSO time); **Make this project** creates a new DFT project with the recipe changed, ready to check and run. Made with tools/dft_pilot/export_examples.py and make_examples.py (docs/DFT_PILOT.md). |
| NEGF - Illustrative Projects | Ten ready-made NEGF Transport projects (examples/negf/negf-<id>/): zigzag ribbon (conductance steps, edge states), armchair ribbon (metallic for 3p + 2 dimer lines), zigzag I–V (even-width parity blocking with a linear drop), gated ribbon (self-consistent NEGF–Poisson), zigzag edge magnetism (Hubbard U), graphene from a non-orthogonal fit, a diamond wire and a ferromagnetic iron wire from SKFitter fits of the DFT illustrative runs, silicon and bismuth (spin–orbit) from Wannier90. Each has a guide (set-up and why, what to look for, subtleties), "what it shows", step-by-step hints and "Try this" variations. **Open** gives an NEGF project of the user's own: a copy of the model file, its summary and the device / gates / calculation filled in, so the user checks the device and runs; **Make this project** creates a new NEGF project with one setting changed. A banner in the workspace carries the guide, the steps and the variations. Models made with tools/negf_examples/make_models.py; server/tests/test_negf_examples.py runs every example and checks what its guide says. |
| Properties - Illustrative Projects | Fifteen ready-made Properties projects (examples/properties/props-<id>/). Textbook models: the Haldane model (C = −1, σ_xy = e²/h; its phase diagram as "Try this": φ → −90°, the mass through 3√3 t2), the Kane-Mele model (σ^z_xy = −e²/h per sheet; the transition at λ_v = 3√3 λ_SO), graphene with fields (a sublattice mass, a shift on one site, a Zeeman field), graphene with Rashba and exchange (the quantum anomalous Hall effect, C = 2), the MoS₂ three-band model (valley Chern numbers; a Zeeman field and holes give an AHC), a simple cubic s band (the mass ħ²/(2ta²)). Common examples carrying on the fits of the Tight Binding illustrative projects (hBN, graphene on hBN, graphene with SOC, graphene in a field with Rashba, 2H-MoS₂, iron, platinum, graphene, ceria), each linked both ways with its Tight Binding project. Each has a guide, the calculations in order with what to look for, and "Try this" (the model's parameters, a field or a mass, or a calculation's settings changed, or the WannierBerri engine). **Open** gives a Properties project of the user's own (model in, calculations set up; numbered step buttons with notes); **Make this project** a new one with one thing changed (keeping the example's Advanced resources). The Model step of Properties also offers **Textbook model** (GET /api/properties/textbook). Fits made with tools/properties_examples/make_models.py; server/tests/test_properties_examples.py checks every number the guides quote. |
| DFT project | Band structures with Quantum ESPRESSO on the server (server `products/dft.py`, `api/dft.py`, web `pages/dft/`; docs/QE_SERVER.md): a recipe (ready-made, a structure file - CIF / POSCAR / XSF read into a complete recipe with the cell chosen -, an entry of a structure database - COD, OPTIMADE providers, the Materials Project with the site's or the user's own API key, searched on the server -, a recipe file, or pw.x inputs), its main settings, the cell in 3D with its atoms and moments (Structure tab), magnetism (moments per atom, ferro / antiferromagnetic orders, supercells), DFT+U, a band-path editor, a protocol (fast / balanced / precise) and a pseudopotential library (SSSP, PseudoDojo), the pseudopotential table from the server's library and the project's own UPF files, live checks with size and run time, the inputs; Run (Advanced plan; one QE job at a time on the server, queue position, progress, Cancel); the band structure, lattice and run summary, "Download the run"; an optional density of states (total, per element / orbital); the project's runs (show, duplicate, provenance record, compare 2-3: bands overlaid and the settings that differ); the user's QE hours this month (`dft.qe_hours_month`); **Send feedback** (Admin → Feedback); the pilot: docs/DFT_PILOT.md, docs/DFT_TEST_USER_GUIDE.md; **Use in SKFitter** makes an SKFitter project from the run. In SKFitter's step 1, **Import from a DFT project** copies a run's files into the project and reads them. Job `dft.qe`; limits `dft.*`. |
| NEGF Transport project | Quantum transport through devices built from SKFitter models (Kwant 1.5 with MUMPS; `negf/prayoga_negf`, server `products/negf.py`, `api/negf.py`, web `pages/negf/`). **1 Model**: a saved fit of one of your SKFitter projects (`GET /api/negf/fits`; job `negf.model` rebuilds the fitter from that project's DFT files, set-up and `<seed>_fit.json` and saves `<seed>_model.json`), or **Wannier90** files (`seedname_hr.dat` - two, up and down, for a collinear spin-polarised run - with the `.wout` or the `.win` + `_centres.xyz`, optional `_wsvec.dat`; spin variants: no spin, collinear, spinors with the partner order found automatically; the DFT Fermi energy; hopping cutoff and range; `prayoga_negf/wannier.py`), or an uploaded model file; the model summary (atoms, orbitals per cell, spin: degenerate / collinear magnet / spin-orbit, orthogonal or not, cell lengths). **2 Device**: a two-probe device as in QuantumATK-like builders - transport direction (a1 / a2 / a3), central-region length, widths along the other axes, lead unit, optionally a re-chosen cell (integer supercell matrix); drawn live by region (left lead / device / right lead; 2D for flat devices, 3D otherwise) with its size in orbitals against the plan (`POST /api/negf/device`, no Kwant needed). **3 Calculation**: transmission T(E) with open channels (spin-resolved T↑ / T↓ for collinear magnets), Landauer I–V (rigid band or a linear drop; dI/dV in 2e²/h; not self-consistent yet), LDOS per atom; jobs `negf.transmission`, `negf.iv`, `negf.ldos` with live progress, Cancel, plots, "Download data" (spec.json, result.json, CSV) and "Download figures" (every plot as PNG at 300 dpi and SVG, with a footer naming the calculation, the model's SHA-256, the project and the run; `prayoga_negf.figures_ctx` -> `prayoga_core.figures.save_figure`), earlier runs. **3 Gates** (self-consistent runs): temperature, Fermi level, plane gates (below / above / in-plane sides; distance, thickness, voltage, extent, εr of the layer between), presets back / finger / split gates, magnetism (mean-field Hubbard U per element, starting state, magnetic leads solved first as the infinite ribbon; electrostatics can be switched off for Hubbard U alone), grid spacing, vacuum, background εr, doping, convergence; side (x–z) and top (x–y) views of the atoms with the gates and dielectrics, the device and Poisson-grid size against the plan. **4 Calculation** adds `negf.scf` (self-consistent NEGF–Poisson potential and charge maps, cross-section profile, T(E) on the self-consistent potential next to the flat-band T(E) - per spin with Hubbard U -, magnetic moments, convergence) and `negf.scf_iv` (self-consistent bias sweep: I–V, potential profiles, per-bias convergence). Non-orthogonal fits work in every calculation: the overlap S enters the transmission (Kwant, H − E·S), and the densities, LDOS, self-consistent potential and Hubbard U as Mulliken populations (`prayoga_negf/rgf.py`). `GET /api/negf/status` says whether the server has Kwant and which solver. **From SKFitter**: the fit result step's "Use in NEGF Transport →" makes a new NEGF Transport project and starts building the model from that fit (`fitToNegf` in `lib/negf.ts`), so DFT run → "Use in SKFitter" → fit → "Use in NEGF Transport" is one path (tested end to end in `server/tests/test_negf_integration.py`) |
| References | One section per module, each numbered from [1] in APS style with its DOI link (`GET /api/references`, read with `prayoga_core.references`): **SKFitter** `skfitter/skfitter_references/*.bib` (keywords `skfitter-fit`, `-soc`, `-wannier`, `-berry`, `-ahc`, `-shc`: "[n]" beside the fit set-up text, spin-orbit coupling, the Wannier export and the property boxes) and **Wannier functions** `wannier/prayoga_wannier/references/*.bib` (keywords `wannier-method`, `-disentanglement`, `-program`, `-dft`, `-scdm`). Each paper shows what it is used for (`TAG_LABELS` in `prayoga_core/references.py`). A new `.bib` file shows up after the next update; the folders' README.md files explain the keywords |
| Calculations / calculation | Status with live progress, cancel, CPU time, the plots (energy levels, dI/dV map), data download, input, log |
| My plan & usage | What the plan includes (per product), "Request access" / "Request more", my requests, notices |
| Admin | Users (plan, status, role, personal limits), access requests (approve with a value, or reject), plans (edit, create), running jobs (cancel), SKFitter parameter sets (review values and a pair's integrals, import source files, edit, switch off, history, back to the shipped version), **Illustrative Projects** (DFT, Tight Binding, Properties and NEGF ones, grouped; per project: access for all users - the default - or only for listed users; "Allow Advanced plan" - default No - runs the users' copies of that project with the Advanced plan's per-job resources: Slater-Koster features and limits for a Tight Binding project, NEGF limits for an NEGF project, time per job, queue; their plan and account quotas stay as they are), clean-up (check / run), usage report (CSV), audit log |

A request refused because of a limit shows the reason and a "Request access" button everywhere.

Login: in production the browser signs in with Keycloak (authorization code + PKCE, `keycloak-js`); with
`PRAYOGA_AUTH_MODE=dev` the app shows a password-less development login instead.

Develop: `cd web && npm install && npm run dev` (http://localhost:5173, forwards `/api` to the API on :8000).
Checks: `npm run typecheck`, `npm test` (Vitest), `npm run build`. Browser smoke test of the whole platform:
`node web/e2e/ui-smoke.cjs` against a running dev stack with an empty database (needs Playwright).
`node web/e2e/lattice-examples.cjs`: the SKFitter lattice views on all twelve illustrative projects (Base, then
EuMn₂Bi₂ on Advanced) with screenshots of every view in `web/e2e/screenshots/lattice/` and a `report.json`.

**SKFitter lattice views** (`skfitter/skfitter_structure.py`, `POST /api/skfitter/structure | neighbours | parammap`,
web `pages/skfitter/LatticeViews.tsx`, 3D in `components/LatticeCanvas.tsx` with three.js / react-three-fiber /
drei, loaded only when a view opens): step 1 "Lattice structure" (the DFT cell, supercell repeats, bonds by shell,
element legend and filters, a b c α β γ, lattice and reciprocal vectors, space group, sites); step 2 "Neighbours
included" (the fitter's own neighbour list for the chosen shells, per atom and shell, with the hopping integrals
each bond brings in and two notes: shells are counted over the whole cell, and the 0.1 Å cutoff margin can take
in the next shell); step 3 the fitted model on the lattice between the fit plot and the parameter table (hover an
atom: on-site energies, λ, Δ; click a bond or near one: V₀, η, V(r) = V₀ (d₀ / r)^η and overlaps; table rows and
bonds point at each other). `tests/test_skfitter_structure.py` holds the views to the fitter on all twelve
examples (reference files in `tests/baselines/structure/`, `python tests/make_structure_baselines.py`).

## Plans and limits

Every limit is declared once (`entitlements.register`) with its value in each built-in plan. A user's limits are
their plan's values, with per-user overrides set by an admin on top. Plans can be edited and new plans created in
the admin API; a limit added by a new product is added to existing plans automatically.

| Limit | Base | Advanced |
| --- | --- | --- |
| Jobs at once / per day | 1 / 20 | 3 / 200 |
| Time per job | 15 min | 4 h |
| Compute budget per month | 10 CPU-h | 200 CPU-h |
| Queue priority | normal | high |
| Projects / files / total storage | 3 / 50 / 2 GB | 20 / 500 / 50 GB |
| Largest upload | 200 MB | 2 GB |
| Wannier import (a run made elsewhere) / largest import file | off / - | on / 8 GB |
| Uploads kept / results kept | 30 / 90 days | 180 / 365 days |
| SKFitter: differential evolution | off | on (≤ 100 iterations, population ≤ 15) |
| NEGF: device size (orbitals) / energy points / bias points / atoms drawn | 20,000 / 400 / 11 / 5,000 | 500,000 / 5,000 / 101 / 20,000 |
| NEGF self-consistent: device size (orbitals) / electrostatics grid (points) | 2,000 / 150,000 | 50,000 / 1,000,000 |
| SKFitter: least-squares starts / evaluations per run | 8 / 300 | 32 / 2,000 |
| Properties: Berry phase and topology (and SKFitter's Wannier export) / k-points per calculation | off / 64,000 | on / 2,000,000 |
| SKFitter: atoms in the unit cell / neighbour shells / model size (orbitals × spin) - fits and lattice views | 8 / 5 / 48 | 200 / 16 / 400 |
| SKFitter lattice views: on / atoms drawn / supercell repeats per axis / bonds drawn | on / 500 / 6 / 1,000 | on / 5,000 / 12 / 20,000 |

Base covers illustrative projects 1-11; EuMn₂Bi₂ (10 atoms, 13 shells, model size 92) needs Advanced, or the
example's "Advanced resources" switch (which raises every `skfitter.*` limit for that project). Shells are checked
when a job is submitted, atoms and model size when it runs (from the cached DFT data) and live on the set-up screen.

A refused request answers HTTP 403 with `{"detail", "limit", "allowed", "requested"}`, so the web app can show
the reason and a "Request access" button (`POST /api/me/access-requests`). Admins approve or reject requests;
approval sets a per-user override.

Checks happen before a job is queued (API) and again while it runs: every runner calls `ctx.check()`, which
stops the job on Cancel or when it passes the plan's time limit. Celery's hard time limit (plan limit + 60 s)
is the backstop, and a check every 5 minutes marks jobs of dead workers as failed.

## Uploads in parts

Files above 64 MB are sent in parts of 64 MB (`POST /api/projects/{id}/files` with `parts: true`, then
`POST /api/files/{id}/parts/{n}` for each part's link, `GET /api/files/{id}/parts` for the parts that arrived, and
`POST /api/files/{id}/complete`, which refuses missing or short parts and joins them). The web app sends three parts at
a time, retries each, and resumes an interrupted upload when the same file is chosen again. Local storage keeps one file
per part next to the object and joins them by appending; S3 uses a multipart upload (presigned `upload_part` URLs), so
**the bucket's CORS must allow `PUT`** (docs/PILOT_GUIDE.md, A7). A pending upload's parts are removed with the file
(after `pending_upload_ttl_hours`). An upload with `purpose: "wannier_import"` uses the plan's `wannier.max_import_mb`
instead of the largest-upload limit (docs/WANNIER.md, "Moving a run to another server").

## Dependency audit (web)

`npm ci` reports what `npm audit` finds in web/package-lock.json. Review it before every release (release checklist)
and after dependency changes: `cd web && npm audit` (and `npm audit --omit=dev` for what ships in the web image - only
`dependencies` end up in the built bundle; `devDependencies` (Vite, Vitest, TypeScript, testing-library) run on
developer machines and in CI only). Update with `npm audit fix` when it stays within the declared ranges; a fix that
needs a new major version (`--force`) is made by hand, with tsc, the full vitest run and `npm run build` on Node 22.

**21 Nov 2026** (6 reported: 1 low, 1 moderate, 2 high, 2 critical) - all fixed, `npm audit`: 0 vulnerabilities:

| Package | Advisory | Ships? | Fix |
| --- | --- | --- | --- |
| vite 6.4.3 (dev server) | launch-editor on Windows, cross-origin script via custom middleware, `server.fs.allow` bypass (GHSA-698v-4r3x-3vcv, -r825-w8mm-5pxw, -587h-7wmj-h5pm, -9jrq-w75r-8gcw, -rq7h-c2jc-7f22) | no (dev server only) | 6.4.6, same range (`npm audit fix`) |
| source-map-js 1.2.1 | event-loop denial of service from crafted source maps (GHSA-68fv-2mgg-jv7q) | no (build) | 1.2.4, same range |
| katex 0.16.47 | prototype pollution can bypass `trust` (GHSA-238p-pmpm-9mq7) | yes (formulas); PRAYOGA renders only the calculators' own formulas with `trust` off, so not exploitable here | 0.19.1 (`^0.19.1`): every calculator formula still typesets (Formula.test) |
| vitest 3.2.7, @vitest/mocker, tinypool | mock-server path traversal and code injection; prototype pollution to code execution in worker options (GHSA-82fw-gwwq-j7x9, -qxg6-89mg-rqv8, -5gmw-xhrv-c9v3, -85c8-ppgw-ccpr) | no (tests only; PRAYOGA does not use Vitest's browser mode or UI server) | vitest 5.1.1 (`^5.1.1`; tinypool no longer used); needs Node 22.12+, so `engines` is now `^22.12.0` |

Checked on Node 22.23 and 26.13: tsc clean, vitest 47 files 310/310, `npm run build` (the web image's build) passes.
Nothing is left open. If a later audit reports something that cannot be updated (no fixed version, or a major
version that breaks the app), record it here with the advisory, whether it ships, why it is not exploitable in
PRAYOGA (or the mitigation), and when to look again.

## Retention (auto-clean)

Every night at 02:00 IST (`prayoga.cleanup`):

1. files older than the owner's retention are deleted (retention follows the owner's *current* plan; a DFT run's
   charge density, `*_qe_density.zip`, goes after `dft.density_retention_days`, default 30);
2. owners are told once, 7 days ahead, in the app and by e-mail if SMTP is set;
3. uploads that were started but never completed are removed after 24 h;
4. jobs left running by a dead worker are marked failed.

Admins can run it by hand (`POST /api/admin/cleanup?dry_run=true` shows what would be deleted), or
`python -m prayoga_server.cleanup --dry-run`.

## Run it locally (development)

The whole site on your own computer (Windows, macOS, Linux) - with Docker in one command, or without Docker for
changing the code: see **`docs/LOCAL_TESTING.md`**. In short:
`docker compose -f deploy/docker-compose.local.yml up -d --build`, then http://localhost:8080. Just the API:

```bash
pip install . ./wbdriver -r server/requirements-dev.txt
cd server
PRAYOGA_AUTH_MODE=dev PRAYOGA_CELERY_EAGER=true uvicorn prayoga_server.main:app --reload
```

With `PRAYOGA_CELERY_EAGER=true` jobs run inside the API process (no Redis or worker needed). Each job then gets one
maths-library thread (`PRAYOGA_EAGER_JOB_THREADS`, default 1; `server/prayoga_server/threads.py`). SQLite and a local
`data/` folder are used by default. Log in with `POST /api/auth/dev-login {"email": "you@example.org", "admin": true}`
and use the token in `/api/docs` ("Authorize").

## Kwant in the server image

NEGF Transport needs Kwant with the MUMPS solver in the API and worker image. PyPI has only Kwant's source release
(whose C code does not build with NumPy 2), so `server/Dockerfile` has a build stage `kwant` that compiles it
against Debian's MUMPS (`libmumps-seq-dev`) with `packaging/negf_wheels/build_kwant_debian.sh`: the script patches
the sources (`prepare_sources.py`), builds tinyarray and Kwant wheels, checks that Kwant solves with MUMPS and lists
the Debian runtime libraries the wheels load (`runtime-packages.txt`). The server stage installs those libraries
and the wheels, and the image build stops if Kwant does not use MUMPS. The web platform tests on GitHub Actions run
the same script on Ubuntu so the NEGF job tests run too.

## Tests

```bash
python -m pytest server/tests                 # SQLite
PRAYOGA_TEST_DATABASE_URL=postgresql+psycopg://... python -m pytest server/tests    # PostgreSQL (as in CI)
```

## Deploy the pilot

Step by step on AWS or Azure: `docs/PILOT_GUIDE.md`. In short: a Linux VM with Docker, DNS for `PRAYOGA_DOMAIN`,
ports 80/443 open, `deploy/.env` from `deploy/.env.example`, then
`docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build`.

What the pilot set-up does for safety: only Caddy is reachable from outside (HTTPS, HSTS; security headers; no
framing by other sites; API requests up to 20 MB except uploads, which the API checks against the reserved size and
the plan); Keycloak locks an account for a while after 10 wrong passwords and its admin console can be limited to
given addresses (`KEYCLOAK_ADMIN_ALLOW`); the server refuses unsafe production settings (dev logins, a short secret,
SQLite, a non-https address, CORS `*`); containers run as a normal user with `no-new-privileges`, logs are rotated,
and the workers have a memory limit (`WORKER_MEMORY`). API keys the server keeps for users (the Materials Project key of the
site or of one project; table `secrets`) are encrypted with a key derived from `PRAYOGA_SECRET_KEY` and never sent
back to a browser.

WannierBerri runs in the separate program prayoga-wb, one per worker process, inside the worker's container: its memory
(a loaded system - 4.2 GB for the EuMn2Bi2 O2 V4 run - plus one FFT batch) counts against `WORKER_MEMORY` like the
worker's own. Each grid run plans its batch against what is free (the container's limit, or the machine's available
memory when that is lower) and is refused before it starts, with the reason, the largest batch that fits and, when the
limit binds, the `WORKER_MEMORY` that would be enough. A released system is kept for the next job
(`PRAYOGA_WB_KEEP`, default 1; 0 frees it). With `WORKER_CONCURRENCY` 2 two big jobs plan against the same free memory:
for 128-function models set `PRAYOGA_WB_MEMORY_GB` per job or use concurrency 1 (docs/PROPERTIES.md).

Backups: `deploy/backup.sh` (both databases - PRAYOGA's and Keycloak's - and the users' files, with checksums,
optionally copied to S3 or Azure Blob) and `deploy/restore.sh <backup folder>`. Nightly from cron, with the log in the
backup folder (the cron user owns it; not /var/log, where a normal user's redirection fails before backup.sh starts):
`15 2 * * *  cd /opt/prayoga && deploy/backup.sh >> /var/backups/prayoga/backup.log 2>&1`. Check the next morning that
a new folder is there.

Users' files are kept on the server's disk (the `files` volume). MinIO is no longer used: its community edition was
archived in 2026 and its images are no longer on Docker Hub. On AWS, files can live in S3 instead
(`PRAYOGA_STORAGE_BACKEND=s3`, see the guide).

## Valkey instead of Redis

The job queue (Celery's broker) and the structure-search cache run on **Valkey 8** (`valkey/valkey:8`, BSD-3-Clause),
the Linux Foundation fork of Redis 7.2 that stayed open source: Redis 7.4 and later are licensed RSALv2 / SSPLv1 (and
from Redis 8 also AGPL-3.0), not BSD. Nothing else changes: the service is still called `redis`, PRAYOGA_REDIS_URL
stays `redis://redis:6379/0`, and the Python client `redis` (MIT) talks to Valkey unchanged.

The pilot compose file gives Valkey its own volume, `<prefix>_valkeydata`: a `redisdata` volume written by Redis 7.4
(`redis:7` until now) is in a newer data format than Valkey 8 reads, so it is not reused. Only the queue lives there -
projects, files and job records are in PostgreSQL and the files volume. Upgrading a running server:

1. let the queued and running jobs finish (Admin -> Running jobs); a job still queued when the old Redis stops stays
   "queued" and has to be started again;
2. `deploy/update.sh` (pulls valkey/valkey:8 and starts it with an empty `<prefix>_valkeydata`);
3. once everything runs: `docker volume rm prayog_redisdata` (or `prayoga_redisdata`) frees the old volume.

The local stack (`deploy/docker-compose.local.yml`) keeps no queue volume; it switches on the next `up -d`.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
