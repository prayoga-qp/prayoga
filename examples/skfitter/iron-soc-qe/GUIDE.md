# Iron-SOC-QE: a per-shell fit of fully relativistic iron and its anomalous Hall conductivity

**Shows:** the whole chain inside PRAYOGA - a Quantum ESPRESSO run with spin-orbit coupling (DFT project *Fe - a
ferromagnet with spin-orbit coupling*), a Slater-Koster fit with **hopping integrals per neighbour shell**, and the
anomalous Hall conductivity (AHC) in Properties. It also shows why the spin-orbit constant of a 3d metal is taken from
the spin-orbit splittings rather than from the fit.

## The material and the DFT data

bcc Fe, a = 2.840 Å, PBE, PseudoDojo fully relativistic file, non-collinear with the moment along z (2.26 μB). With
spin-orbit coupling the bands are one list of spinor bands; spin-orbit coupling splits degenerate d levels by
50-70 meV (at Γ: 59 meV for the majority t2g triplet, 53 meV for the minority one).

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | QE files of the DFT project | spinor bands, orbital projections |
| 2 Set-up | Fe: **s, p, d**; **magnetic orbitals: s and d** | exchange splittings δ(Fe, s), δ(Fe, d) |
| | **Spin-orbit coupling: on**, **λ(Fe, d) = 57 meV** (fixed), λ(Fe, p) = 0 | from the spin-orbit splittings, see below |
| | bands **4 below / 1 above** E_F (pairs: 10 spinor bands, -8.4 to 2.8 eV) | the valence s-d bands |
| | **4 shells, hoppings per neighbour shell** (47 parameters) | each shell its own integrals, no distance law |
| | **Emphasise the bands near E_F**: weight 30, window 1 eV | the AHC comes from the bands at E_F |
| | Starting values: the parameter table holds the result of a decay-law fit converted to the shells | a warm start (two stages) |
| 3 Result | - | about **200 meV** overall, **24 meV** within 0.5 eV of E_F |
| 4 Export & properties | **Continue in Properties**: bands with spin weights, **AHC** on a 40³ mesh, -2 to 2 eV | σ_xy(E_F) ≈ **−629 S/cm** (QE spin polarization, reported as "magnetization", along +z) |

## What makes the fit work

* **Hoppings per shell.** The decay law (one integral per bond type, V₀ (d₀/r)^η) reaches about 210 meV with a
  90 meV error near E_F; independent integrals for each of the four shells bring the bands near E_F to 24 meV.
* **Two stages.** A decay-law fit first; its integrals, evaluated at each shell's distance, start the per-shell fit
  ("Starting values from a saved fit …" does this conversion).
* **λ from the splittings, not from the fit.** Left free, λ(Fe, d) comes out at 26-43 meV depending on the weights,
  while the RMSE hardly changes: a 50 meV splitting is smaller than the remaining band errors, so the fit cannot see λ.
  The widths of the spin-orbit-split multiplets at the high-symmetry points (26 multiplets at Γ, H, N, P) are matched
  for λ = 56-57 meV, the value used here. With the free λ (37 meV) the AHC is 411 S/cm; with 57 meV it is 629 S/cm.
* The overall RMSE is larger than near E_F: the s-p band far below and above E_F is fitted less closely, which
  matters little for the AHC.

## How it compares

| | σ_xy(E_F) |
| --- | --- |
| this fit (QE, λ from splittings) | −629 S/cm |
| the VASP-based fit (*Iron-Magnetic*, per shell, λ = 60 meV) | −615 S/cm |
| first principles (Yao et al., Phys. Rev. Lett. 92, 037204 (2004)) | 751 S/cm in size |
| Wannier90 tutorial 18 (`starting_magnetization(1) = -1`: QE spin polarization along −z) | +757 S/cm |
| experiment (quoted there) | 1032 S/cm |

The two DFT codes give the same AHC through the model; it lies about 16 % below the full-potential value. The minority
d bands near E_F, which carry most of the Berry curvature, differ by 0.1-0.3 eV between the codes and the files - the
AHC of iron is known to be sensitive to them. The benchmark that removes the code dependence is a Wannier90 model of
the same QE run (in preparation).
