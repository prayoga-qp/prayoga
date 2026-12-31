# Vacancy in aluminium

The textbook vacancy of a simple metal: its formation energy against positron-annihilation and dilatometry measurements.

## What was run

- **Neutral** (107 atoms): Vacancy in aluminium
- **Host reference** (108 atoms): Vacancy in aluminium: host reference (108 atoms)

## Against experiment

Experiment: E_f = 0.67 eV (positron annihilation, dilatometry: 0.66 - 0.68 eV).

This project: OK: E_f = 0.66 eV against 0.67 eV.

    q = +0: E_f = 0.659 eV (a metal)
    q = +0: 6 BFGS steps, -0.056 eV, largest move 0.042 A

## Where to look

- **Formation energy**: the energy against the Fermi level (with the host reference and the element references, which this project holds as runs of its own).
- **Defect levels**: the defect's states in the gap, their occupation and spin, and the moments.
- **Relaxation**: how far each atom moved.

The defect supercell was made with the Defects tab's builder (narrow smearing for a semiconductor, the host's for a metal), as a user would make it.
