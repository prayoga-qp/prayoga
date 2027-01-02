# Wannier functions: tight-binding models from DFT with Wannier90

**Wannier functions** (under *Tight Binding*) turns a DFT band structure into a tight-binding model with
[Wannier90](https://wannier.org): localised functions chosen by their projections, a Hamiltonian H(R) between them,
and a report on how good the model is. The model is used like a Slater-Koster fit: **Continue in Properties** (Berry
curvature, Hall conductivities, transport) or **Use in NEGF Transport** (devices).

Three routes into a project:

| Route | Start from | What runs on the server |
| --- | --- | --- |
| **A - a DFT run** | a finished run of one of your DFT projects (or a DFT project's **Wannierise this run**) | a non-self-consistent run on the full k-mesh, `pw2wannier90.x`, `wannier90.x` - from the DFT run's own SCF |
| **B - your files** | `.win`, `.amn`, `.mmn`, `.eig` made elsewhere (Quantum ESPRESSO, VASP), per spin channel | `wannier90.x` |
| **C - a finished model** | `_hr.dat` with the `.wout` (or the `.win` and `_centres.xyz`) | only reading the model |

Route A needs the Advanced plan and counts in your monthly QE hours; route B runs `wannier90.x` on the server's
Quantum ESPRESSO worker without QE hours; route C only reads files. One Wannier job runs at a time per user.

The walk-through uses the
illustrative project **Graphene-pz-Wannier** (*Tight Binding → Illustrative projects*, under the Slater-Koster ones):
it opens with its DFT run and its Wannier run finished.

## The steps (route A)

1. **Source** - choose the DFT run: its spin and the projections it has are shown.
2. **Mesh** - n1 × n2 × n3, with *Quick* and *Accurate* suggestions from the cell (one point across a vacuum), the
   number of k-points against your plan and a time estimate; the number of bands to use and to exclude.
   Graphene: **18 × 18 × 1** (a 12 × 12 mesh lands in a poor minimum - a *Try this*).
3. **Projections** - per element: shells, single p or d orbitals, hybrids (sp³, sp²); the number of Wannier functions
   follows. Graphene: **C: p_z**, two functions.
4. **Windows** - isolated bands, or **disentanglement** with an outer and a frozen window. The DFT bands are coloured
   by their weight on the chosen orbitals, the two windows drawn on them (drag them, or **Use the suggestion**), and
   the checks say when a window holds too few or too many bands at some k. Graphene's π bands cross the σ bands, so
   no window holds them alone: outer **−25 … 15 eV**, frozen **E_F ± 2.5 eV** (only the two π bands there).
5. **Run** - the summary, all checks, **the recipe that runs** (as text: edit it, or download it), the `.win` that
   will run, the QE hours and the queue. **Where it runs** (1.0.1, route A): the queue, the processes and the rough
   time of each step (the DFT part when its density is no longer kept, the nscf, pw2wannier90.x, wannier90.x), the
   nscf's k-point pools, and "calibrated on N runs here" once the server has finished a few. **Queue**: Automatic,
   Main or Small, as on the DFT page (where the server has a small worker and your plan allows it). While Wannier90
   runs, the spread is shown as it falls.
6. **Results** - see below.

A **Wannier recipe** box above the steps opens a recipe file (`prayoga-wannier-recipe`) and fills the steps from it;
**Teaching notes** (a switch above the steps) explain gauge freedom, the mesh as a supercell, projections as a
starting guess, disentanglement and localisation, and how to judge a model.

## The results: is the model good?

| Tab / number | Look for |
| --- | --- |
| **Ω** and its parts | the total spread and how it splits; a run that has not converged says so |
| **Bands** | the model on the DFT bands, the frozen window shaded: inside it they should agree closely. Graphene: **24 meV** along the path (exact on the mesh) |
| **Spreads and centres** | each function's spread and where it sits in the cell. Graphene: two equal functions of **1.44 Å²** on the atoms |
| **Decay** | the largest \|H(R)\| against \|R\|: hoppings should fall off. Graphene: from 2.8 eV to below 1 meV at about 26 Å |
| **Convergence** | Ω_I during the disentanglement and Ω during the localisation |
| **Warnings** | the quality report: a large imaginary part, a band error above the window's, hoppings at the edge of the Wigner-Seitz supercell (the mesh is too coarse for the model's range) |

Then:

- **More iterations** from the run's checkpoint, or **Make the model again** with a hopping cut-off (NEGF leads must
  be as long as the longest hopping kept: drop the meV ones).
- **Model file**, **Download data (.zip)** (the `.win`, `.wout`, `_hr.dat`, the model, the summary, the recipe) and
  **Download figures (.zip)**.
- **Files for postw90 / WannierBerri** - the run's own matrices for Properties' w90 route and postw90.x (Advanced plan).
- **Export for another server** - one zip that another PRAYOGA (or your laptop's) imports as if the run had been made
  there: Properties → Model → **Wannier run (zip)**, checked on import (cell, spin, the model's SHA-256, the subspace
  energies against the model).
- **Continue in Properties →** / **Use in NEGF Transport →** - a new project with a copy of the model.

## Spin

- **Collinear** (a spin-polarised DFT run): one Wannierisation per spin from one nscf, one spin-doubled model.
- **Spinors** (a spin-orbit or non-collinear run): spinor projections, and the spin matrices σ(R) with the model, so
  Properties can compute spin textures, spin Berry curvature and the spin Hall conductivity, and add a Zeeman field.
  The **spin-degeneracy check** warns when a model that should be spin-degenerate is not.

## Routes B and C

The **Help** panel of these routes says how to make the files: Quantum ESPRESSO (kmesh.pl, the nscf run,
`wannier90.x -pp`, `pw2wannier90.x`) or VASP (`LWANNIER90`), and which Wannier90 outputs a model needs (`write_hr`,
`write_xyz`). Upload the files, **Pick the uploads by name**, give E_F, and run (B) or read (C).

## Illustrative projects

| Project | Shows |
| --- | --- |
| Graphene-pz-Wannier | two p_z functions disentangled from the σ bands they cross |
| Silicon-sp3-Wannier | eight sp³ hybrids of the valence and lowest conduction bands, centred on the bonds |
| Copper-d-s-Wannier | a metal: five d functions on the atom and two s functions in the tetrahedral holes |
| GaAs-s-p-Wannier | eight s and p functions with the Ga 3d semicore bands left out |
| Iron-s-p-d-Wannier | ferromagnetic iron: nine functions per spin, one spin-doubled model |
| Iron-spin-orbit-Wannier | eighteen spinor functions with σ(R); its Properties recipe holds iron's AHC (−750 ± 10 S/cm) |
| Bilayer-graphene-gate-Wannier | the position matrices r(R): a field across the layers opens a gap, against DFT in a field |

The recipe format, field by field: [RECIPES.md](RECIPES.md#wannier-recipe-prayoga-wannier-recipe-version-1).
Technical reference: [docs/WANNIER.md](../WANNIER.md).

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
