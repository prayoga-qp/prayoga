# Chalcogen vacancies across the TMD family

The same vacancy in WS2, MoSe2 and WSe2: an empty, doubly degenerate metal-d level about 0.5 eV below the conduction band every time - the pattern of the whole family, and the starting point for spin-orbit coupling, which splits it in the W compounds.

## What was run

- **WS2: S vacancy** (74 atoms): WS2 monolayer: S vacancy (74 atoms)
- **WS2 host reference** (75 atoms): WS2 monolayer host reference (75 atoms)
- **MoSe2: Se vacancy** (74 atoms): MoSe2 monolayer: Se vacancy (74 atoms)
- **MoSe2 host reference** (75 atoms): MoSe2 monolayer host reference (75 atoms)
- **WSe2: Se vacancy** (74 atoms): WSe2 monolayer: Se vacancy (74 atoms)
- **WSe2 host reference** (75 atoms): WSe2 monolayer host reference (75 atoms)

## Against experiment

Experiment: STS on S vacancies in WS2 (Schuler et al. 2019): two empty in-gap states, split by spin-orbit coupling (about 0.25 eV); PBE without spin-orbit coupling gives one doubly degenerate level.

This project: OK: an empty metal-d level below the CBM by 0.57 eV (WS2), 0.48 eV (MoSe2), 0.47 eV (WSe2).

| Defect | Host gap | Levels in the gap (from the VBM) | Below the CBM | Occupation | Character | On the defect | Relaxation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| WS2, S vacancy | 1.95 eV | 2 at 1.37 - 1.38 eV | 0.57 eV | empty | W-d 70%, S-p 26% | 61% | 17 steps, -0.30 eV, largest move 0.15 Å |
| MoSe2, Se vacancy | 1.53 eV | 2 at 1.05 - 1.05 eV | 0.48 eV | empty | Mo-d 74%, Se-p 24% | 63% | 21 steps, -0.34 eV, largest move 0.17 Å |
| WSe2, Se vacancy | 1.66 eV | 2 at 1.19 - 1.19 eV | 0.47 eV | empty | W-d 70%, Se-p 25% | 60% | 20 steps, -0.60 eV, largest move 0.23 Å |

## What it shows

- **One pattern for the family.** In every material the vacancy leaves an empty, doubly degenerate level of the metal's d orbitals (with some chalcogen p) about 0.5 eV below the conduction band; the monolayer MoS2 vacancy ("MoS2: S vacancy or oxygen?") is the fourth member.
- **Where it sits follows the host.** Selenides have smaller gaps than sulfides and W compounds larger ones than Mo; the level keeps roughly its distance from the conduction band.
- **Spin-orbit coupling is next.** The level is made of metal d orbitals with angular momentum, so spin-orbit coupling splits it - strongly in the W compounds. STS on WS2 vacancies sees two empty in-gap states about 0.25 eV apart (Schuler et al. 2019); these runs, without spin-orbit coupling, show one doubly degenerate level. Defect levels with spin-orbit coupling are the module's next step.

## Limits

- PBE without spin-orbit coupling; neutral defects only; levels from Kohn-Sham energies (hybrid functionals and charge transition levels would refine them).
- Each vacancy relaxed at Γ (its own run), then run at 3 × 3 × 1 from the relaxed positions; the layers at the experimental structure, 5 × 5 supercells (periodic images about 16 Å apart).

## Where to look

- **Defect levels**: the levels in the gap against the host's band edges, their occupation and character (the host reference is a run of this project).
- **Relaxation**: how far each atom moved.
- **Bands**: the flat defect bands in the gap of the folded supercell bands.

The defect supercells were made with the Defects tab's builder from the experimental layer (balanced protocol), as a user would make them.
