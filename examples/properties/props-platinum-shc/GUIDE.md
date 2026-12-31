# Platinum: the intrinsic spin Hall conductivity

**Shows:** the spin Hall conductivity of the classic spin Hall metal, on the fit of the Tight Binding illustrative project
**Platinum-SOC** (VASP with spin-orbit coupling; s p d, λ fitted; RMSE ≈ 101 meV).

Platinum's 5d bands cross E_F and are split strongly by spin-orbit coupling: the spin Berry curvature has sharp peaks
there, and its Fermi-sea sum is a large spin Hall conductivity.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Platinum-SOC | Pt s p d with spin, 18 orbitals; a metal |
| 2 Bands, s / p / d weights | along the path | the d bands at E_F |
| 3 Spin Berry curvature | path spacing 0.01 1/Å | sharp peaks where spin-orbit coupling splits bands near E_F |
| 4 SHC | **40 × 40 × 40**, E − E_F from −8 to 5 eV, kT = 0.02 eV, refinement | **σ^z_xy(E_F) ≈ 1300 (ħ/e) S/cm**, a maximum just above E_F |

## What the numbers mean

* First-principles values are about 2000 (ħ/e) S/cm; the difference comes from the fitted bands near E_F. 24³ gives
  about 1240: the value is converging.

## Try this

| Try | Result |
| --- | --- |
| SHC vs temperature | four shifted 24³ meshes give error bars; σ changes little from 5 to 300 K |
| 24³ mesh | about 1240 (ħ/e) S/cm |

Fit it yourself in **Platinum-SOC** (Tight Binding - Illustrative Projects) and press *Continue in Properties*.

## References

* G. Y. Guo, S. Murakami, T.-W. Chen and N. Nagaosa, Phys. Rev. Lett. 100, 096401 (2008).
