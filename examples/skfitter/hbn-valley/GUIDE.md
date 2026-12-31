# hBN-Valley: Berry curvature of opposite sign at K and K′

**Shows:** Quantum ESPRESSO files, two elements, a pz model fitted to the states of its own orbitals, and the Berry
curvature as a map over the Brillouin zone.

## The material and the DFT data

Monolayer hexagonal boron nitride: graphene's lattice with boron and nitrogen on the two sublattices (PBE,
pslibrary PAW, 60/480 Ry; `run_qe_2d.sh hbn`). With two different atoms, **inversion symmetry is broken**: the
Dirac cone gets a large gap (**4.70 eV** at K) and the Berry curvature is no longer zero. The k-path Γ-K-M-K′-Γ
contains both valleys.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | QE files | |
| 2 Set-up | B: **pz**, N: **pz**; bands **1 below / 1 above** | the π (on N) and π\* (on B) bands |
| | **Fit only DFT states of the model's orbitals: on** | near Γ the σ bands lie above π and a vacuum state below π\* |
| | 3 shells, fit η, non-orthogonal, **Harrison** | |
| 3 Result | - | about **19 meV**; gap at K **4.68 eV** (DFT 4.70) |
| 4 Export & properties | **Continue in Properties**: **Berry curvature, map**, grid **120 × 120**; Wilson loops around K and K′; valley Chern numbers (120 × 120) | |

The model counts the π electrons of a pz-only model: B 0, N 2 - one filled band.

## What makes the fit work

The **model-state filter**: without it the band window is cut by band number and the pz model is forced onto σ and
vacuum states (RMSE above 0.6 eV). Where the π\* state near Γ lies above the computed bands, those points are left
out of the fit (a gap in the DFT line of the plot).

## What makes the calculation work

The occupied band's curvature peaks at the zone corners, **about -2 Å² at K and +2 Å² at K′**: valley-contrasting,
as for a massive Dirac fermion, Ω(K) ≈ 2(ħv)²/Δ². The map shows lobes of alternating sign at the six corners; the
sum over all bands is zero. Change *Display* to *along the k-path* (spacing 0.005 1/Å) to see the two peaks on the path.

## References

* D. Xiao, W. Yao and Q. Niu, Phys. Rev. Lett. 99, 236809 (2007).
* D. Xiao, M.-C. Chang and Q. Niu, Rev. Mod. Phys. 82, 1959 (2010).
