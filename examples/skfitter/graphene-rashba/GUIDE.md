# Graphene-Rashba: spin-orbit coupling in an electric field, and the way to a quantum anomalous Hall state

**Shows:** a Quantum ESPRESSO calculation in an applied electric field, how small the field-induced Rashba coupling of
graphene is, an s + p fit with spin-orbit coupling - and, continued in Properties, the quantum anomalous Hall
insulator (C = 2) that Rashba and exchange couplings of a substrate make of the fitted model.

## The material and the DFT data

Graphene computed **fully relativistically** with Quantum ESPRESSO in a perpendicular electric field of **0.3 V/Å**
(PBE, `C.rel-pbe-n-kjpaw_psl.1.0.0`, 50/400 Ry, 24 × 24 k-points; QE's sawtooth field, `tefield`;
`tools/qe_2d/run_qe_2d.sh graphene_efield`). Graphene sits in the middle of the cell and the field's sawtooth turns
over in the vacuum; 0.3 V/Å keeps the potential drop across the vacuum (about 2.9 V) below graphene's work function,
so no charge spills into the vacuum. A field removes every symmetry of the run (576 k-points instead of a few dozen).

`efield_summary.txt` lists the four Dirac states at K:

| | the four states at K (relative, μeV) | from them |
| --- | --- | --- |
| no field (a second run, same settings: `efield0_summary.txt`) | −5, −4, +4, +5 | intrinsic (Kane-Mele) λ_SO ≈ **0.9 μeV** |
| **0.3 V/Å** (this project) | −34, −1, +2, +32 | Rashba **λ_R ≈ 11 μeV** (3.7 μeV per V/nm) |

The Rashba term i λ_R (σ × d̂)_z puts the four states at 0, 0, ±3λ_R; a fit of both couplings to the levels gives the
numbers above. Gmitra et al. (PRB 80, 235431 (2009)) find 5 μeV per V/nm, with carbon d states that this
pseudopotential treats differently. The σ (px, py) bands at Γ split by **9.84 meV** (the atomic spin-orbit coupling
of carbon; the Graphene-Spin-Orbit project's run, with another QE version, gives 9.22 meV).

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | QE: `qe_bands.xml`, `qe_bands.in`, `qe_scf.out`, `qe_projwfc_up` | spin-orbit coupling is detected from the XML |
| 2 Set-up | C: **s, p**; spin-orbit coupling **on**; bands 4 below / 1 above; 3 shells, fit η, non-orthogonal | as Graphene-Spin-Orbit |
| | Starting values: **Harrison**; **λ(C, p) fixed at 8.2 meV** | reproduces this run's 9.84 meV σ splitting |
| 3 Result | - | about **125 meV** overall |
| 4 Export & properties | **Continue in Properties**: apply the **Rashba (0.1 eV) and exchange (0.2 eV)** couplings offered there, then bands, Berry curvature, Chern number and AHC | |

## What makes the fit work - and what it cannot see

* **λ is fixed**, as in Graphene-Spin-Orbit: the bands do not determine a few-meV coupling against a 125 meV error.
* **The field is not in the model.** A Slater-Koster model has no term for an applied field, and the micro-eV Rashba
  splitting is far below the fit's resolution. In Properties the Rashba coupling is a **model change** (Modify model:
  Rashba λ_R on the nearest-neighbour p_z bonds), like the exchange field.

## In Properties: the quantum anomalous Hall insulator

**Continue in Properties** opens your fit with the changes offered as one click: Rashba **0.1 eV** and an exchange
field of **0.2 eV** out of plane - the size of the couplings of graphene on a magnetic heavy-metal substrate or with
magnetic adatoms (Qiao et al., PRB 82, 161414 (2010)), set by hand as the spin-orbit coupling of iron is in
Iron-Magnetic. Then: a **0.25 eV** gap, Berry curvature of the same sign at K and K′, **C = +2** and
**σ_xy = −2 e²/h** in the gap. With the field's own λ_R (11 μeV) the gap would be micro-eV: see the Properties
illustrative project **Graphene in a field: from Rashba to C = 2** and its "Try this".

## References

* M. Gmitra, S. Konschuh, C. Ertler, C. Ambrosch-Draxl and J. Fabian, Phys. Rev. B 80, 235431 (2009).
* Z. Qiao, S. A. Yang, W. Feng, W.-K. Tse, J. Ding, Y. Yao, J. Wang and Q. Niu, Phys. Rev. B 82, 161414(R) (2010).
* C. L. Kane and E. J. Mele, Phys. Rev. Lett. 95, 226801 (2005).
