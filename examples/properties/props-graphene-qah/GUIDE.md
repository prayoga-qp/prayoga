# Graphene: the quantum anomalous Hall effect

**Shows:** how two ingredients that do nothing on their own - Rashba spin-orbit coupling and an exchange field -
together give graphene a quantised Hall conductivity without a magnetic field: C = 2, σ_xy = −2 e²/h.

Qiao, Yang, Feng, Tse, Ding, Yao, Wang and Niu (PRB 82, 161414 (2010)) showed that graphene with Rashba coupling (from
a substrate or adatoms) and an exchange field (from magnetic proximity) becomes a Chern insulator. The exchange field
splits the spin-up and spin-down Dirac cones so that they cross near K and K′; Rashba coupling, which flips the spin
as an electron hops, mixes them where they cross and opens a gap. Both valleys get the same sign of Berry curvature,
so their Chern numbers add up instead of cancelling.

The model is textbook p_z graphene with two **Modify model** changes: Rashba **λ_R = 0.1 eV** (i λ_R (σ × d̂)_z on the
nearest-neighbour bonds) and an exchange field of **0.2 eV** out of plane (+0.2 eV σ_z on every orbital).

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | p_z graphene + Rashba 0.1 eV + exchange 0.2 eV | 4 orbitals (p_z up and down on A and B) |
| 2 Bands, spin weights | along the path, ±1.5 eV | the spins split by the exchange, mixed where they cross: a **0.23 eV** gap at K and K′ |
| 3 Berry curvature, map | 120 × 120 | the **same sign** at K and K′ |
| 4 Chern numbers | 90 × 90 | **C = +2**: each valley +1 |
| 5 AHC | 150 × 150 × 1, E − E_F from −0.6 to 0.6 eV | a plateau **σ_xy = −2 e²/h** across the gap |

## Try this

| Try | Result |
| --- | --- |
| Exchange reversed | C = −2, σ_xy = +2 e²/h |
| Exchange in the plane | C = 0, σ_xy = 0: the magnetisation must point out of the plane |
| No Rashba | a metal (the cones only shift), σ_xy = 0 |
| No exchange | time reversal: no gap at K, σ_xy = 0 |
| λ_R = 0.2 eV, exchange 0.1 eV | still C = +2, a 0.18 eV gap |

## How big are these couplings in real graphene?

A perpendicular electric field gives pristine graphene a Rashba coupling of only micro-electronvolts: see the
**Graphene-Rashba** Tight Binding project, where Quantum ESPRESSO finds it for a 0.3 V/Å field. The tenths of an eV used
here need a heavy-metal substrate or adatoms; the exchange field needs a magnetic substrate or magnetic adatoms (Qiao
et al.'s Fe adatoms). For a quantised plateau the gap must also be larger than the temperature and the disorder.

## References

* Z. Qiao, S. A. Yang, W. Feng, W.-K. Tse, J. Ding, Y. Yao, J. Wang and Q. Niu, Phys. Rev. B 82, 161414(R) (2010).
* C. L. Kane and E. J. Mele, Phys. Rev. Lett. 95, 226801 (2005) - the Rashba term.
