# Graphene in a field: from a Rashba splitting to C = 2

**Shows:** the full chain Quantum ESPRESSO → Tight Binding → Properties for the quantum anomalous Hall effect of graphene:
what a perpendicular electric field does in the DFT, why it is far too weak on its own, and what Rashba and exchange
couplings of a magnetic heavy-metal substrate make of the fitted model: **C = 2**, σ_xy = −2 e²/h.

## The DFT data and the fit

The model is the fit of the Tight Binding illustrative project **Graphene-Rashba**: graphene with spin-orbit coupling in a
**0.3 V/Å** field (Quantum ESPRESSO, `tools/qe_2d/run_qe_2d.sh graphene_efield`; C s p, λ fixed, RMSE ≈ 125 meV). In
the DFT the field splits the four Dirac states at K by **66 μeV**: a fit of the Kane-Mele model with the Rashba term
gives **λ_R = 11 μeV** (3.7 μeV per V/nm; Gmitra et al. find 5 μeV per V/nm) and an intrinsic λ_SO of 0.9 μeV. The fit
itself has no field term: micro-eV are far below its 125 meV error.

## The calculations

The project adds, with **Modify model**, a Rashba coupling **λ_R = 0.1 eV** on the p_z orbitals and an exchange field
of **0.2 eV** out of plane - the size of the couplings of graphene on a magnetic heavy-metal substrate or with magnetic
adatoms (Qiao et al. used Fe adatoms). They are set by hand, as the spin-orbit coupling of iron is in the Iron-Magnetic
project.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit + Rashba 0.1 eV + exchange 0.2 eV | 16 orbitals (C s p with spin) |
| 2 Bands, spin weights | ±1.5 eV | a **0.25 eV** gap at K and K′ |
| 3 Berry curvature, map | 120 × 120 | the same sign at K and K′ |
| 4 Chern numbers | 90 × 90 | **C = +2**, each valley +1 |
| 5 AHC | 150 × 150 × 1 | **σ_xy = −2 e²/h** from about −0.1 to +0.1 eV |

The fitted s p model gives the same answer as the textbook p_z model (**Graphene: quantum anomalous Hall**): the
physics is in the p_z bands at K.

## Try this

| Try | Result |
| --- | --- |
| The DFT field's own Rashba (11 μeV) | C is still 2 on the mesh, but the gap is micro-eV: the smallest gap on the mesh falls as the mesh is refined (26 meV at 90², 3.6 meV at 300²) - nothing measurable |
| λ_R = 0.05 eV, exchange 0.1 eV | C = +2, a 0.13 eV gap |
| No exchange | no gap at K, σ_xy = 0 |
| Exchange reversed | C = −2, σ_xy = +2 e²/h |

## References

* Z. Qiao et al., Phys. Rev. B 82, 161414(R) (2010).
* M. Gmitra, S. Konschuh, C. Ertler, C. Ambrosch-Draxl and J. Fabian, Phys. Rev. B 80, 235431 (2009).
* C. L. Kane and E. J. Mele, Phys. Rev. Lett. 95, 226801 (2005).
