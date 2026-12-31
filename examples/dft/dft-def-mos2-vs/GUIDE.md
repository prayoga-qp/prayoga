# Sulfur vacancy in MoS2

The commonest defect of MoS2 layers (seen in electron microscopy): its formation energy from the Mo-rich to the S-rich limit, and its empty Mo-d levels in the gap.

## What was run

- **d2_mos2_vs** (47 atoms): D-2 pilot: MoS2: V_S (47 atoms)
- **Host reference** (48 atoms): D-2 pilot: MoS2 host reference (48 atoms)
- **Mo reference** (1 atoms): D-3 pilot: Mo reference (bcc)
- **S reference** (8 atoms): D-3 pilot: S reference (S8 molecule)

## Against experiment

Experiment: the most common point defect of MoS2 layers in STEM; published PBE: about 1.2 - 1.5 eV (Mo-rich) and 2.5 - 3.0 eV (S-rich).

This project: OK: E_f 1.32 eV (Mo-rich) to 2.68 eV (S-rich).

    S-rich: E_f = 2.675 eV
    Mo-rich: E_f = 1.325 eV
    MoS2 formation enthalpy -2.701 eV per formula unit (experiment -2.9 eV)

## Where to look

- **Formation energy**: the energy against the Fermi level (with the host reference and the element references, which this project holds as runs of its own).
- **Defect levels**: the defect's states in the gap, their occupation and spin, and the moments.
- **Relaxation**: how far each atom moved.

The defect supercell was made with the Defects tab's builder (narrow smearing for a semiconductor, the host's for a metal), as a user would make it.
