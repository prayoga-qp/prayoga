# Cu(111): work function and surface energy

A noble-metal face: its work function and surface energy, and the Shockley surface state in the projected bulk gap at Gamma.

## What was run

- **Slab** (9 atoms): Cu(111) slab
- **Oriented bulk reference** (1 atoms): Cu (Fm-3m) (111) 1x1: oriented bulk (1 atoms)

## Against experiment

Experiment: work function 4.94 eV (photoemission); surface energy 1.79 J/m^2 (averaged over faces).

This project: OK: work function 4.80 eV against 4.94 eV; surface energy 1.29 J/m^2 (experiment 1.79, face-averaged).

    work function 4.799 eV (top) / 4.799 eV (bottom); vacuum flat to 0.018 eV
    surface energy 1.294 J/m^2 (both relaxed; unrelaxed 1.300), relaxation -0.0040 eV
    relaxation: 13 BFGS steps, largest move 0.049 A

The work function within 0.15 eV of experiment; the surface energy about 30 % low, as PBE is known to give for the noble metals.

## Where to look

- **Work function**: the planar-averaged potential along the normal, the Fermi level and the vacuum levels (with the dipole correction, one per face).
- **Surface energy** (a clean slab): against the oriented bulk reference, held as a run of this project.
- **Relaxation**: how far each atom moved.

The slabs were made with the Surfaces tab's builder from the bulk crystal (balanced protocol, the experimental lattice constant), as a user would make them.
