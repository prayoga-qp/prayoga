# Iron-Magnetic: exchange splitting and the anomalous Hall conductivity

**Shows:** VASP files of a spin-polarised (magnetic) calculation, the exchange splitting δ as fit parameters,
spin-orbit coupling added to a model fitted without it, and the anomalous Hall conductivity.

## The material and the DFT data

Body-centred cubic iron, VASP, collinear and spin-polarised (`ISPIN = 2`, no spin-orbit coupling, 8 valence
electrons, about 2.2 μB per atom). The majority and minority bands are shifted apart by the exchange splitting.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | VASP: `vasprun.xml`, `KPOINTS` | spin-polarised: the model is spin-doubled |
| 2 Set-up | Fe: **s, p, d**; **magnetic orbitals: s and d** | one exchange splitting δ per family: δ(Fe, s), δ(Fe, d) |
| | **Spin-orbit coupling: on**; **λ(Fe, d) fixed at 0.06 eV**, λ(Fe, p) fixed at 0 | see below |
| | bands **7 below / 1 above** E_F, **3 shells**, **fit η**, orthogonal, **Harrison** | |
| 3 Result | - | about **140 meV**; **δ(Fe, d) ≈ 2.2 eV** (the magnetic moment of iron) |
| 4 Export & properties | **Continue in Properties**: bands with spin weights; **anomalous Hall conductivity** σxy: k-mesh **40 × 40 × 40**, E − E_F from -2 to 2 eV, kT = 0.02 eV, refinement, all bands | |

## What makes the fit work

* **δ is fitted**: majority and minority bands are fitted together; δ(Fe, d) takes up the 2.2 eV shift of the d
  bands.
* **λ is set by hand**: the DFT run has no spin-orbit coupling, so the bands say nothing about λ. The anomalous Hall
  effect needs both magnetism and spin-orbit coupling, so λ(Fe, 3d) is fixed at a typical atomic value, 60 meV.
  The magnetisation of the model points along z.

## What makes the calculation work

* σxy is the Berry curvature of all occupied states summed over the whole Brillouin zone; it converges slowly because
  the curvature is concentrated where spin-orbit coupling splits band crossings. **40 × 40 × 40** k-points with
  **adaptive refinement** and a 0.02 eV smearing.
* Result: **σxy(E_F) ≈ −608 S/cm**, close in size to the first-principles 751 S/cm of Yao et al. (and about 1030 S/cm
  measured; Yao's value is quoted as a size only). Sign: the DFT spin polarization (spin-up majority; VASP and QE
  report it as "magnetization", the spin density) along +z → σ_xy < 0; the Wannier model wannier-iron-soc (QE spin
  polarization along +z) gives ≈ −700 S/cm. Wannier90 tutorial 18 uses −z (`starting_magnetization(1) = -1`) →
  +757 S/cm.

## Try next

* λ(Fe, d) = 0.03 or 0.08 eV: σxy grows with λ.
* Switch spin-orbit coupling off: the model is still spin-doubled (magnetic) but σxy vanishes.

## References

* Y. Yao, L. Kleinman, A. H. MacDonald, J. Sinova, T. Jungwirth, D. Wang, E. Wang and Q. Niu, Phys. Rev. Lett. 92, 037204 (2004).
* N. Nagaosa, J. Sinova, S. Onoda, A. H. MacDonald and N. P. Ong, Rev. Mod. Phys. 82, 1539 (2010).
