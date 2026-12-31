# TMD monolayers: spin-orbit coupling and valleys

The valence band at K splits by spin-orbit coupling - 0.15 eV in MoS2, three times more in WSe2: the spin-valley locking behind valleytronics, compared across the four classic TMD monolayers.

## What was run

- **WSe2 with spin-orbit coupling** (3 atoms): WSe2 monolayer with spin-orbit coupling
- **MoS2 with spin-orbit coupling** (3 atoms): MoS2 monolayer with spin-orbit coupling
- **MoSe2 with spin-orbit coupling** (3 atoms): MoSe2 monolayer with spin-orbit coupling
- **WS2 with spin-orbit coupling** (3 atoms): WS2 monolayer with spin-orbit coupling
- **WSe2 without spin-orbit coupling** (3 atoms): WSe2 monolayer without spin-orbit coupling

## Against experiment

Experiment: the splitting of the A and B excitons (optical absorption and reflectance), about 0.15 eV (MoS2), 0.20 eV (MoSe2), 0.40 eV (WS2) and 0.43 eV (WSe2); all four monolayers have a direct gap at K (bright photoluminescence).

This project: OK: valence-band splitting at K MoS2 0.145, MoSe2 0.184, WS2 0.417, WSe2 0.457 eV against 0.15, 0.20, 0.40, 0.43 eV (A - B excitons).

| | Gap | Valence top → conduction bottom | Gap at K | Valence splitting at K | Conduction splitting at K | Experiment (A − B) |
| --- | --- | --- | --- | --- | --- | --- |
| MoS2 with spin-orbit coupling | 1.712 eV | K → K | 1.712 eV | 0.145 eV | 2 meV | 0.15 eV |
| MoSe2 with spin-orbit coupling | 1.423 eV | K → K | 1.423 eV | 0.184 eV | 22 meV | 0.20 eV |
| WS2 with spin-orbit coupling | 1.632 eV | K → Λ (0.51 of the way from Γ to K) | 1.689 eV | 0.417 eV | 37 meV | 0.40 eV |
| WSe2 with spin-orbit coupling | 1.332 eV | K → Λ (0.54 of the way from Γ to K) | 1.371 eV | 0.457 eV | 41 meV | 0.43 eV |
| WSe2 without spin-orbit coupling | 1.656 eV | K → K | 1.656 eV | - (spin-degenerate) | - | |

## What it shows

- **The valence band at K splits** into two spin-polarised bands. The top of the valence band at K is made of the metal's d orbitals with angular momentum ±2 in the plane: the spin-orbit coupling of the heavy atom acts on them fully. Going from Mo (4d) to W (5d) triples the splitting; going from S to Se adds a little.
- **Spin-valley locking.** Without inversion symmetry the splitting at K and at K′ (the other corner, not on this path) is opposite: the upper valence band is spin-up at K and spin-down at K′. Circularly polarised light excites one valley only - the basis of valleytronics. The illustrative project *Spin texture: locked valleys and a broken mirror* runs WSe2 along Γ-K-M-K′-Γ with the spin texture: the top valence state has ⟨σz⟩ −0.998 at K and +0.998 at K′.
- **The conduction band at K splits much less** (a few to a few tens of meV): its states are mostly d_z², with no angular momentum along z. In the Mo compounds the lower conduction band has the same spin as the upper valence band (the lowest exciton is bright); in the W compounds it has the opposite spin (the lowest exciton is dark) (Kormányos et al. 2015). The sign is not in the band energies, but the spin texture shows it: in WSe2 the lower conduction band at K has ⟨σz⟩ +0.88, opposite to the top valence band's −1.00, and the one 41 meV above it −0.97.
- **Spin-orbit coupling lowers the gap** of WSe2 by 0.324 eV: the upper valence band at K rises by about half the splitting, and the conduction band minimum drops too.

## Lessons

- The valence splittings agree with experiment to within 0.03 eV for every material: spin-orbit splittings are a strength of DFT, unlike gaps.
- **WS2 and WSe2 come out indirect** (K → Λ) in PBE with spin-orbit coupling: the conduction band minimum at Λ lies 56 meV (WS2) and 40 meV (WSe2) below the one at K. Experiment finds both monolayers direct (bright photoluminescence). The K - Λ order depends on a few tens of meV: on the lattice constant (strain), the functional and many-body corrections (GW makes them direct). Read such small differences with care; *Try this* stretches the lattice.
- Spin-orbit coupling needs fully relativistic pseudopotentials: these runs take PseudoDojo's FR files (the scalar-relativistic library chosen, its FR companion used for the spin-orbit runs). The run without spin-orbit coupling uses the same family's SR files at the same cutoffs, so that only the coupling differs.
- Each spin-orbit run is non-collinear (two-component spinors): about twice the bands, several times the time of the scalar run (here 7 minutes against 2 on 24 processes).

## Where to look

- **Bands**: hover over the bands at K and Γ to read the energies; the run summary gives the gap and where it is.
- **Compare**: in the run history tick two or three of these runs and press Compare to overlay their bands.
- **Projections**: the orbital character of each band (the run shown).

The structures are the experimental bulk ones (no relaxation): read as a structure file, balanced protocol, as a user would run them.
