# Graphene: bands, density of states and effective masses

**Shows:** the electronic family on a fitted model - bands with orbital weights, the DOS and effective masses - and,
with **Try this**, how a sublattice mass turns graphene into an hBN-like valley Hall insulator. The model is the
non-orthogonal p_z fit of the Tight Binding illustrative project **Graphene-Basic** (VASP, 3 shells; RMSE ≈ 47 meV).

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Graphene-Basic | 2 orbitals, non-orthogonal |
| 2 Bands, orbital weights | along the path | π and π* touching at K (the Dirac point at E_F) |
| 3 DOS | 60 × 60 × 1, tetrahedra | zero at E_F, rising linearly; van Hove peaks from the saddle point at M |
| 4 Effective masses | at M, band 0 | a saddle point: **−0.13 mₑ** along one direction and **+1.16 mₑ** along the other |

## What the numbers mean

* The DOS at E_F is zero (to the mesh), with 2.00 electrons per cell below E_F: one filled π band, two spins.
* Graphene's ordinary Berry curvature is zero everywhere: inversion and time reversal together.

## Try this

| Try | Result |
| --- | --- |
| Sublattice mass 0.2 eV | a gap of about 0.2 eV and valley curvature of opposite sign at K and K′; valley Chern ±0.48 |

Fit it yourself in **Graphene-Basic** (Tight Binding - Illustrative Projects) and press *Continue in Properties*.
