# Vacancy in silicon

Silicon's vacancy, neutral and positive, in a 63-atom cell: its formation energy and its (+/0) level against experiment - and what a cell this small cannot show.

## What was run

- **Neutral** (63 atoms): Vacancy in silicon
- **Host reference** (64 atoms): Vacancy in silicon: host reference (64 atoms)
- **Charge +1** (63 atoms): Vacancy in silicon: q = +1

## Against experiment

Experiment: E_f about 3.6 eV (positron annihilation, 3.6 +- 0.2 eV); V+: spin 1/2 and a tetragonal (D2d) distortion (EPR, Watkins).

This project: OK: E_f = 3.47 eV against 3.60 eV; (+/0) at E_VBM -0.04 eV (experiment +0.05); V+ neighbours 3.65 - 3.69 A apart (not paired), 0.01 uB.

    q = +1: E_f = 3.507 eV at the VBM (4.082 at the CBM); E_corr -0.074
    q = +0: E_f = 3.472 eV at the VBM (3.472 at the CBM)
    q = +0: 13 BFGS steps, -0.339 eV, largest move 0.241 A; neighbour distances 3.479 - 3.508 A (spread 0.030); 3 levels in the gap
    q = +1: 13 BFGS steps, -0.275 eV, largest move 0.146 A; neighbour distances 3.651 - 3.687 A (spread 0.036); moment 0.01 uB; 6 levels in the gap

## Limits

In 63 atoms the vacancy's three t2 levels interact with their periodic images and spread into a band of about 0.35 eV, so V+ keeps no moment and neither charge state pairs its neighbours: the D2d distortion that EPR finds needs a larger cell, and V+'s spin 1/2 a hybrid functional as well (the 215-atom illustrative project, for the Advanced plan, shows both). The energies are already close: the formation energy and the level converge faster with the cell than the levels' widths.

## Where to look

- **Formation energy**: the energy against the Fermi level (with the host reference and the element references, which this project holds as runs of its own).
- **Defect levels**: the defect's states in the gap, their occupation and spin, and the moments.
- **Relaxation**: how far each atom moved.

The defect supercell was made with the Defects tab's builder (narrow smearing for a semiconductor, the host's for a metal), as a user would make it.
