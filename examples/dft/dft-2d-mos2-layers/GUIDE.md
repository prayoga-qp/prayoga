# MoS2 from one layer to the bulk

Why a single layer of MoS2 glows and the bulk crystal does not: adding layers moves the valence band top from K to Γ and makes the gap indirect, while the gap at K hardly changes.

## What was run

- **Bilayer (2H stacking)** (6 atoms): MoS2 bilayer (2H stacking)
- **Monolayer** (3 atoms): MoS2 monolayer
- **Bulk (2H)** (6 atoms): MoS2 bulk (2H)

## Against experiment

Experiment: photoluminescence (Mak et al. 2010; Splendiani et al. 2010): the monolayer has a direct gap (optical, about 1.9 eV) and glows strongly; the bilayer is indirect (about 1.6 eV); the bulk is indirect, 1.29 eV.

This project: OK: monolayer 1.79 eV direct at K; bilayer 1.25 eV and bulk 0.85 eV indirect (Γ → Λ); experiment 1.9 / 1.6 / 1.29 eV.

| | Gap | Valence top | Conduction bottom | Gap at K | E_v(K) − E_v(Γ) | Experiment |
| --- | --- | --- | --- | --- | --- | --- |
| Monolayer | 1.794 eV (direct) | K | K | 1.794 eV | +0.149 eV | 1.9 eV |
| Bilayer (2H stacking) | 1.255 eV (indirect) | Γ | Λ (0.52 of the way from Γ to K) | 1.756 eV | -0.343 eV | 1.6 eV |
| Bulk (2H) | 0.850 eV (indirect) | Γ | Λ (0.54 of the way from Γ to K) | 1.712 eV | -0.517 eV | 1.29 eV |

## What it shows

- **The gap at K barely moves** (1.79 → 1.76 → 1.71 eV). The states at K are Mo d orbitals lying in the plane, held inside each layer: a neighbouring layer hardly touches them.
- **The valence band at Γ rises** (E_v(K) − E_v(Γ) goes +0.15 → -0.34 → -0.52 eV). The state at Γ has Mo d_z² and S p_z character, sticking out of the layer: two layers couple, their Γ states split, and the upper one becomes the valence band top. The conduction band at Λ (about half-way from Γ to K) drops for the same reason.
- **So the gap turns indirect** (Γ → Λ) from two layers on, and shrinks. An indirect gap needs a phonon to emit light; that is why the monolayer's photoluminescence is about 10⁴ times brighter than the bulk's, the observation that started the field (Mak et al. 2010).

## Lessons

- PBE gives all three gaps too small (the band-gap problem), but the trend and the change from direct to indirect are right. The monolayer's 1.9 eV is an *optical* gap: its excitons are bound by about 0.5 eV, so the electronic gap is about 2.4 eV, which semi-local DFT misses even more.
- All three use the experimental bulk structure, the bilayer's layers as far apart as in the bulk (6.15 Å between the Mo planes). PBE alone binds the layers hardly at all: relaxing the bilayer or the bulk would need a van der Waals correction (for example DFT-D3), or the layers drift apart and the gaps grow back towards the monolayer's.
- One cutoff for the three runs (the balanced protocol, SSSP), the same k-mesh in the plane: the differences come from the layers, not the settings.

## Where to look

- **Bands**: hover over the bands at K and Γ to read the energies; the run summary gives the gap and where it is.
- **Compare**: in the run history tick two or three of these runs and press Compare to overlay their bands.
- **Projections**: the orbital character of each band (the run shown).

The structures are the experimental bulk ones (no relaxation): read as a structure file, balanced protocol, as a user would run them.
