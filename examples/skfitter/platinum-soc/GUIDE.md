# Platinum-SOC: spin-orbit coupling and the spin Hall conductivity

**Shows:** VASP files of a spin-orbit calculation, an s p d model with spin-orbit coupling whose λ is fitted, the
spin Hall conductivity on a 3D k-mesh and the spin Berry curvature.

## The material and the DFT data

Face-centred cubic platinum, VASP with spin-orbit coupling (`LSORBIT = .TRUE.`, 500 eV, 24 spinor bands, 10 valence
electrons). Platinum is the classic intrinsic spin Hall metal: its large 5d spin-orbit coupling and the bands near E_F
give a large spin Hall conductivity.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | VASP: `vasprun.xml`, `KPOINTS` | spin-orbit coupling is detected (`LSORBIT`) |
| 2 Set-up | Pt: **s, p, d**; spin-orbit coupling **on** | 9 orbitals × 2 spins = 18 bands |
| | bands **5 below / 0 above** E_F (× 2 for spin = the 10 valence spinor bands) | the d bands and the s-p band through E_F |
| | **3 neighbour shells**, **fit η**, orthogonal | fcc Pt needs more than first neighbours |
| | Starting values: **Harrison**; λ(Pt, p) and λ(Pt, d) free | the d splitting is large enough to be fitted |
| 3 Result | - | about **100 meV**; **λ(Pt, d) ≈ 0.58 eV** |
| 4 Export & properties | **Continue in Properties**: bands with s / p / d weights; **spin Berry curvature** along the path; **spin Hall conductivity**: k-mesh **40 × 40 × 40**, E − E_F from -8 to 5 eV, kT = 0.02 eV, adaptive refinement | |

## What makes the fit work

* The window holds the **valence bands only** (5 below, 0 above): the empty s-p bands high above E_F need more than
  this basis and would pull the d bands out of place.
* **3 shells with η**: with first neighbours only the RMSE stays near 0.5 eV.
* Unlike graphene, λ(Pt, d) is **fitted**: the spin-orbit splittings of the d bands are hundreds of meV, well above
  the fit error. It comes out near the atomic 5d value.

## What makes the calculation work

* **40 × 40 × 40** k-points (64 000, the Base plan's limit) with **adaptive refinement** near band crossings, where
  the integrand is sharply peaked, and a smearing of 0.02 eV.
* Result: **σ^z_xy(E_F) ≈ 1300 (ħ/e) S/cm**, with a maximum just above E_F (24 × 24 × 24 gives about 1240: the value
  is converging). First-principles values are about 2000 (ħ/e) S/cm; the difference comes from the fitted bands
  (the model is not exact near E_F).
* The spin Berry curvature along the path shows where σ comes from: sharp peaks where spin-orbit coupling splits
  nearly degenerate d bands (compare Fig. 2 of Guo et al.).

## Try next

* Increase the SHC k-mesh on the Advanced plan (60³, 80³) to see the convergence.
* Change *Current α / Field β*: σ^z_xy = σ^x_yz = σ^y_zx in a cubic metal.

## References

* G. Y. Guo, S. Murakami, T.-W. Chen and N. Nagaosa, Phys. Rev. Lett. 100, 096401 (2008).
* J. Sinova, S. O. Valenzuela, J. Wunderlich, C. H. Back and T. Jungwirth, Rev. Mod. Phys. 87, 1213 (2015).
