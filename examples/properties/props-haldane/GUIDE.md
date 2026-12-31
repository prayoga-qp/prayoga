# Haldane model: a Chern insulator without a magnetic field

**Shows:** the Berry-phase family on the textbook Chern insulator - a Berry curvature map, the Chern number, and the
anomalous Hall conductivity quantised at e²/h - and, with **Try this**, its phase diagram.

Haldane's model (PRL 61, 2015 (1988)) is graphene's p_z band with two additions: a complex next-nearest-neighbour
hopping t2 e^{±iφ} (counter-clockwise on A, clockwise on B), which breaks time reversal with no net magnetic flux
through the cell, and a sublattice mass ±M, which breaks inversion. With t1 = −2.7 eV, **t2 = 0.1 eV, φ = 90°, M = 0**
the Dirac cones at K and K′ open a gap of 6√3 t2 ≈ **1.04 eV**, with the same sign of mass at both valleys.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | Textbook model: Haldane, t2 = 0.1 eV, φ = 90°, M = 0 | 2 orbitals, spinless |
| 2 Bands | along Γ-K-M-K′-Γ | the 1.04 eV gap at K and K′ |
| 3 Berry curvature, map | 100 × 100 | peaks of the **same sign** at K and K′ |
| 4 Chern numbers | 60 × 60 plaquettes | **C = −1**; each valley carries about −½ |
| 5 AHC | 120 × 120 × 1, E − E_F from −3 to 3 eV | a plateau **σ_xy = +1 e²/h** while E_F is in the gap |

## What the numbers mean

* The Chern number of the occupied band is −1 and σ_xy = −(e²/h) C = **+1 e²/h** in the gap: the sign convention is
  σ_xy = −(e²/ħ)(1/V N_k) Σ f_n Ω_n (the same as the former step 4 of the Slater-Koster fit and WannierBerri). In S/cm the value depends on the
  cell height (20 Å of vacuum here); the sheet value in e²/h does not.
* Away from the gap the plateau falls off: once E_F is in a band, the Hall conductivity is no longer quantised.
* Ω(k) itself depends on where the orbitals are placed in the Bloch phases (here on their atoms); C and σ do not.

## Try this: the phase diagram

The model is topological for |M| < 3√3 |t2 sin φ| (0.52 eV here):

| Try | Result |
| --- | --- |
| φ = −90° | C = +1, σ_xy = −1 e²/h: the time-reversed partner |
| M = 0.3 eV | still C = −1; the gaps at K and K′ differ (1.64 / 0.44 eV) |
| M = 3√3 t2 = 0.520 eV | the gap closes at K′: C is not defined, σ_xy(E_F = 0) = ½ e²/h |
| M = 0.8 eV | C = 0, trivial; K and K′ now have opposite curvature |
| φ = 0, M = 0.1 eV | time reversal restored: C = 0, σ_xy = 0; a valley Hall insulator like hBN |

Each makes a new Properties project with the changed model; the calculation named in the try is shown first.

## References

* F. D. M. Haldane, Phys. Rev. Lett. 61, 2015 (1988) - the model.
* T. Fukui, Y. Hatsugai and H. Suzuki, J. Phys. Soc. Jpn. 74, 1674 (2005) - the lattice Chern number used here.
