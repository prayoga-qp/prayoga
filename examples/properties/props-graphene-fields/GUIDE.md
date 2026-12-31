# Graphene with fields: what each change does to the Berry curvature

**Shows:** the model changes of **Modify model** (Properties' model step) on p_z graphene, and which of them make Berry
curvature: a sublattice mass does, a Zeeman field alone does not.

The project's model is textbook p_z graphene (t1 = −2.7 eV) with a **sublattice mass of 0.2 eV** (+0.1 eV on A,
−0.1 eV on B) - the same change hBN's two different atoms make. It breaks inversion and gaps the Dirac cones; time
reversal still holds.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | Textbook p_z graphene + mass 0.2 eV (see "Changes to the model") | 2 orbitals |
| 2 Bands | along the path | a 0.2 eV gap at K and K′ |
| 3 Berry curvature, map | 120 × 120 | sharp peaks of **opposite sign** at K and K′ |
| 4 Chern numbers | 120 × 120 | **C = 0**, valley Chern **∓0.49** |
| 5 AHC | 120 × 120 × 1 | **zero**: time reversal holds |

## What the numbers mean

* For a massive Dirac cone each valley carries ±½ of Berry flux when the gap is small against the bandwidth: 0.2 eV
  gives ∓0.49, 1 eV gives ∓0.43 (Try this), hBN's 4.7 eV gap only ∓0.14.
* C = C_K + C_K′ = 0, so σ_xy = 0: this is a **valley** Hall insulator, not a Chern insulator. Compare the Haldane model,
  where t2 makes the masses at K and K′ the same sign.

## Try this

| Try | Result |
| --- | --- |
| Mass 1 eV | a larger gap: broader, lower curvature; valley Chern ∓0.43 |
| Shift on one site only (+0.2 eV on A) | the same gap and curvature as the ±0.1 eV mass: only the difference between the sublattices matters |
| Zeeman field 10 T, no mass | spin-split Dirac cones (about 1.2 meV), no gap and no Berry curvature: a field needs spin-orbit coupling to make a Hall effect |

## References

* D. Xiao, W. Yao and Q. Niu, Phys. Rev. Lett. 99, 236809 (2007) - valley-contrasting physics in graphene.
