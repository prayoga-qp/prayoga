# Platinum: the spin Hall conductivity from a Quantum ESPRESSO run

**Shows:** the end of the chain DFT → Tight Binding → Properties inside PRAYOGA: the intrinsic spin Hall
conductivity of platinum on the fit of the Tight Binding illustrative project **Platinum-SOC-QE** (Quantum ESPRESSO,
spin-orbit; Pt s p d, hoppings per neighbour shell, λ fitted; RMSE ≈ 28 meV, 16 meV within 0.5 eV of E_F).

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Platinum-SOC-QE | Pt s p d with spin, 18 orbitals; a metal |
| 2 Bands, s / p / d weights | along the path | the d bands crossing E_F, split by spin-orbit coupling |
| 3 Spin Berry curvature | along the path | sharp peaks where split bands come close near E_F |
| 4 SHC | **40 × 40 × 40**, E − E_F from −8 to 5 eV, kT = 0.02 eV | **σ^z_xy(E_F) ≈ 2100 (ħ/e) S/cm** |

## What the numbers mean

| Model | σ^z_xy(E_F) |
| --- | --- |
| this fit (QE, per shell) | 2113 (ħ/e) S/cm |
| VASP data, per-shell fit | 2085 (ħ/e) S/cm |
| VASP data, decay-law fit (*Platinum: spin Hall conductivity*) | 1321 (ħ/e) S/cm |
| first principles (Guo et al., Phys. Rev. Lett. 100, 096401 (2008)) | about 2000 (ħ/e) S/cm |

The decay-law fit puts the bands near E_F more than 100 meV off and the SHC 34 % too low; with hoppings per shell the
bands at E_F are right and the SHC follows, the same from either DFT code.
