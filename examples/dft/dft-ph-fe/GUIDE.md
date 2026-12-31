# bcc Fe phonons: a magnetic metal by DFPT

Phonons of a magnetic metal: spin-polarised DFPT with smearing on a 4 × 4 × 4 q-mesh, against neutron scattering - H and the upper branches at N agree, the soft modes (N TA₁, P) come out stiffer than measured.

## What was run

dft-fe's cell at the experimental lattice (not relaxed with PBE: PBE's own lattice constant differs by about 1 %, which moves the frequencies by a few per cent), its PAW file (Fe.pbe-spn-kjpaw_psl.0.2.1.UPF, semicore 3s 3p) and cutoffs (90 / 1080 Ry) and its band path. A **collinear ferromagnet** and a **metal**: spin-polarised, Marzari-Vanderbilt smearing 0.02 Ry, SCF k-mesh 16 × 16 × 16, conv_thr 1e-12 Ry; phonons on a **4 × 4 × 4 q-mesh** (8 q-points, 3 modes each; no ε∞ - a metal has none), acoustic sum rule *crystal*, the DOS on 20³. The moment: 2.19 μB per atom (experiment 2.22 μB).

Quantum ESPRESSO 7.5 on 4 processes: ph.x 80.2 min, the whole run 80.9 min.

## The result

| Point | This run (cm⁻¹ / THz) | Experiment (THz) |
| --- | --- | --- |
| H | 286.9 / 8.60 | 8.55 |
| N TA₁, TA₂, L | 174.6 / 210.9 / 295.4 (5.23 / 6.32 / 8.86 THz) | 4.5 / 6.4 / 9.2 |
| P | 233.3 / 6.99 | 6.35 |

Experiment: neutron scattering, Minkiewicz, Shirane & Nathans, Phys. Rev. 162, 528 (1967), 296 K.

**H and the upper branches at N agree with experiment; the soft modes do not.** N TA₁ comes out +16 % and P +10 % above the measured values. H, N and P are points of the 4 × 4 × 4 q-mesh, so these are ph.x's own values, not interpolation. The N point is "particularly challenging for all functionals" in a comparison of LDA, PBE and meta-GGA phonons of bcc Fe (arXiv 2107.11850), and N TA₁ is sensitive to the smearing of the Fermi surface; GGA DFPT with spin polarisation and core corrections reproduces Fe's dispersion well overall (Dal Corso & de Gironcoli, Phys. Rev. B 62, 273 (2000)). This project checks those two modes by regression on its own run, not against experiment.

This project: OK: H 286.9 cm⁻¹ against 285 (8.55 THz) and N 210.9 / 295.4 against 213 / 307 (within 8 %); the soft modes N TA₁ 174.6 and P 233.3 cm⁻¹ against 150 and 212 measured - stiffer (semilocal DFT at N): regression only; no imaginary modes.

## Where to look

- **Phonons** tab of the result: the dispersion with the DOS beside it (cm⁻¹, THz or meV), the frequencies at Γ with the acoustic sum rule (*ph.x's own* shows them without), and for an insulator ε∞ and the Born charges.
- The run's files: qe_phonons.json (the dispersion, DOS, Γ), the dynamical matrices and force constants (qe_ph_dyn.zip, for your own q2r.x / matdyn.x), matdyn.x's `ph_fe.freq`, `ph_fe.freq.gp` and `ph_fe.phdos`; *Download figures* has the dispersion and the DOS as PNG and SVG.
- **Phonons** tab of the form: the q-mesh, tr2_ph, the sum rule, ε∞ / Born charges and the DOS, with ph.x's estimated time.
