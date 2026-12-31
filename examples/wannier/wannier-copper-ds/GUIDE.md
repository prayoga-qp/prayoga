## What this project shows

A **metal**: copper's Fermi level cuts through its s-p band, so there is no gap to separate bands by. The frozen window
must contain E_F (and a little above) so the Fermi surface is kept exactly, and the projections must describe
what the bands are made of: five **d** functions on the atom, and - instead of an s orbital on the atom - two **s
functions in the tetrahedral holes** of the fcc lattice, which describe the free-electron-like s band better
(Wannier90's example 04).

| Choice | Value | Why |
| --- | --- | --- |
| DFT run | the recipe of the DFT illustrative project *Cu (fcc)* | charge density kept |
| Mesh | 6 × 6 × 6 | |
| Projections | Cu: d; s at f = (¼, ¼, ¼) and (−¼, −¼, −¼) | Wannier90 projection lines; num_wann = 7 |
| Bands | 12 | |
| Windows | outer −12 … 25 eV, frozen up to E_F + 2 eV | the d bands and the Fermi surface kept exactly |

## What to look at

* **Spreads and centres:** the d functions are compact (0.35-0.43 Å²) and sit on the atom; the two s functions
  (1.45 Å²) sit in the tetrahedral holes, 1.57 Å from the atom. The quality report flags them as "far from any atom" -
  here that is the point.
* **Results → Bands:** the d bands and the s band at E_F are close (42 meV RMS along the path); the largest
  differences (0.6 eV) are at the top of the frozen window, where the steep s-p band leaves it.

## Try this

* **s and d on the atom**: six functions on the atom - the s function spreads out.
* **Frozen window up to E_F + 1 eV**: the states between 1 and 2 eV are no longer kept exactly.
