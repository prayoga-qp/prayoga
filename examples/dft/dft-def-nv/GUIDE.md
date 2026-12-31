# NV- centre in diamond

The nitrogen-vacancy centre: a spin triplet with its spin on the three carbons next to the vacancy, as EPR measures it, and its levels in diamond's gap.

## What was run

- **Charge -1** (127 atoms): NV- centre in diamond: q = -1
- **Host reference** (128 atoms): NV- centre in diamond: host reference (128 atoms)
- **N reference** (2 atoms): N reference (N2 molecule)

## Against experiment

Experiment: S = 1 (2 Bohr magnetons); most of the spin on the three C next to the vacancy (EPR hyperfine).

This project: OK: 2.00 uB (S = 1); 1.66 uB on the three C next to the vacancy.

    q = -1: E_f = 8.053 eV at the VBM (3.905 at the CBM); E_corr +0.529
    q = -1: 5 BFGS steps, -0.715 eV, largest move 0.136 A; moment 2.00 uB; on the defect and its neighbours 1.6664 uB (lowdin), on its C neighbours 1.66; 6 levels in the gap

## Where to look

- **Formation energy**: the energy against the Fermi level (with the host reference and the element references, which this project holds as runs of its own).
- **Defect levels**: the defect's states in the gap, their occupation and spin, and the moments.
- **Relaxation**: how far each atom moved.

The defect supercell was made with the Defects tab's builder (narrow smearing for a semiconductor, the host's for a metal), as a user would make it.
