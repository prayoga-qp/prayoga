# Graphene-on-hBN: a 32 meV gap and very tall Berry curvature

**Shows:** three elements with inequivalent sites of the same element, fit weights near E_F, and Berry curvature
that needs a fine path.

## The material and the DFT data

Graphene on monolayer hBN, 1 × 1 (a = 2.48 Å, 3.35 Å between the layers, fixed geometry), in the stacking of lowest
energy: one carbon above boron, the other above the centre of the hBN hexagon (`run_qe_2d.sh graphene_hbn`). The two
carbons are no longer equivalent, and graphene's Dirac cone gets a gap of **32 meV** at K.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 2 Set-up | B, N, C: **pz**; bands **2 below / 2 above** | hBN π, graphene π, graphene π\*, hBN π\* |
| | **Fit only DFT states of the model's orbitals: on** | |
| | 3 shells, fit η, non-orthogonal, **Harrison** | |
| | **Weights: bands near E_F × 10 (within 1 eV), high-symmetry points × 10** | the 32 meV gap matters most |
| 3 Result | - | **4 meV** near E_F, gap at K **33 meV** (DFT 32); about 75 meV overall |
| 4 Export & properties | **Continue in Properties**: **Berry curvature along the path, spacing 0.001 1/Å**; Wilson loops around K and K′; Chern numbers (200 × 200) | |

The two carbons get their own on-site energies (the symmetry analysis finds them inequivalent): their difference is
the "mass" that opens the gap. π electrons: N 2 + C 1 + C 1 = 4, two filled bands.

**Which carbon is lower is not fixed by the fit.** The fit matches band energies, and both carbons are species C, so
the swapped ordering fits the bands about as well (an RMSE of 72-74 meV either way) and the best of the starts can
land on either. DFT's per-atom projections put the valence state at K on the carbon above boron (98 %): a fit with
that carbon lower agrees with them. The sign of the Berry curvature and of the valley Chern numbers follows this
ordering, so check the two on-site energies before using a fit's valley numbers (the Properties illustrative
project's model has the carbon above boron lower).

## What makes the fit work

Without weights the fit spends its effort on the hBN bands far from E_F. With the bands near E_F and the
high-symmetry points counted ten times, the gap at K comes out right; the overall RMSE is only reported, not the
target.

## What makes the calculation work

The curvature at K is **about +4.7 × 10⁴ Å²** and at K′ the same with the opposite sign - 20 000 times larger than in
hBN, as Ω(K) ≈ 2(ħv)²/Δ² predicts for a 140 times smaller gap. The peak is only about 0.005 1/Å wide, so the path
spacing must be 0.001 1/Å. The plot scales its axis to the bulk of the curve, so the peaks run off the top: the data
table and the .dat file hold the full values.

## References

* G. Giovannetti, P. A. Khomyakov, G. Brocks, P. J. Kelly and J. van den Brink, Phys. Rev. B 76, 073103 (2007).
* D. Xiao, W. Yao and Q. Niu, Phys. Rev. Lett. 99, 236809 (2007).
