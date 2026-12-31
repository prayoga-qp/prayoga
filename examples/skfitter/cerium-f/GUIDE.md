# Cerium-f: f orbitals in a metal

**Shows:** Quantum ESPRESSO files, f orbitals together with s and d on one atom (s-f, d-f and f-f integrals), and
starting values from the NIST atomic data.

## The material and the DFT data

γ-cerium, face-centred cubic (a = 5.161 Å), Quantum ESPRESSO (PBE, SSSP, no spin-orbit coupling; `tools/qe_f_material`).
Cerium has one 4f electron: a narrow 4f band at the Fermi level, hybridised with the 5d and 6s bands. Colour the DFT
bands by orbital family in step 1 to see the f band.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | QE files | the projections include f (l = 3) |
| 2 Set-up | Ce: **s, d, f** (13 orbitals) | the 6s, 5d and 4f valence; the 5s 5p semicore states stay out |
| | bands **2 below / 8 above** E_F | the occupied s-d bands and the 4f band with 5d above |
| | **2 shells**, orthogonal, η fixed | |
| | Starting values: **NIST** (atomic energies, shifted to the DFT band centres) | the f on-site energy starts next to the f band |
| 3 Result | - | about **180 meV** overall, **80 meV** near E_F; the f on-site energy sits close to E_F |
| 4 Export & properties | Wannier export 8 × 8 × 8, band check; **Continue in Properties**: bands with s / p / d / f weights, projected DOS | press *Export and check*, then *Continue in Properties* |

## What makes the fit work

* The f shell adds its own two-centre integrals: s-f (σ), d-f (σ, π, δ) and f-f (σ, π, δ, φ). The 4f orbitals are
  compact, so the f-f integrals stay small (tens of meV) and the f band is narrow.
* The **NIST** starting values place e(Ce, f) near the f band from the start.

## Try next

* Leave out f (s, d only) and compare the fit near E_F.
* Look at the fitted f-f integrals: σ > π > δ > φ in size.

## References

* J. C. Slater and G. F. Koster, Phys. Rev. 94, 1498 (1954) - the two-centre integrals, including f.
* S. Kotochigova, Z. H. Levine, E. L. Shirley, M. D. Stiles and C. W. Clark, Phys. Rev. A 55, 191 (1997) - NIST atomic reference data.
