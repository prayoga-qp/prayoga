# Iron: the anomalous Hall conductivity from a Quantum ESPRESSO run

**Shows:** the end of the chain DFT → Tight Binding → Properties inside PRAYOGA: the intrinsic anomalous Hall
conductivity of iron on the fit of the Tight Binding illustrative project **Iron-SOC-QE** (Quantum ESPRESSO,
spin-orbit, moment along z; Fe s p d, exchange on s and d, hoppings per neighbour shell, λ(Fe, d) = 57 meV from the
spin-orbit splittings; RMSE ≈ 200 meV, 24 meV within 0.5 eV of E_F).

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Iron-SOC-QE | Fe s p d with spin, 18 orbitals; a ferromagnetic metal |
| 2 Bands, spin weights | along the path | majority and minority d bands about 2.5 eV apart, mixed where spin-orbit coupling acts |
| 3 AHC | **40 × 40 × 40**, E − E_F from −2 to 2 eV, kT = 0.02 eV, adaptive refinement | **σ_xy(E_F) ≈ −629 S/cm** |

## What the numbers mean

Sign convention (σ_ab = −(e²/ħ)(1/V N_k) Σ f Ω, as Wannier90): the DFT spin polarization (spin-up majority; QE reports it as "magnetization", the spin density, not the physical moment) along +z → σ_xy ≈ −629 S/cm for this fit; the first-principles Wannier model wannier-iron-soc (QE spin polarization along +z) gives ≈ −700 S/cm. Wannier90 tutorial 18 uses −z (`starting_magnetization(1) = -1`) → +757 S/cm, and that tutorial's Wannier model gives σ_xy > 0 in PRAYOGA too. Yao et al.'s 751 S/cm is quoted as a size only.

| Model | σ_xy(E_F) |
| --- | --- |
| this fit (QE, per shell, λ = 57 meV from the splittings) | −629 S/cm |
| the same fit with λ left free (37 meV) | −411 S/cm |
| VASP data, per-shell fit, λ = 60 meV | −615 S/cm |
| first principles (Yao et al., Phys. Rev. Lett. 92, 037204 (2004)) | 751 S/cm in size |
| Wannier90 tutorial 18 (`starting_magnetization(1) = -1`: QE spin polarization along −z) | +757 S/cm |
| experiment (quoted there) | about 1030 S/cm |

* The AHC grows almost linearly with λ(Fe, d) (|σ_xy| 524 / 615 / 695 S/cm for 50 / 60 / 70 meV on the VASP fit), so λ must
  be right: it is taken from the spin-orbit splittings at the high-symmetry points, which the fit cannot resolve.
* Both DFT codes give about 620 S/cm through the model, 16 % below the full-potential value; the minority d bands at
  E_F, which carry most of the Berry curvature, depend on the code and its files by 0.1-0.3 eV.
