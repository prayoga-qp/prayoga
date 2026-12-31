# Slater-Koster fits in the web app (SKFitter)

The **Tight Binding** module fits a Slater-Koster tight-binding model to DFT bands with
[SKFitter](https://github.com/sundeep-kapila/skfitter) 1.1.5, in four steps in the browser: **1 DFT data**, **2 Fit
set-up**, **3 Fit result**, **4 Export & properties**. The same fits can be run from a script or a terminal with
SKFitter's own command line (`pip install skfitter==1.1.5`, then
`skfitter --help`); the web app adds the projects, the jobs on the server, the plots and the hand-off to Properties
and NEGF Transport.

The pictures below are from the illustrative project **Graphene-on-hBN** (graphene on monolayer hBN: three elements,
two inequivalent carbons, a 32 meV gap at K). Open it from *Tight Binding → Illustrative projects* to follow along:
its files are in place and its set-up is filled in. `tools/screenshots/skfitter_docs.cjs` takes these pictures again
from a running PRAYOGA (see the end of this page).

## 1 DFT data

Choose the files of a band-structure run and press **Read the DFT data**:

- **Quantum ESPRESSO**: the pw.x XML of the bands run (required), its input (the k-path labels), the SCF output
  (Fermi energy) and the projwfc.x projections (orbital character; needed to suggest orbitals and to fit only the
  states of the model's orbitals). Spin-polarised runs: the spin-down projections too.
- **VASP**: `vasprun.xml` and `KPOINTS` of a run made elsewhere.
- **Import from a DFT project**: a finished run of the DFT module (Quantum ESPRESSO on the server) - its files are
  copied into the project and read. A DFT project's **Use in SKFitter** does the same from the other side.
- Optional side data: the **spin texture** of the bands run (bands.x `filband` with `.1 .2 .3`; needed for spin
  weights and the spin-resolved view) and an **off-path bands run** (k-points away from the path, from the same SCF:
  fitted, or kept unseen for the confidence check M1).

The step shows the bands coloured by orbital family, element or one orbital, and the lattice the run was made for.

![Step 1: the DFT bands of graphene on hBN read from the Quantum ESPRESSO files, coloured by orbital family](images/skfitter-web/1-dft.jpg)

## 2 Fit set-up

**Orbitals per element** (s, p, d, f, by family or single orbitals, with presets), **spin-orbit coupling** (per
element and p / d / f family, or per subshell), **magnetic orbitals** (an exchange splitting per family; magnetic site
classes from the DFT moments, exchange per class, Stoner), and the **bands to fit** (below / above E_F). *Fit only DFT
states of the model's orbitals* leaves out vacuum states and bands of other orbitals, using the projections.

![Step 2: orbitals per element and the bands to fit](images/skfitter-web/2-setup.jpg)

**Suggest orbitals from the DFT projections** ranks the orbital families the model lacks by their weight in the
fitted bands (in any state, and averaged over k), with what adding each would cost in parameters; **Add** puts a family
into the set-up. For Graphene-on-hBN the families the p_z model lacks (B, C, N s and d) reach at most 7 % of a
state and 0.4 % of a band: nothing to add.

![Suggest orbitals: the families ranked from the DFT projections](images/skfitter-web/3-suggest.jpg)

The **model** options: non-orthogonal basis (overlap integrals), neighbour shells, the distance-decay law of the
hoppings and its exponent η, on-site mixing allowed by the site symmetry, the tight-binding electron count. The
**optimiser**: least squares from several starts or differential evolution, a final polish, weights for the
high-symmetry points, the bands near E_F and the gaps near E_F, an overlap floor, the tolerance. The plan sets the
limits (starts, generations, model size); anything above them shows "Not included in your plan" with a way to ask.

**Build model** lists the free parameters with their starting values and bounds. Starting values come from a
**published parameter set** (DFTB.org mio / 3ob / pbc / matsci, NIST atomic data, Harrison's universal integrals,
NRL files the administrator imported - see `docs/PARAMETER_SETS.md`), from a **saved fit** (also one with fewer shells
or other classes), or by hand; any value can be fixed. **Use saved parameters (no refit)** evaluates a saved fit on
these DFT bands.

![The model built: parameters, starting values from Harrison + NIST, bounds](images/skfitter-web/4-start.jpg)

## 3 Fit result

**Run fit** starts the job; the step shows its progress and the error as it goes, and *Stop and keep the best so
far* ends it early (the plan's time limit does the same). The result: the DFT and tight-binding bands on top of each
other, the RMSE over the fitted bands with the errors near E_F and at the high-symmetry points, the **fit report**
(parameters at a bound in orange, gaps near E_F, the smallest eigenvalue of the overlap for a non-orthogonal model,
wall time), the **model on the lattice** (hover an atom for its on-site energies, click a bond for its hoppings; a
row of the parameter table shows where it acts), and the fitted parameters. Spinful models add the spin-resolved
bands (up / down, or the ⟨σ⟩ texture against the DFT one).

**Download data (.zip)** gives the fit's files (`<seed>_fit.json` / `.txt`, the settings, SKFitter's own plot);
**Download figures (.zip)** the result's plots - the fit against DFT, the fit's progress and, for a spinful model,
the spin-resolved bands (⟨σz⟩ of the model and DFT states for a texture) - each as a PNG (300 dpi) and an SVG, drawn
on the server (`prayoga_core.figures`, as in Properties) with a footer naming the fit, the recipe, the model's
SHA-256, the project and the run (`result.figures_file`, `<seed>_fit_figures.zip`; also in the project's zip). A
"Use saved parameters" run has the same figures but the progress.

![Step 3: the fit against the DFT bands, the fit report and the model on the lattice](images/skfitter-web/5-result.jpg)

**Check confidence** grades the saved fit where Berry-phase responses are decided (SKFitter's confidence report):
M1 the bands at off-path k-points the fit did not see, M2 the gaps near E_F, M3 the orbital character, M4 the basis
completeness and, for a non-orthogonal model, M7 the conditioning of the overlap. Amber or red grades are shown again
as a warning when the model goes on to Properties or NEGF - a grade is advice, never a block. Here M7 is red: the
Löwdin-orthogonalised hoppings reach beyond 3 Å, so a Wannier export needs a fine enough mesh (step 4 finds it).

![The confidence card](images/skfitter-web/6-confidence.jpg)

## 4 Export & properties

**Export and check** writes the model as Wannier90 files (`_hr.dat`, `_tb.dat`, `_centres.xyz`, and `hr.npz`) and
checks them in the same job: the bands of the written model against the fit on the path and at 200 random k-points,
both against DFT. An orthogonal model's H(R) is exact; a non-orthogonal one is Löwdin-orthogonalised on a k-mesh -
automatic raises the mesh until the bands within 1 eV of E_F agree to the tolerance (1 meV by default), with one
k-point along directions without hopping (a 2D layer). Everything comes in one zip.

![Step 4: the Wannier90 export and its band check](images/skfitter-web/7-export.jpg)

Then **Properties of this model →** (on an illustrative project: **Continue in Properties →** with its calculations
set up) makes a Properties project of the fit - Berry curvature, Wilson loops, Chern numbers, AHC / SHC, Boltzmann
transport (`docs/PROPERTIES.md`) - and **Use in NEGF Transport →** a device project (`negf/README.md`).

## SKFitter recipes

Step 2's *SKFitter recipe: load, check, run* (open while the project has no fit yet, collapsed after) opens a recipe (`prayoga-skfitter-recipe`, YAML or JSON) or SKFitter's
own `skfitter.toml`, and checks it against this project's DFT run and the plan's limits: errors and warnings by field,
a recipe naming DFT files is turned into one naming the project's run (with a note). Then **Fill the set-up form**
(the model, optimiser and starting values go into step 2's forms; nothing runs) or **Run the recipe** (the fit
starts with the recipe's starting values; step 3 shows its checks, passed or failed, beside the fit report). Step 3's
**Download the recipe (.yaml)** writes the fit as a recipe: the set-up, the fitted parameters embedded as the start
(fixed ones as `fix`), the SHA-256 of the model it made, and checks: the run recipe's own checks kept (a validation
check as it was, a regression check with this fit's number) plus regression checks of this fit's errors. The same
recipe runs from a terminal (`python -m prayoga_sk.recipe run`, after putting the DFT files in
`source.files`). Fields and the chain to Properties: `docs/guide/RECIPES.md`.

## Plans, illustrative projects, references

- The Base plan runs the illustrative projects and models of their size; larger models, more starts, differential
  evolution and the Wannier export are on the Advanced plan or by request ("My plan & usage"). The limits:
  `docs/WEB_PLATFORM.md`, "Plans and limits".
- Fourteen illustrative projects (graphene with and without spin-orbit coupling and a field, hBN, graphene on hBN,
  platinum, iron, cerium and ceria with f orbitals, MoS₂, MnTe, EuMn₂Bi₂), each with a guide and "Try this"
  variations. Their reference fits are in `examples/skfitter/<id>/reference_report.json` and each project is also
  an SKFitter recipe (`skfitter_recipe.yaml`, checks from that reference); the slow test runs every recipe and its
  checks (`server/tests/test_examples.py`), and the step hints quote the references.
- *References* in the app lists what to cite for SKFitter and the parameter sets.

## Taking the pictures again

```bash
cd web && npm install --no-save playwright && npx playwright install chromium     # once
PRAYOGA_WEB=http://localhost:8080 node ../tools/screenshots/skfitter_docs.cjs      # writes docs/images/skfitter-web/
```

It needs a PRAYOGA with the development login (the local Docker stack, `docs/LOCAL_TESTING.md`) and the bootstrap
admin `admin@example.org`; it logs in as a new "Demo user", runs the fit, the confidence check and the export (a few
minutes) and crops the pictures without run dates or user names. `tools/screenshots/home_screens.cjs` does the same
for the home page.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
