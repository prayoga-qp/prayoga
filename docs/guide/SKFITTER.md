# Slater-Koster fits: tight-binding models from DFT bands with SKFitter

**Slater-Koster fits** (under *Tight Binding*) fit a Slater-Koster tight-binding model to a DFT band structure with
[SKFitter](https://pypi.org/project/skfitter/1.1.5/) 1.1.5: on-site energies, two-centre hopping integrals between
the orbitals you choose (and, if you want, overlaps, spin-orbit coupling and exchange splittings), adjusted until the
model's bands follow DFT's. The model is used like a Wannier model: **Continue in Properties** (Berry curvature,
Chern numbers, Hall conductivities, transport) or **Use in NEGF Transport** (devices). The other half of Tight
Binding, [Wannier functions](WANNIER.md), builds the model from Wannier90 instead of a fit.

A fit has four steps in the browser: **1 DFT data**, **2 Fit set-up**, **3 Fit result**, **4 Export & properties**.
The same fits run from a script or a terminal with SKFitter's own command line (`pip install skfitter==1.1.5`, then
`skfitter --help`; its manual and source: [SKFitter on PyPI](https://pypi.org/project/skfitter/1.1.5/)). The web app
adds the projects, the jobs on the server, the plots and the hand-off to Properties and NEGF Transport.

The walk-through uses the illustrative project **Graphene-on-hBN** (*Tight Binding → Illustrative projects*):
graphene on monolayer hBN, whose two carbons are no longer equivalent, so the Dirac cone gets a gap of **32 meV** at K.
Its files are in place and its set-up is filled in; **Open as my project** to follow along.

## 1 DFT data

Choose where the band structure comes from, then **Read the DFT data**:

| Source | Files |
| --- | --- |
| **Quantum ESPRESSO files** | the pw.x XML of the bands run (required), its input (the k-path labels), the SCF output (the Fermi energy) and the projwfc.x projections (orbital character); spin-polarised runs: the spin-down projections too |
| **VASP files** | `vasprun.xml` and `KPOINTS` of a run made elsewhere |
| **Import from a DFT project** | a finished run of the [DFT module](DFT.md): its files are copied into this project and read. A DFT project's **Use in SKFitter** does the same from the other side |

Two kinds of side data are optional:

- **Spin texture**: the bands.x spin files of the bands run (`filband` with `.1 .2 .3`); needed to fit or show the
  spin texture.
- **Off-path k-points**: a second bands run from the same SCF at k-points away from the path. They can be fitted, or
  kept unseen to test the model where it was not fitted.

The step shows the DFT bands coloured by orbital family, element or one orbital (*Colour by*), by spin for a
spin-polarised run (*Spin: Overlaid* or side by side), and the lattice of the run. **Next: fit set-up →**.

## 2 Fit set-up

**Orbitals per element**: s, p, d, f by family or single orbitals (`pz`, `d_t2g`, ...), with presets. Graphene-on-hBN:
**pz** on B, N and both C. **Suggest orbitals from the DFT projections** ranks the families the model lacks by their
weight in the fitted bands, with what each would cost in parameters; **Add** puts one into the set-up.

**Bands to fit**: the DFT bands below and above E_F; *Fit only DFT states of the model's orbitals* uses the projections
to leave out vacuum states and bands of other orbitals; a *scissor* shifts the DFT conduction bands.

**Spin**: *Include spin-orbit coupling* (λ per element and p / d / f family, or per subshell). **Magnetism**: the
*magnetic orbitals* carry an exchange splitting δ; magnetic site classes come from the DFT moments (sites with
opposite moments get opposite signs), with one splitting for all, one per class, or the Stoner rule (Δ = I × |m|).
The illustrative project **MnTe-Altermagnet** fits Mn d with opposite moments on the two Mn: about **140 meV**, with
**δ(Mn, d) ≈ 7 eV**.

**Model**: *Non-orthogonal basis* (overlap integrals s\_\*), *Neighbour shells*, *Hopping integrals vs distance* (one
integral per bond type scaled by distance, with a fitted or fixed exponent η, or one per shell), *On-site mixing
allowed by the site symmetry*, the tight-binding electron count.

**Optimiser**: least squares from several starts or differential evolution, a final polish, the k-point stride, and
weights:

- *Emphasise the high-symmetry k-points* and *Emphasise the bands near E_F* (a weight and a width or window);
  Graphene-on-hBN uses **Weights: bands near E_F × 10 (within 1 eV), high-symmetry points × 10**, because the small gap
  matters most;
- *Weight the gaps near E_F*;
- *Fit the off-path k-points*: their weight, and the **held out (share)** that is never fitted (the report's "held
  out" error, and the confidence check M1); not fitted, every off-path point is only checked;
- *Spin texture ⟨σ⟩* (with spin-orbit coupling and the spin files): its weight, window and scale;
- non-orthogonal models: the *overlap floor* (the smallest eigenvalue S(k) may reach).

**Build model** lists the free parameters with their starting values and bounds. The starting values come from a
**published parameter set** (*Starting values and bounds from*: Harrison's universal integrals, NIST atomic data,
DFTB.org sets, or sets the administrator added), from **a saved fit** (*Starting values from a saved fit …*, also one
with fewer shells), or by hand; any parameter can be *Fixed*. *Use saved parameters (no refit)* evaluates a saved fit
on these bands without fitting.

**Run fit ▶** starts the job; *Stop and keep the best so far* ends it early (your plan's time limit does the same).
The plan sets the limits (starts, generations, model size); above them the form says "Not included in your plan".

### The SKFitter recipe box

*SKFitter recipe* on the set-up step (open while the project has no fit, folded after): **Open a recipe or
skfitter.toml…** (or paste one), **Check** it against this project's DFT run and your plan - errors and warnings by
field; a recipe that names DFT files is turned into one naming the project's run, with a note - then **Fill the
set-up form** (nothing runs) or **Run the recipe** (the fit starts with the recipe's starting values, and step 3 shows
its checks, passed or failed). SKFitter's own `skfitter.toml` is read the same way, key by key. The format:
[SKFitter recipe](RECIPES.md#skfitter-recipe-prayoga-skfitter-recipe-version-1).

## 3 Fit result

- **The bands**: DFT and the model on top of each other, with the RMSE over the fitted bands, the error near E_F and at
  the high-symmetry points. Graphene-on-hBN: **4 meV** near E_F, gap at K **33 meV** (DFT 32).
- **The fit report**: parameters that ended at a bound (in orange: widen the bound if that is not intended), the gaps
  near E_F, the held-out error, for a non-orthogonal model the smallest eigenvalue of the overlap, the wall time.
- **Model on the lattice**: hover an atom for its on-site energies, click a bond for its hoppings; **Fitted
  parameters** (*Copy table*).
- **Spin-resolved bands** for spinful models: *Bands by spin* (up / down) or *Spin texture of the bands* (the model's
  ⟨σ⟩ against DFT's).
- **Check confidence**: SKFitter's grades where Berry-phase results are decided - M1 the bands at off-path k-points the
  fit did not see, M2 the gaps near E_F, M3 the orbital character, M4 the basis completeness, M7 (non-orthogonal
  models) the conditioning of the overlap. Amber or red grades are shown again when the model goes on to Properties or
  NEGF: advice, never a block.
- A recipe run shows its **checks**, passed or failed, beside the report.

Downloads: **Download data (.zip)** (the fit's parameters as `.json` and `.txt`, the settings, SKFitter's plot),
**Download figures (.zip)** (each plot as PNG and SVG, with a footer naming the fit, the recipe and the model's
SHA-256) and **Download the recipe (.yaml)**: the fit as an SKFitter recipe, with the set-up, the fitted parameters as
its start, the SHA-256 of the model it made and checks of this fit's errors - to run it again here or from a terminal.

**Use in NEGF Transport →** makes a device project with this fit as its model; **Next: export & properties →**.

## 4 Export & properties

**Export and check** writes the model as Wannier90 files (`_hr.dat`, `_tb.dat`, `_centres.xyz`) and checks them in
the same job: the written model's bands against the fit on the path and at random k-points. An orthogonal model is
exact; a non-orthogonal one is orthogonalised on a k-mesh (*automatic k-mesh* raises it until the bands near E_F agree
to the *band check tolerance*). *Download all (.zip)*.

**Properties of this model →** (on an illustrative project **Continue in Properties →**, with its calculations set
up) makes a [Properties](PROPERTIES.md) project of the fit. **Use in NEGF Transport →** (step 3) makes an
[NEGF](NEGF.md) device project.

## Illustrative projects

Fourteen projects, each with a guide and *Try this* variations: graphene (plain, with spin-orbit coupling, with a
Rashba field), hBN, Graphene-on-hBN, MoS₂, platinum and iron (VASP and Quantum ESPRESSO), cerium and ceria with f
orbitals, MnTe (an altermagnet) and EuMn₂Bi₂. Each is also an SKFitter recipe with checks from its reference fit.

## More

- Recipes, and the chain QE → SKFitter → Properties: [Recipe formats](RECIPES.md).
- The web app's technical notes (developers): `docs/SKFITTER_WEB.md`; the parameter sets: `docs/PARAMETER_SETS.md` (in
  the repository).
- What to cite: *References* in the menu.

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
