# Iron: the anomalous Hall conductivity of a ferromagnet

**Shows:** the intrinsic anomalous Hall conductivity of a ferromagnetic metal - the Berry curvature of all occupied
states summed over the zone - on the fit of the Tight Binding illustrative project **Iron-Magnetic** (VASP,
spin-polarised; Fe s p d, exchange splitting fitted, spin-orbit coupling λ added by hand; RMSE ≈ 143 meV).

Magnetism alone breaks time reversal; spin-orbit coupling couples the spin to the orbital motion. Together they give
a Hall current without a field. The curvature of a metal has sharp spikes where spin-orbit coupling splits bands near
E_F, so the Fermi-sea sum converges slowly.

| Step | What is set for you | What to look for |
| --- | --- | --- |
| 1 Model | the fit of Iron-Magnetic | Fe s p d with spin, 18 orbitals; a metal |
| 2 Bands, spin weights | along the path | majority and minority d bands shifted apart by the exchange splitting δ(Fe, d) ≈ 2.2 eV |
| 3 AHC | **40 × 40 × 40**, E − E_F from −2 to 2 eV, kT = 0.02 eV, adaptive refinement | **σ_xy(E_F) ≈ −608 S/cm**; the largest |σ_xy| ≈ 1100 S/cm about 1.1 eV below E_F |

## What the numbers mean

* Sign convention (σ_ab = −(e²/ħ)(1/V N_k) Σ f Ω, as Wannier90): the DFT spin polarization (spin-up majority; VASP and QE report it as "magnetization", the spin density, not the physical moment) along +z → σ_xy ≈ −608 S/cm for this fit; the first-principles Wannier model wannier-iron-soc (QE spin polarization along +z) gives ≈ −700 S/cm. Wannier90 tutorial 18 uses −z (`starting_magnetization(1) = -1`) → +757 S/cm, and that tutorial's Wannier model gives σ_xy > 0 in PRAYOGA too. Yao et al.'s 751 S/cm is quoted as a size only.

* First-principles calculations give 751 S/cm (Yao et al.) and experiment about 1030 S/cm in size. The fit has λ set by
  hand (the DFT run had no spin-orbit coupling), so the value depends on that choice.
* "Berry curvature of the occupied bands" is not defined for a metal (the number of occupied bands changes over the
  zone): the AHC's Fermi-sea sum is the meaningful quantity.

## Try this

| Try | Result |
| --- | --- |
| No adaptive refinement | a different, less converged value: the spikes need the refinement |
| WannierBerri cross-check | 24³, kT = 0, no refinement - against native with the same settings |

Fit it yourself in **Iron-Magnetic** (Tight Binding - Illustrative Projects) and press *Continue in Properties*.

## References

* Y. Yao, L. Kleinman, A. H. MacDonald, J. Sinova, T. Jungwirth, D. Wang, E. Wang and Q. Niu, Phys. Rev. Lett. 92,
  037204 (2004).
