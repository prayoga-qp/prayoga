# MgO phonons: LO-TO splitting, Born charges and ε∞

A polar crystal: the optical mode at Γ splits into a transverse (TO) and a longitudinal (LO) mode through the macroscopic field, which DFPT gets from ε∞ and the Born effective charges. Phonons on a 4 × 4 × 4 q-mesh against infrared and neutron data.

## What was run

dft-mgo's cell at the experimental lattice (not relaxed with PBE: PBE's own lattice constant differs by about 1 %, which moves the frequencies by a few per cent), its PAW files (Mg.pbe-n-kjpaw_psl.0.3.0.UPF, O.pbe-n-kjpaw_psl.0.1.UPF) and cutoffs (50 / 400 Ry) and its band path, with **fixed occupations**. SCF k-mesh 8 × 8 × 8, conv_thr 1e-12 Ry; phonons on a **4 × 4 × 4 q-mesh**, **tr2_ph 1e-16** (a polar crystal), ε∞ and the Born charges at Γ (dielectric auto: on with fixed occupations), acoustic sum rule *crystal*, the DOS on 20³.

Quantum ESPRESSO 7.5 on 4 processes: ph.x 2.2 min, the whole run 2.6 min.

## The result

| | This run | Experiment |
| --- | --- | --- |
| TO at Γ (cm⁻¹) | 396.5 | 396 |
| LO at (0.1, 0.1, 0.1) 2π/a (cm⁻¹) | 696.0 | 724.8 ± 8.3 |
| LO at X (cm⁻¹) | 550.2 | 554.0 ± 6.7 |
| LO next to Γ (cm⁻¹) | 700.3 | - (no neutron point at Γ) |
| ε∞ | 3.12 | 2.96 |
| Z*(Mg) | 1.96 | 1.96 (derived) |

Experiment: TO at Γ 396 cm⁻¹: He et al., Phys. Rev. B 89, 064305 (2014), Table VII (experiment; LO 710 there). LO by neutron scattering at room temperature: Sangster, Peckham & Saunderson, J. Phys. C 3, 1026 (1970), Table 1 - no point at Γ; 21.73 ± 0.25 THz (724.8 cm⁻¹) at q = (0.1, 0.1, 0.1) 2π/a and 16.61 ± 0.20 THz (554.0 cm⁻¹) at X; ε∞ 2.96 from its Table 4 (experiment; n² = 3.01 from n = 1.736, Hofmeister, Keppel & Speck, MNRAS 345, 16 (2003)). Z* is not measured: 1.96 is derived from TO 396, LO 710 and ε∞ 3.0 through the LO-TO relation (1.95-1.99 over the measured values).

**LO-TO splitting.** At Γ itself a polar crystal's optical mode depends on the direction from which q goes to zero: the longitudinal mode carries a macroscopic electric field that the transverse modes do not. q2r.x and matdyn.x add this non-analytic term from ε∞ and Z*: TO 396.5 cm⁻¹, LO 700.3 cm⁻¹ - the jump at Γ in the dispersion. The “Without ε∞ and the Born charges” try shows what goes missing.

This project: OK: TO 396.5 cm⁻¹ at Γ against 396 (He et al.); LO 696.0 at (0.1, 0.1, 0.1) 2π/a and 550.2 at X against Sangster's neutron 724.8 and 554.0 (within 8 %); ε∞ 3.12 against 2.96 ± 0.35; Z*(Mg) 1.96 against 1.96 ± 0.15 (derived, not measured); regression on the stack run.

## Where to look

- **Phonons** tab of the result: the dispersion with the DOS beside it (cm⁻¹, THz or meV), the frequencies at Γ with the acoustic sum rule (*ph.x's own* shows them without), and for an insulator ε∞ and the Born charges.
- The run's files: qe_phonons.json (the dispersion, DOS, Γ), the dynamical matrices and force constants (qe_ph_dyn.zip, for your own q2r.x / matdyn.x), matdyn.x's `ph_mgo.freq`, `ph_mgo.freq.gp` and `ph_mgo.phdos`; *Download figures* has the dispersion and the DOS as PNG and SVG.
- **Phonons** tab of the form: the q-mesh, tr2_ph, the sum rule, ε∞ / Born charges and the DOS, with ph.x's estimated time.
