# Spin texture: the giant Rashba splitting of BiTeI

A polar layered crystal with heavy atoms: its conduction band splits into two spin-polarised branches shifted away from A, with the spin lying in the plane and winding around A - the largest bulk Rashba splitting known.

## What was run

- **BiTeI (bulk)** (3 atoms): gap 0.116 eV

All with spin-orbit coupling (PseudoDojo's fully relativistic files) and the spin texture switched on: after the bands run, bands.x writes ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ of every state along the path. The structures are experimental (or, for Janus MoSSe, between MoS2 and MoSe2), not relaxed.

## Against experiment

Experiment: angle-resolved photoemission (Ishizaka et al., Nat. Mater. 2011): a Rashba parameter α_R about 3.8 eV Å, E_R about 0.10 eV, the minimum k_R about 0.052 1/Å from A; the spin texture confirmed by spin-resolved photoemission.

This project: OK: α_R = 2 E_R / k_R of the conduction band 4.69 eV Å towards H and 5.39 eV Å towards L (E_R 151 meV, k_R 0.0644 1/Å); experiment 3.8 eV Å, 0.10 eV, 0.052 1/Å; the spin there in the plane.

## What it shows

| Towards | k_R (1/Å) | E_R (meV) | α_R (eV Å) | in-plane ⟨σ⟩ | ⟨σz⟩ |
| --- | --- | --- | --- | --- | --- |
| H | 0.0644 | 151 | 4.69 | 0.356 | -0.018 |
| L | 0.0557 | 150 | 5.39 | 0.395 | -0.0 |
| Experiment | 0.052 | 100 | 3.8 | | |

- **The Rashba picture.** BiTeI is polar: Bi, Te and I stack along c without an inversion centre, so a strong field acts along z, and the heavy Bi gives a strong spin-orbit coupling. The conduction band near A splits into two branches E±(k) = ħ²k²/2m ± α_R k: their minima move away from A by k_R, E_R below the crossing at A, with α_R = 2 E_R / k_R.
- **This run:** α_R 4.69 - 5.39 eV Å, against 3.8 from photoemission. PBE at the experimental structure overestimates E_R and k_R a little (the gap is too small, so the bands repel less) but gets the size of the effect, the largest bulk Rashba splitting known.
- **The spin lies in the plane** (⟨σz⟩ about -0.018) and turns with k: opposite on the two branches, perpendicular to k. |⟨σ⟩| is only about 0.356: with spin-orbit coupling this strong, a state is a mixture of spin up and spin down on different orbitals, and its net spin is well below 1.
- At A itself the branches cross (A is a time-reversal invariant point): those states are a Kramers pair, grey on the plot.

## Lessons

- The Rashba parameter needs a fine path near A: here 60 points on each side of A, about 0.008 1/Å apart.
- A constant-energy map around A (spin arrows winding in circles) needs a 2D grid of k-points - the spin-map step of the spin-texture plan.

## Where to look

- **Spin texture** tab: the bands coloured by σz, σx, σy or the in-plane size; hover a point for its band, energy and all three components. Grey open circles are states in degenerate pairs.
- **Bands** and **Projections**: the energies and the orbital character (the run shown).
- **Compare**: tick these runs in the run history to overlay their bands.
