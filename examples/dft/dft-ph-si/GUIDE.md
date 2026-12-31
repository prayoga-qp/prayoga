# Si phonons: dispersion, DOS and ε∞ by DFPT

The phonon dispersion of silicon along Γ-X-W-K-Γ-L-U-W-L-K|U-X from density-functional perturbation theory on a 4 × 4 × 4 q-mesh, its density of states, and ε∞ - against neutron scattering.

## What was run

dft-si's cell at the experimental lattice (not relaxed with PBE: PBE's own lattice constant differs by about 1 %, which moves the frequencies by a few per cent), its pseudopotential (Si.pbe-n-rrkjus_psl.1.0.0.UPF, SSSP efficiency) and cutoffs (30 / 240 Ry), and its band path. **Fixed occupations** - silicon is an insulator - so pw.x carries only the 4 occupied bands and ph.x also gives ε∞ and the Born charges. SCF k-mesh 8 × 8 × 8, conv_thr 1e-12 Ry; phonons on a **4 × 4 × 4 q-mesh** (8 q-points after symmetry, 6 modes each, and the electric field at Γ), tr2_ph 1e-14, acoustic sum rule *crystal*, the phonon DOS on a 20³ mesh.

Quantum ESPRESSO 7.5 on 4 processes: ph.x 2.0 min, the whole run 2.4 min.

## The result

| Point | This run (cm⁻¹) | Experiment (cm⁻¹) |
| --- | --- | --- |
| Γ (optical) | 514.1 | 518 |
| X (TA, LA = LO, TO) | 139.4 / 409.5 / 461.2 | 150 / 411 / 464 |
| L (TA, LA, LO, TO) | 106.1 / 373.4 / 413.3 / 489.8 | 114 / 379 / 420 / 490 |

Experiment: neutron scattering, Nilsson & Nelin, Phys. Rev. B 6, 3777 (1972), 296 K.

**ε∞ = 14.03** against 11.9 measured: PBE overestimates it, because it underestimates the gap - so ε∞ is checked by regression on this run, not against experiment. The Born charges are zero by symmetry in silicon; ph.x's own values (up to 0.09 on this k-mesh) are made exactly zero by the charge-neutrality sum rule, as the result view shows.

This project: OK: Γ 514.1 cm⁻¹, X 139.4, 409.5, 461.2, L 106.1, 373.4, 413.3, 489.8 cm⁻¹ against neutron scattering (within max(15 cm⁻¹, 8 %)); ε∞ 14.03 by regression only (experiment 11.9: PBE overestimates it through the gap error); no imaginary modes; regression on the stack run.

## Where to look

- **Phonons** tab of the result: the dispersion with the DOS beside it (cm⁻¹, THz or meV), the frequencies at Γ with the acoustic sum rule (*ph.x's own* shows them without), and for an insulator ε∞ and the Born charges.
- The run's files: qe_phonons.json (the dispersion, DOS, Γ), the dynamical matrices and force constants (qe_ph_dyn.zip, for your own q2r.x / matdyn.x), matdyn.x's `ph_si.freq`, `ph_si.freq.gp` and `ph_si.phdos`; *Download figures* has the dispersion and the DOS as PNG and SVG.
- **Phonons** tab of the form: the q-mesh, tr2_ph, the sum rule, ε∞ / Born charges and the DOS, with ph.x's estimated time.
