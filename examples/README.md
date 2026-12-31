# Illustrative projects

Each module's page in the web app (`/m/<module>`) leads to its illustrative projects (`/m/<module>/examples`). The
**Tight Binding - Illustrative Projects** (module key `skfitter`) are the folders in `skfitter/`. Each one is a ready-made
Tight Binding project (a Slater-Koster fit): the DFT files, a fit set-up that works, and a guide. A user opens one as a
project of their own (copies of the files, the set-up filled in) and runs each step.

| # | Folder | Project | Shows |
| --- | --- | --- | --- |
| 1 | `graphene-basic` | Graphene-Basic | VASP, pz model, Harrison starting values, overlaps, model-state filter, Wannier export |
| 2 | `graphene-soc` | Graphene-Spin-Orbit | Quantum ESPRESSO, s + p with spin-orbit coupling, λ fixed, spin Berry curvature, SHC |
| 3 | `graphene-rashba` | Graphene-Rashba | Quantum ESPRESSO in a perpendicular electric field, Rashba of micro-eV; in Properties Rashba and exchange raised by hand: quantum anomalous Hall effect, C = 2 |
| 4 | `hbn-valley` | hBN-Valley | two elements, valley Berry curvature (map) |
| 5 | `graphene-on-hbn` | Graphene-on-hBN | three elements, inequivalent sites, fit weights, Berry curvature of a 32 meV gap |
| 6 | `platinum-soc` | Platinum-SOC | VASP with spin-orbit coupling, s p d, λ fitted, SHC, spin Berry curvature |
| 6a | `platinum-soc-qe` | Platinum-SOC-QE | the QE run of `dft-pt-soc`, hoppings per neighbour shell, λ fitted, SHC within 6 % of first principles |
| 7 | `iron-magnetic` | Iron-Magnetic | magnetic material (exchange splitting δ), spin-orbit coupling added (λ fixed), AHC |
| 7a | `iron-soc-qe` | Iron-SOC-QE | the QE run of `dft-fe-soc` (non-collinear, spin-orbit), hoppings per neighbour shell, λ from the spin-orbit splittings, AHC |
| 8 | `cerium-f` | Cerium-f | f orbitals (s d f) in a metal, NIST starting values |
| 9 | `ceria-f` | Ceria-f | f orbitals in a compound (Ce d f, O p), empty 4f band |
| 10 | `mos2-TMDC-2D` | MoS2-TMDC | a transition-metal dichalcogenide (2H-MoS₂), trigonal-prismatic d orbitals, spin-orbit coupling, spin Hall conductivity |
| 11 | `MnTe-altermagnet` | MnTe-Altermagnet | an altermagnet: antiparallel moments (sign of δ per site from MAGMOM), spin splitting on Γ-M but not on Γ-K |
| 12 | `EuMnBi` | EuMn2Bi2-Magnetic-f | ten atoms, three elements: Eu f, Mn d, Bi p with spin-orbit coupling and antiparallel moments in a non-collinear run |

The DFT files of 2-5 come from `tools/qe_2d`, of 8-9 from `tools/qe_f_material`, of 6a and 7a from the DFT illustrative
projects `dft-pt-soc` and `dft-fe-soc` (`tools/qe_soc_metals`: the chain DFT → Tight Binding → Properties run in
PRAYOGA). The core tests use these folders
as their test data (`tests/test_skfitter_*.py`).

## A folder

* the DFT files: `vasprun.xml` + `KPOINTS`, or `qe_bands.xml` + `qe_bands.in` + `qe_scf.out` + `qe_projwfc_up`; a
  large file can be kept gzipped (`vasprun.xml.gz`, named so in `example.json`): the user's project gets it unpacked.
  The vasprun.xml files of 10-12 are trimmed (the DOS block reduced to E_F; for the non-collinear runs only the
  total of the orbital projections is kept; MoS₂ on every third k-point of its path).
* `GUIDE.md`: what the project shows and what makes the fit and the calculations work (shown on the page and beside
  the project's steps; headings, tables, lists, **bold**, `code` and links)
* `example.json`: see `server/prayoga_server/examples.py` for the keys - the names shown in the list (`name`,
  `material`, `speciality`), the files per role, and the set-up: `cfg` and `opts` (as the web form stores them),
  `start_set`, `overrides` (starting values fixed on top of the set: `[start, lower, upper]`), `export_kmesh`,
  `properties_continue` (what the example continues with in Properties: `{what, calculations}`, as Properties
  calculations with their inputs), and `steps` (one hint per step). Parameter names are SKFitter 1.1's element-pair
  names (`v_Fe_d-Fe_d_dds_0`); `python tools/skfitter_examples/make_references.py convert` rewrites names of the
  old engine (`v_dds_0`)
* `reference_report.json`: the example's reference fit, as the web runs it (`make_references.py run`): the errors
  (meV) on the path, at the high-symmetry points and near E_F, the levels at the labelled k-points, the band edges,
  the fitted parameters and the SKFitter release. The numbers in `GUIDE.md` are read from it.
* `skfitter_recipe.yaml`: the project as an SKFitter recipe (`docs/guide/RECIPES.md`): the DFT files with their
  SHA-256, the set-up in skfitter.toml's names, the starting parameter set and regression checks from the reference
  (`make_references.py recipes`, also written by `run`; `tests/test_sk_example_recipes.py` fails when it is out of
  date). Graphene-on-hBN's also names the model it made (`model_sha256`), which the Properties recipe of
  `props-graphene-on-hbn` names in turn: the chain QE → SKFitter → Properties

`server/tests/test_examples.py` checks every folder (files, set-up valid on the Base plan, the Properties calculations
valid and within the plan's limits, and the same settings as the step-4 boxes they replaced, no old parameter names,
a reference report). With `PRAYOGA_SLOW_EXAMPLES=1` it also runs every project end to end as its recipe through the web jobs (the
project's DFT run as `source: {project: true}`) and every check of the recipe must pass: an error may be at most
15 % or 5 meV (whichever is larger) above the reference's, the model's gap at E_F on the path within 15 % or 50 meV of
the reference's (either way; DFT's gap must not change), and the number of parameters and the Properties calculations
must be the same. Writing the references (`WRITE_REFERENCES`) still goes through the web form's path. After a change of
SKFitter or of an example, `make_references.py run` writes the references again (about 45 min for all 14 on two
cores) and `make_references.py show` lists them; explain any change in the commit and the guide.

Illustrative projects do not count against a plan's number of projects (one per example and user). Step 4 ("Export
& properties") keeps the Wannier export and its band check and leads on to Properties: **Continue in Properties**
makes a Properties project of the user's fit with the example's calculations set up (since M3f; the property boxes of
step 4 are retired). The export and the Berry-phase family need the Advanced plan - unless an admin switches on "Allow
Advanced plan" for that example (Admin → Tight Binding - Illustrative Projects), which then also holds for the Properties
project it continues in; access can also be limited to listed users.

## NEGF - Illustrative Projects (`negf/`)

Ready-made NEGF Transport projects (`negf/negf-<id>/`, listed on the web app's **NEGF - Illustrative Projects** page):

| # | Folder | Project | Shows |
| --- | --- | --- | --- |
| 1 | `negf-zigzag-ribbon` | Zigzag-Ribbon | conductance steps 1, 3, 5, 7; the edge-state channel; T(E) = T(−E) |
| 2 | `negf-armchair-ribbon` | Armchair-Ribbon | a re-chosen cell; metallic only for 3p + 2 dimer lines |
| 3 | `graphene-rashba` | Graphene-Rashba | Quantum ESPRESSO in a perpendicular electric field, Rashba of micro-eV; in Properties Rashba and exchange raised by hand: quantum anomalous Hall effect, C = 2 |
| 4 | `negf-zigzag-iv` | Zigzag-IV-Parity | I–V with a linear drop: even-width parity blocking vs rigid band |
| 5 | `negf-gated-ribbon` | Gated-Ribbon-SCF | self-consistent NEGF–Poisson with a finger gate and a dielectric |
| 6 | `negf-zigzag-magnetism` | Zigzag-Edge-Magnetism | mean-field Hubbard U: antiferromagnetic edges, a gap, starting states |
| 7 | `negf-graphene-nonorthogonal` | Graphene-Non-Orthogonal | a fitted model with overlap S: broken electron-hole symmetry |
| 8 | `negf-diamond-wire` | Diamond-Wire-from-DFT | the chain DFT (dft-c) → SKFitter → NEGF; an insulating wire |
| 9 | `negf-iron-wire` | Iron-Spin-Wire-from-DFT | a magnetic fit of dft-fe: spin-resolved T, spin polarisation |
| 10 | `negf-silicon-wannier` | Silicon-Wannier90 | a Wannier90 model: hopping reach and the lead unit; dangling-bond channels |
| 11 | `negf-bismuth-soc-wannier` | Bismuth-SOC-Wannier90 | spinor functions with spin–orbit coupling: Kramers pairs; far Wannier centres |

A folder holds `example.json` (see `server/prayoga_server/examples.py`: `model`, `model_source`, `memory` - the workspace
settings on top of the defaults -, `expect`, `steps` {model, device, gates, calc} and `tries`), `GUIDE.md` and the model
file (`<seed>_model.json`, gzipped when large). `tools/negf_examples/make_models.py` makes the models again from data in
this repository (the textbook graphene model, SKFitter fits of Graphene-Basic, dft-c and dft-fe, and the Wannier90 files
of `tests/data/wannier90`). `server/tests/test_negf_examples.py` runs every example as the web workspace submits it and
checks the numbers its guide quotes; it also checks that every "try this" fits the Base plan.

## Properties - Illustrative Projects (`properties/`)

Ready-made Properties projects (`properties/props-<id>/`, listed on the web app's **Properties - Illustrative
Projects** page): textbook models with their variations, and the fits of the Tight Binding illustrative projects carried
on into Properties. Each folder has `example.json` (see `server/prayoga_server/examples.py`: `model` - a model file or
`{"textbook": name, "params"}` - `modifiers`, `model_source`, `calculations` with notes, `expect`, `counterpart`,
`tries`) and `GUIDE.md`.

* Textbook: `props-haldane`, `props-kane-mele`, `props-graphene-fields`, `props-graphene-qah`, `props-mos2-three-band`,
  `props-cubic-mass`
  (models of `prayoga_tb.textbook`, built when the project is opened).
* Common examples (`counterpart`: the Tight Binding project; the model is its fit, made again with
  `tools/properties_examples/make_models.py`): `props-hbn-valley`, `props-graphene-on-hbn`, `props-graphene-soc`, `props-graphene-rashba`,
  `props-mos2-layer`, `props-iron-ahc`, `props-iron-ahc-qe`, `props-platinum-shc`, `props-platinum-shc-qe`,
  `props-graphene-basic`, `props-ceria-f`. The Tight Binding
  project's page links here; after fitting it, *Continue in Properties* gives the same calculations on the user's own
  fit, with a link back to this example's guide and variations.

"Try this" changes a textbook model's parameters (`params`), adds or replaces modifiers (`modifiers`,
`set_modifiers`: fields, masses, exchange, Rashba, scissor), changes a calculation's inputs or engine. Its project keeps the example's
Advanced resources (`settings.continued_from`). `server/tests/test_properties_examples.py` checks every folder and
every number the guides quote; `PRAYOGA_SLOW_EXAMPLES=1` also runs the 3D metals and every "try this".

## Wannier functions - Illustrative Projects (`wannier/`)

Finished Wannier90 runs of the Tight Binding module's Wannier sub-module, listed on the Tight Binding gallery below the
Slater-Koster projects:

| # | Folder | Project | Shows |
| --- | --- | --- | --- |
| 1 | `wannier-graphene-pz` | Graphene-pz-Wannier | two p_z functions disentangled from the σ bands; a mesh too coarse gets stuck |
| 2 | `wannier-silicon-sp3` | Silicon-sp3-Wannier | eight sp³ hybrids on the bonds; what the frozen window does |
| 3 | `wannier-copper-ds` | Copper-d-s-Wannier | a metal: d on the atom, s in the tetrahedral holes (Wannier90 example 04) |
| 4 | `wannier-bilayer-graphene` | Bilayer-graphene-Wannier | a gate field opens a gap: the model's position matrices against DFT in a field |
| 5 | `wannier-gaas-sp` | GaAs-s-p-Wannier | s and p on Ga and As, the Ga 3d bands left out; the nscf's cg fallback |
| 6 | `wannier-iron-spd` | Iron-s-p-d-Wannier | collinear ferromagnet: two channels, one spin-doubled model (NEGF's collinear test) |
| 7 | `wannier-iron-soc` | Iron-spin-orbit-Wannier | eighteen spinors with their spin matrices σ(R); no Kramers pairs in a ferromagnet |

A folder holds `example.json` (see `server/prayoga_server/examples.py`: `recipe`, `dft` {recipe, run, files},
`wannier` {summary, bands, files}, `expect`, `steps`, `tries` with `change: {recipe: {...}}`), `GUIDE.md`, the DFT
run in `dft/` (with `qe_density.zip`, so a "try this" starts at the nscf) and the Wannier run in `wannier/`.
`tools/wannier_examples/make_examples.py run` makes the runs (Quantum ESPRESSO and Wannier90, the DFT module's
pseudopotentials) and `pack` the folders; GaAs and the two Fe projects were run on a PRAYOGA server (the local
docker stack) and brought in with `export_server_runs.py` and `make_examples.py import`. The Fe projects are packed
lean - without the .chk and _tb.dat (16-34 MB each; the model holds σ(R) and r(R)). `server/tests/test_wannier_examples.py`
checks them, opens them and makes every "try this".
