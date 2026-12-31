# MoS2: S vacancy or oxygen? Monolayer and bilayer

The S vacancy puts an empty Mo-d level deep in the gap - a trap for electrons; O on the same site puts none, which is how STM tells them apart. In the bilayer the level stays put while the gap shrinks around it.

## What was run

- **S vacancy, monolayer** (74 atoms): MoS2 monolayer: S vacancy (74 atoms)
- **Monolayer host reference** (75 atoms): MoS2 monolayer host reference (75 atoms)
- **O on an S site, monolayer** (75 atoms): MoS2 monolayer: O on an S site (75 atoms)
- **S vacancy, bilayer (outer face)** (149 atoms): MoS2 bilayer: S vacancy (outer face) (149 atoms)
- **Bilayer host reference** (150 atoms): MoS2 bilayer host reference (150 atoms)

## Against experiment

Experiment: STM and nc-AFM (Barja et al. 2019): many chalcogen-site defects of TMD layers are O substitutions with no in-gap state, while true vacancies show deep in-gap states; S vacancies are the commonest point defect in STEM; PBE puts the vacancy's empty level about 0.5 eV below the conduction band.

This project: OK: V_S - an empty Mo-d level 0.56 eV below the CBM (monolayer), 0.41 eV (bilayer); O_S - no level in the gap.

| Defect | Host gap | Levels in the gap (from the VBM) | Below the CBM | Occupation | Character | On the defect | Relaxation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| MoS2 monolayer, S vacancy | 1.79 eV | 2 at 1.23 - 1.24 eV | 0.56 eV | empty | Mo-d 74%, S-p 25% | 63% | 19 steps, -0.31 eV, largest move 0.11 Å |
| MoS2 monolayer, O on an S site | 1.79 eV | none | - | - | - | - | 22 steps, -1.70 eV, largest move 0.56 Å |
| MoS2 bilayer, S vacancy | 1.26 eV | 2 at 0.84 - 0.85 eV | 0.41 eV | empty | Mo-d 73%, S-p 25% | 62% | 8 steps, -0.29 eV, largest move 0.06 Å |

## What it shows

- **The vacancy's level.** Removing an S atom leaves three Mo dangling bonds. They form a filled a1 state (inside the valence band in PBE) and an empty, doubly degenerate e level deep in the gap: the two states 6 meV apart at 1.23 eV, mostly Mo d on the three Mo next to the vacancy. No moment: the e level is empty.
- **Oxygen heals it.** O has the same valence as S and binds the three Mo: no level in the gap. Many "vacancies" in microscope images are such O substitutions (Barja et al. 2019); the in-gap state is what tells them apart in STS.
- **In the bilayer the level stays, the gap moves.** The level sits 0.84 eV above the bilayer's valence top - but that top is now at Γ, 0.34 eV above the valence band at K (see "MoS2 from one layer to the bulk"). Measured from the K valley, the level is at about 1.18 eV, close to the monolayer's 1.23 eV: the Mo-d level follows the K-valley states, which a second layer hardly touches, while the Γ states that set the bilayer's gap move up.

## For photodetectors

- An empty level 0.4 - 0.6 eV below the conduction band is an electron trap. Trapped electrons escape slowly (thermal emission from 0.4 - 0.6 eV takes microseconds to milliseconds at room temperature), which gives the high gain and the slow response of MoS2 phototransistors.
- O on the S site removes the trap: one reason why mild oxygen treatments speed up MoS2 photodetectors.

## Limits

- PBE levels and gaps: the gap is too small and the level's distance from the bands is approximate (hybrid functionals move it). Neutral defects only here; charge transition levels in 2D need a charge correction the module does not make yet.
- Each defect was relaxed at Γ (its own run), then run at 3 × 3 × 1 from the relaxed positions; the bilayer relaxed the atoms within 7 Å of the vacancy. Layers at the experimental structure.

## Where to look

- **Defect levels**: the levels in the gap against the host's band edges, their occupation and character (the host reference is a run of this project).
- **Relaxation**: how far each atom moved.
- **Bands**: the flat defect bands in the gap of the folded supercell bands.

The defect supercells were made with the Defects tab's builder from the experimental layer (balanced protocol), as a user would make them.
