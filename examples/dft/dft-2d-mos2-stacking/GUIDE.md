# MoS2 bilayers: how stacking decides the spin

The same two layers, stacked two ways: rotated (2H) the bilayer has an inversion centre and every band stays spin-degenerate; shifted (3R) it has none, and the spin-split, valley-locked bands of the monolayer survive.

## What was run

- **3R bilayer with spin-orbit coupling** (6 atoms): MoS2 bilayer, 3R stacking, with spin-orbit coupling
- **2H bilayer with spin-orbit coupling** (6 atoms): MoS2 bilayer, 2H stacking, with spin-orbit coupling
- **3R bilayer** (6 atoms): MoS2 bilayer, 3R stacking
- **2H bilayer** (6 atoms): MoS2 bilayer, 2H stacking

## Against experiment

Experiment: spin-resolved photoemission finds spin-split, spin-polarised valence bands at K in 3R MoS2 (Suzuki et al. 2014), none in 2H; 3R bilayers give a strong second-harmonic signal, 2H bilayers almost none (inversion symmetry); the two stackings have nearly the same gap.

This project: OK: with spin-orbit coupling 2H stays spin-degenerate (pairs within 0 meV), 3R splits (up to 96 meV); gaps 1.25 (2H) and 1.26 eV (3R).

| | Gap | Valence top → conduction bottom | Gap at K | Valence at K (meV from its top) | Largest pair splitting, valence / conduction | At the CBM |
| --- | --- | --- | --- | --- | --- | --- |
| 2H bilayer | 1.254 eV | Γ → Λ (0.52 of the way from Γ to K) | 1.751 eV | - | - | - |
| 3R bilayer | 1.259 eV | Γ → Λ (0.52 of the way from Γ to K) | 1.721 eV | - | - | - |
| 2H bilayer with spin-orbit coupling | 1.247 eV | Γ → Λ (0.52 of the way from Γ to K) | 1.707 eV | +0, +0, -172, -172 | 0 / 0 meV | 0 meV |
| 3R bilayer with spin-orbit coupling | 1.227 eV | Γ → Λ (0.54 of the way from Γ to K) | 1.644 eV | +0, -71, -145, -216 | 96 / 60 meV | 55 meV |

## What it shows

- **Two ways to stack two layers.** In 2H (natural MoS2) the upper layer is rotated by 180°: the bilayer has an inversion centre (space group P-3m1). In 3R it is shifted instead: both layers point the same way and there is no inversion centre (P3m1). Without spin-orbit coupling the two give nearly the same bands and gaps (1.25 and 1.26 eV, both indirect Γ → Λ).
- **With spin-orbit coupling, symmetry decides.** Time reversal alone gives E(k, ↑) = E(−k, ↓); inversion adds E(k, ↑) = E(−k, ↑). Together they make every band doubly degenerate at every k - in 2H the pairs stay within 0 meV along the whole path. In 3R there is no inversion, and the pairs split: up to 96 meV in the valence and 60 meV in the conduction band (55 meV at the conduction minimum at Λ).
- **At K the two stackings differ even in energy.** The four highest valence states at K, from the top: 2H +0, +0, -172, -172 meV - two degenerate pairs; 3R +0, -71, -145, -216 meV - four separate levels. In 3R each layer keeps the monolayer's spin-orbit ladder (the spin-up and spin-down bands about 0.145 eV apart), and the two layers' ladders are offset from each other: P3m1 is a polar group, the two layers are not equivalent, and an interlayer dipole shifts one layer's bands against the other's - the same polarity that makes rhombohedral bilayers sliding ferroelectrics in experiment. In 2H the layers are equivalent by inversion and each pair joins spin-up of one layer with spin-down of the other, so the K valley carries no net spin.
- **The spin is in the spin texture.** Which state carries which spin is not in the energies: the illustrative project *Spin texture of bilayers: stacking decides* colours these bands by ⟨σz⟩ (bands.x). In 3R the two highest valence states at K both have σz ≈ −1 (one from each layer), reversed at K′ - the K valley is spin-polarised, as spin-resolved photoemission finds (Suzuki et al. 2014); in 2H every state is a degenerate pair, shown grey: the spin of one state is not defined.

## Lessons

- Stacking is a design parameter: 3R keeps the monolayer's valley physics in thicker crystals (and a strong second-harmonic response, which grows with the number of layers), while 2H cancels it layer by layer.
- The layers sit at each polytype's bulk spacing (6.147 Å in 2H, 6.123 Å in 3R), not relaxed: PBE alone hardly binds the layers (a van der Waals correction would be needed to relax them).
- The four runs use PseudoDojo (the fully relativistic files with spin-orbit coupling) at one cutoff, so that only the stacking and the coupling differ.

## Where to look

- **Bands**: hover over the bands at K and Γ to read the energies; the run summary gives the gap and where it is.
- **Compare**: in the run history tick two or three of these runs and press Compare to overlay their bands.
- **Projections**: the orbital character of each band (the run shown).

The structures are the experimental bulk ones (no relaxation): read as a structure file, balanced protocol, as a user would run them.
