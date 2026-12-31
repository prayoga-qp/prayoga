# MgO phonons by finite displacements: LO-TO from ph.x at Γ

A polar crystal by finite displacements: two displaced 64-atom supercells give the short-range force constants, and ε∞ and the Born charges from ph.x at Γ give the LO-TO term - the same TO / LO at Γ as DFPT (dft-ph-mgo) to 0.2 cm⁻¹.

## What was run

dft-ph-mgo's recipe - the PAW files Mg.pbe-n-kjpaw_psl.0.3.0.UPF and O.pbe-n-kjpaw_psl.0.1.UPF, 50 / 400 Ry, fixed occupations - by finite displacements on **2 × 2 × 2 of the cubic cell** (64 atoms, 8.4 Å; Γ, X, W, L on its q-grid). The default would be 4 × 4 × 4 of the primitive cell (128 atoms), about six times as long. **2 displaced supercells** (one Mg, one O). The **LO-TO term** comes from ph.x at Γ on the cell: ε∞ and the Born charges, which phonopy adds as the non-analytic term.

Quantum ESPRESSO 7.5 and phonopy on 4 processes: the supercell SCF 146 s each, the whole run 5.3 min. pw.x's own memory estimate for a supercell: 1.94 GB.

## The result

| Point | Finite displacements (cm⁻¹) | DFPT (cm⁻¹) | Experiment (cm⁻¹) |
| --- | --- | --- | --- |
| Γ (TO, LO next to Γ) | 396.7 / 701.2 | 396.5 / 701.1 | 396 / - |
| X (LO last) | 286.7 / 420.6 / 449.9 / 550.1 | 286.7 / 420.6 / 449.8 / 550.2 | - / - / - / 554.0 |
| LO at (0.1, 0.1, 0.1) 2π/a | 695.7 | 696.0 | 724.8 ± 8.3 |

DFPT: dft-ph-mgo's run. Experiment: TO at Γ 396 cm⁻¹: He et al., Phys. Rev. B 89, 064305 (2014), Table VII (experiment; LO 710 there). LO by neutron scattering at room temperature: Sangster, Peckham & Saunderson, J. Phys. C 3, 1026 (1970), Table 1 - no point at Γ; 21.73 ± 0.25 THz (724.8 cm⁻¹) at q = (0.1, 0.1, 0.1) 2π/a and 16.61 ± 0.20 THz (554.0 cm⁻¹) at X; ε∞ 2.96 from its Table 4 (experiment; n² = 3.01 from n = 1.736, Hofmeister, Keppel & Speck, MNRAS 345, 16 (2003)). Z* is not measured: 1.96 is derived from TO 396, LO 710 and ε∞ 3.0 through the LO-TO relation (1.95-1.99 over the measured values).

**LO-TO splitting.** ε∞ 3.12 and Z*(Mg) 1.96 from ph.x at Γ, phonopy's non-analytic term: LO 700.4 cm⁻¹ next to Γ. The supercells alone give the TO mode; the “Without the LO-TO term” try shows the LO mode falling onto it.

This project: OK: TO 396.7 and LO 700.4 cm⁻¹ at Γ and X against dft-ph-mgo's DFPT run (within max(5 cm⁻¹, 2 %)); TO against 396 (He et al.), LO 695.7 at (0.1, 0.1, 0.1) 2π/a and 550.1 at X against Sangster's 724.8 and 554.0 (within 8 %); ε∞ 3.12, Z*(Mg) 1.96 from ph.x at Γ; regression on the stack run.

## Where to look

- **Phonons** tab of the result: the dispersion and DOS, the method (finite displacements), the supercell and its displacements, and ε∞ and the Born charges from ph.x at Γ.
- The run's files: qe_phonons.json, phonopy's own file qe_phonopy.yaml (the cell, supercell, displacements, forces and NAC - `phonopy-load qe_phonopy.yaml` reads it), and qe_fd_forces.zip (each supercell's forces and pw.x output).
- **Phonons** tab of the form: Method *finite displacements*, the supercell (with which labelled points are computed and which interpolated), the LO-TO term, and the time and memory of a supercell's SCF.
