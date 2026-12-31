# Al(111): work function and surface energy

The close-packed face of a simple metal: its work function from the vacuum level of the electrostatic potential, and its surface energy against the bulk.

## What was run

- **Slab** (9 atoms): Al(111) slab
- **Oriented bulk reference** (1 atoms): Al (Fm-3m) (111) 1x1: oriented bulk (1 atoms)

## Against experiment

Experiment: work function 4.24 - 4.26 eV (photoemission); surface energy 1.14 J/m^2 (liquid-metal surface tension, averaged over faces).

This project: OK: work function 4.09 eV against 4.25 eV; surface energy 0.80 J/m^2 (experiment 1.14, face-averaged).

    work function 4.085 eV (top) / 4.085 eV (bottom); vacuum flat to 0.023 eV
    surface energy 0.804 J/m^2 (both relaxed; unrelaxed 0.807), relaxation -0.0023 eV
    relaxation: 4 BFGS steps, largest move 0.015 A

PBE puts the work function of simple metals 0.1 - 0.2 eV low and their surface energies 20 - 30 % below the face-averaged experimental values; Al(111) hardly relaxes.

## Where to look

- **Work function**: the planar-averaged potential along the normal, the Fermi level and the vacuum levels (with the dipole correction, one per face).
- **Surface energy** (a clean slab): against the oriented bulk reference, held as a run of this project.
- **Relaxation**: how far each atom moved.

The slabs were made with the Surfaces tab's builder from the bulk crystal (balanced protocol, the experimental lattice constant), as a user would make them.
