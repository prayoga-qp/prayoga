# Si phonons by finite displacements (phonopy) against DFPT

The same silicon as dft-ph-si, by finite displacements: phonopy displaces one atom in a 64-atom supercell, pw.x computes the forces, and the force constants give the dispersion - within a few cm⁻¹ of DFPT at Γ, X and L, with ε∞ from ph.x at Γ.

## What was run

dft-ph-si's recipe - the cell at the experimental lattice, Si.pbe-n-rrkjus_psl.1.0.0.UPF (ultrasoft), 30 / 240 Ry, fixed occupations - with **phonons by finite displacements** (phonopy) instead of DFPT. The default supercell is **2 × 2 × 2 of the cubic cell** (64 atoms, 10.9 Å to the nearest image): Γ, X, W and L lie on its q-grid, so their frequencies are computed, not interpolated. Silicon's symmetry needs **1 displaced supercell** (0.01 Å). ε∞ and the Born charges come from ph.x at Γ on the cell (nac: auto, for an insulator with fixed occupations).

Quantum ESPRESSO 7.5 and phonopy on 4 processes: the supercell SCF 273 s each, the whole run 5.0 min. pw.x's own memory estimate for a supercell: 4.18 GB.

## The result

| Point | Finite displacements (cm⁻¹) | DFPT (cm⁻¹) | Experiment (cm⁻¹) |
| --- | --- | --- | --- |
| Γ (optical) | 514.1 | 514.1 | 518 |
| X (TA, LA = LO, TO) | 140.8 / 409.9 / 461.5 | 139.4 / 409.5 / 461.2 | 150 / 411 / 464 |
| L (TA, LA, LO, TO) | 108.0 / 373.3 / 413.7 / 490.0 | 106.1 / 373.4 / 413.3 / 489.8 | 114 / 379 / 420 / 490 |

DFPT: dft-ph-si's run. Experiment: neutron scattering, Nilsson & Nelin, Phys. Rev. B 6, 3777 (1972).

The two methods agree to within 2 cm⁻¹ at every point; ε∞ = 14.03 as in dft-ph-si. The lowest frequency next to Γ is 0.00 cm⁻¹: no small imaginary acoustic modes, which noisy supercell forces would show there.

This project: OK: X 140.8, 409.9, 461.5 and L 108.0, 373.3, 413.7, 490.0 cm⁻¹ against dft-ph-si's DFPT run (within max(5 cm⁻¹, 2 %)) and neutron scattering (within max(15 cm⁻¹, 8 %)); ε∞ 14.03 from ph.x at Γ; no imaginary modes; regression on the stack run.

## Where to look

- **Phonons** tab of the result: the dispersion and DOS, the method (finite displacements), the supercell and its displacements, and ε∞ and the Born charges from ph.x at Γ.
- The run's files: qe_phonons.json, phonopy's own file qe_phonopy.yaml (the cell, supercell, displacements, forces and NAC - `phonopy-load qe_phonopy.yaml` reads it), and qe_fd_forces.zip (each supercell's forces and pw.x output).
- **Phonons** tab of the form: Method *finite displacements*, the supercell (with which labelled points are computed and which interpolated), the LO-TO term, and the time and memory of a supercell's SCF.
