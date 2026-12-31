# Vacancy in silicon (215 atoms)

Silicon's vacancy in a cell large enough for its levels to stay localised: the formation energy, the (+/0) level and the Jahn-Teller pairing of its neighbours match experiment - and the spin states show where a semi-local functional stops being reliable.

## What was run

- **Neutral** (215 atoms): Vacancy in silicon
- **Host reference** (216 atoms): Vacancy in silicon: host reference (216 atoms)
- **Neutral, moment fixed at 0 (singlet)** (215 atoms): Vacancy in silicon (moment fixed at 0 uB)
- **Charge +1** (215 atoms): Vacancy in silicon: q = +1
- **Charge +1, moment fixed at 1 uB (spin 1/2)** (215 atoms): Vacancy in silicon: q = +1 (moment fixed at 1 uB)

## Against experiment

Experiment: E_f about 3.6 eV (positron annihilation, 3.6 +- 0.2 eV); (+/0) about E_VBM + 0.05 eV; V+: spin 1/2 and a tetragonal (D2d) distortion (EPR, Watkins).

This project: OK: E_f = 3.66 eV against 3.60 eV; (+/0) at E_VBM +0.13 eV (experiment +0.05); V+ neighbours 3.39 - 3.50 A apart (paired), 0.23 uB; moments fixed at the EPR values: q = +0 +13 meV, q = +1 +10 meV.

    q = +1: E_f = 3.521 eV at the VBM (4.234 at the CBM); E_corr +0.017
    q = +0: E_f = 3.655 eV at the VBM (3.655 at the CBM)
    transition levels: (+1/+0) at E_VBM + 0.13 eV
    q = +0: 14 BFGS steps, -0.427 eV, largest move 0.359 A; neighbour distances 3.349 - 3.472 A (spread 0.123); moment 1.44 uB; on the defect and its neighbours 0.865 uB (lowdin); 6 levels in the gap
    q = +1: 23 BFGS steps, -0.328 eV, largest move 0.316 A; neighbour distances 3.389 - 3.504 A (spread 0.115); moment 0.23 uB; on the defect and its neighbours 0.1543 uB (lowdin); 6 levels in the gap
    q = +0: moment fixed at 0 uB: +13 meV against the free run (1.44 uB) - the free state is lower
    q = +1: moment fixed at 1 uB: +10 meV against the free run (0.23 uB) - the free state is lower

## Limits

Spin: EPR finds V0 a singlet and V+ a spin 1/2. With the total moment free, PBE gives V0 1.44 uB and V+ 0.23 uB; with the moment fixed at the EPR values, 0 and 1 uB (the runs 'moment fixed'), the energy is only 10 - 13 meV higher - less than the smearing (27 meV) and the accuracy of the functional. PBE does not tell these spin states apart: its self-interaction error spreads the vacancy's hole over too many atoms, so the levels sit too close together; a hybrid functional (HSE) localises it. The energies and the distortion do not depend on this: the formation energy is within the experimental error, the (+/0) level within 0.1 eV, and the four neighbours pair up (D2d) in both charge states. Cost: about 75 h on 24 cores (each charge state relaxed at Gamma, then a 2 x 2 x 2 run from the relaxed positions; the moment-fixed runs at the same positions) - for the Advanced plan's atoms and time.

## Where to look

- **Formation energy**: the energy against the Fermi level (with the host reference and the element references, which this project holds as runs of its own).
- **Defect levels**: the defect's states in the gap, their occupation and spin, and the moments.
- **Relaxation**: how far each atom moved.

The defect supercell was made with the Defects tab's builder (narrow smearing for a semiconductor, the host's for a metal), as a user would make it.
