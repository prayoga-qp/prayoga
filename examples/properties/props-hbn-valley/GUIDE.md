# hBN: valley Berry curvature

**Shows:** the Berry curvature of a crystal without inversion symmetry - opposite at the two valleys K and K′ - on a
fitted model: the p_z fit of the Tight Binding illustrative project **hBN-Valley** (Quantum ESPRESSO, RMSE ≈ 58 meV).

Boron and nitrogen on the two sublattices of the honeycomb lattice break inversion: graphene's Dirac cones get a large
gap (**4.75 eV** at K in the fit, DFT 4.70 eV). Time reversal still holds, so Ω(k) = −Ω(−k): the curvature is equal
and opposite at K and K′ and the anomalous Hall conductivity is zero.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of hBN-Valley | 2 orbitals, non-orthogonal |
| 2 Berry curvature, map | 120 × 120 | **about −2 Å² at K and +2 Å² at K′** (occupied band) |
| 3 Wilson loops | circles around K and K′ | Berry phases equal and opposite |
| 4 Chern numbers | 120 × 120 | **C = 0**; valley Chern **∓0.14** |

## What the numbers mean

* Each valley of a massive Dirac cone carries ±½ only when the gap is small against the bandwidth; for hBN's 4.7 eV
  gap the curvature is spread over the whole zone and C_K is only −0.14. Compare graphene on hBN (a 34 meV gap:
  ∓0.69) and graphene with a 0.2 eV mass (∓0.49).
* Ω(k) depends on the orbital positions in the Bloch phases (here on the atoms); C, C_K − C_K′ and conductivities do not.

## Try this

| Try | Result |
| --- | --- |
| Along the k-path | two peaks of opposite sign on Γ-K-M-K′-Γ |
| WannierBerri cross-check | the same map to ~10⁻⁴ Å² (this fit is non-orthogonal: its H(R) is sampled for WannierBerri) |
| Zeeman field 10 T | time reversal broken, but without spin-orbit coupling σ_xy stays zero |

Fit it yourself in **hBN-Valley** (Tight Binding - Illustrative Projects) and press *Continue in Properties* on its step 4:
the same calculations on your own fit.

## References

* D. Xiao, W. Yao and Q. Niu, Phys. Rev. Lett. 99, 236809 (2007).
