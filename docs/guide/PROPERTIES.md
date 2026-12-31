# Properties: what a tight-binding model predicts

The **Properties** module computes physical properties of a tight-binding model: bands and densities of states,
effective masses, Berry curvature and Chern numbers, the anomalous and spin Hall conductivities, Boltzmann transport.
The model can come from a Slater-Koster fit (Tight Binding), a Wannier90 run (Wannier functions), a textbook model or a
model file, and can be changed first (fields, exchange, Rashba, shifts, a scissor). A project has two steps,
**1 Model** and **2 Properties**; a **recipe** runs a whole list of calculations again, with checks of their results.

The walk-through below uses the illustrative project **Haldane model** (*Properties → Illustrative projects*): a
textbook Chern insulator whose answers are known exactly. Its model and calculations are set up when it opens; the
numbered buttons above the families run them in order.

## 1 Model

Choose where the model comes from:

| Source | What it is | Notes |
| --- | --- | --- |
| **A fit** | a finished Slater-Koster fit of one of your Tight Binding projects | a fit's **Open in Properties →** does the same from the other side |
| **Wannier90** | a finished run of your Wannier projects, or `_hr.dat` files with the `.wout` (or `.win` + `_centres.xyz`) | spin: none, collinear (up and down files) or spinors; the DFT Fermi energy |
| **Model file** | a `prayoga-tb-model` / `prayoga-sk-model` / `prayoga-modified-model` file (e.g. downloaded from another project) | |
| **Textbook model** | Haldane, Kane-Mele, graphene, MoS₂ three-band, a cubic s band, ... with their parameters | the Haldane project: t1 = −2.7 eV, t2 = 0.1 eV, φ = 90°, M = 0 |

The step shows what the model is: atoms, orbitals per cell, spin (degenerate, collinear magnet, spin-orbit), orthogonal
or not, the cell. The Haldane model has 2 orbitals and no spin.

**Modify model** applies changes and saves the changed model as the project's model (the original stays):
a Zeeman field, an exchange field on chosen orbitals (a magnetic substrate), Rashba coupling, a sublattice mass,
on-site shifts of atoms or orbitals, a scissor of the gap. Graphene with a sublattice mass becomes an hBN-like valley
Hall insulator; graphene with Rashba and exchange becomes a quantum anomalous Hall insulator (the illustrative
projects *Graphene with fields* and *Graphene: quantum anomalous Hall*).

## 2 Properties

Choose a **family**, then a **calculator**:

| Family | Calculators | Plan |
| --- | --- | --- |
| Electronic structure | bands along a path (weights by element, atom, l, orbital or spin), DOS and projected DOS, band edges and gap, effective masses, comparison of several models, Fermi lines | Base |
| Berry phase and topology | Berry curvature (along the path or as a k-plane map), spin Berry curvature, Wilson loops around K and K′, Chern numbers, anomalous Hall conductivity (AHC), spin Hall conductivity (SHC) | Advanced |
| Semiclassical transport | conductivity, Seebeck coefficient, electronic thermal conductivity and power factor vs chemical potential or doping; hopping conductivity between localised states | Advanced |
| Optics and opto-electronics | interband optical conductivity (postw90.x, on a Wannier run's postw90 files) | Advanced |

(The plan column is the default; your site's administrator may set it otherwise. Illustrative projects can be opened
with Advanced resources, so their Berry-phase steps run on a Base account where the site allows it. A family shown as
*coming* is not in this version.)

A calculator the model is not suited for is greyed out, and pointing at it says why and what would make it suitable
(a Chern number needs a two-dimensional layer; the SHC needs spin). The form shows the calculator's inputs - the
common ones first, the advanced ones folded - its formula, and what the run will cost against your plan (k-points,
orbitals, an estimated time). Anything above the plan says "Not included in your plan" with a way to ask for more.

**Run** starts the calculation; the result shows below it:

- **bands** (fat bands by weight, ⟨σz⟩ in colour, other models overlaid), **curves** (DOS, σ(E_F), ...), **k-plane
  maps** (Berry curvature, with the zone's outline and a symmetric colour scale) and **tables** (edges, masses, Chern
  numbers);
- the **summary** (the numbers that matter), **warnings** (something to look at before trusting it) and **notes**
  (how it was computed: the path used, the mesh, the engine);
- **Download data (.zip)** - the result as JSON and one CSV per view - and **Download figures (.zip)** - one PNG
  (300 dpi) and one SVG per plot, with a footer naming the calculation, the model's SHA-256, the project and the run.
  A run made before the figures existed offers **Make figures** instead.

For the Haldane model:

| Calculation | Look for |
| --- | --- |
| Bands, Γ-K-M-K′-Γ | a gap of 6√3 t2 ≈ **1.04 eV** at K and K′ |
| Berry curvature, map 100 × 100 | peaks of the **same sign** at K and K′ (no valley cancellation) |
| Chern numbers, 60 × 60 | **C = −1**; each valley carries about −½ |
| AHC, 120 × 120 × 1, E − E_F from −3 to 3 eV | a plateau of **σ_xy = +1 e²/h** while E_F is in the gap |

**Try this** on an illustrative project makes a new project with the model or a calculation changed. For Haldane:
φ = −90° gives C = +1; M = 0.3 eV keeps C = −1 with unequal gaps (1.64 / 0.44 eV); M = 0.8 eV is past the transition
at 3√3 t2 = 0.52 eV, C = 0.

## Engines

The Berry-phase and transport calculators have more than one **engine**; the form offers those your plan and the
model allow:

| Engine | What | Where |
| --- | --- | --- |
| native | PRAYOGA's own code, on any model | always |
| WannierBerri | as a separate program (prayoga-wb), on the model (route *tb*) or on a Wannier run's postw90 files (route *w90*) | AHC, SHC; when the server has prayoga-wb |
| postw90.x | Wannier90's own post-processing, on a Wannier run's postw90 files | AHC, SHC, optics, BoltzWann; when the server has a Quantum ESPRESSO worker |

Comparing engines on the **same mesh** is a check of the model and the numbers: for bcc iron at 40³ the native engine,
WannierBerri (tb) and postw90.x agree to within a few S/cm (σ_xy at E_F with kT = 0: −629.35, −629.35, −632.37 S/cm).

## Getting a Hall conductivity right

Lessons from bcc iron (the AHC of a ferromagnetic metal; the illustrative Wannier project *Iron-spin-orbit-Wannier*,
whose `properties_recipe.yaml` keeps the reported value as a check):

1. **Converge the k-mesh.** A metal's AHC comes from small regions near band crossings. For iron, the unrefined
   native σ_xy(E_F) is −629 S/cm at 40³ and −744 S/cm at 60³; the reported value, **−750 ± 10 S/cm**, is the 60³
   mesh with adaptive refinement. Run at least two meshes and compare.
2. **Use adaptive refinement** (on by default in the AHC and SHC forms; levels and threshold under the advanced
   inputs; the postw90 engine has its own, `berry_curv_adpt_kmesh`). It recomputes the k-points
   where the Berry curvature is large on a finer grid; it changes the result by tens of S/cm on a coarse mesh and
   little once the mesh is converged.
3. **Smear a little** (kT = 0.01 eV) for values to report. With kT = 0 the result at one energy can jump between
   neighbouring meshes, and the energy scan shows spikes; kT = 0 is for comparing engines at E_F, not for a number.
4. **Read the symmetry check.** PRAYOGA v1.0 does not symmetrise WannierBerri results. Instead every AHC and SHC on a
   Wannier run (route w90) is checked against the crystal's magnetic point group: components the group forbids should
   be (near) zero. A warning "symmetry check" means a forbidden component is more than 10 % of the allowed ones within
   ±0.5 eV of E_F - usually a mesh that is too coarse or kT = 0. The result's "Symmetry check" panel lists the allowed
   and forbidden components and the largest forbidden value.
5. **Write it as a recipe** (below), with the reported value as a check, so it can be run again and compared.

## Recipes

A **recipe** (`prayoga-properties-recipe`, YAML or JSON) lists the calculations of a model, each with its inputs and
optional **checks** of the result, e.g. "σ_xy at E_F is −750 ± 10 S/cm" (a *validation* check: a known value) or
"equals this run's value within 1 S/cm" (a *regression* check). In the project's **Recipe** box:

- **Open** or paste a recipe, then **Check** it against this project's model and your plan: errors and warnings by
  field, the cost of each calculation; choose which calculations to run.
- **Run the recipe**: one job per family, one after the other; the recipe's runs are listed with each check passed or
  failed. **Resume** continues a stopped run from the first calculation not done.
- **Export** writes the recipe of finished runs: the calculations as they ran, the model's SHA-256, and the checks.

The illustrative projects carry their recipes (`properties_recipe.yaml`). From the command line the same recipe runs
with `python -m prayoga_properties.recipe run recipe.yaml --out results/ --figures`. The format, field by field:
[RECIPES.md](RECIPES.md#properties-recipe-prayoga-properties-recipe-version-1).

## Illustrative projects

| Project | Shows |
| --- | --- |
| Haldane model | Chern insulator: curvature map, C = −1, σ_xy = +1 e²/h; the phase diagram (Try this) |
| Kane-Mele model | two time-reversed Haldane copies: no charge Hall effect, a quantised spin Hall effect |
| Graphene with fields | a mass gaps the Dirac cones with opposite curvature at K and K′; a Zeeman field alone does not |
| Graphene: quantum anomalous Hall | Rashba + exchange: C = 2, σ_xy = −2 e²/h; either alone: 0 |
| MoS₂ three-band model | valley Berry curvature, spin-valley locking, valley Zeeman effect |
| Simple cubic s band | a cosine band whose effective mass and DOS are known exactly: a check of the tools |
| Graphene, hBN, graphene on hBN, graphene with SOC or Rashba, ceria, 2H-MoS₂ | the fits of the Tight Binding illustrative projects carried on: bands, masses, valley curvature, spin Hall |
| Iron, platinum (and their QE versions) | the AHC of iron and the SHC of platinum from fits made in PRAYOGA |

Technical reference (calculators, engines, conventions, the symmetry check in detail): [docs/PROPERTIES.md](../PROPERTIES.md).

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
