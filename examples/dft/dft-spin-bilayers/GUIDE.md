# Spin texture of bilayers: stacking decides

Two layers stacked without an inversion centre (3R) keep a spin-polarised K valley; stacked with one (2H), every band is a degenerate pair and the spin of a single state is not defined - shown grey, which is not the same as no spin.

## What was run

- **MoS2 bilayer, 3R stacking** (6 atoms): gap 1.228 eV
- **MoS2 bilayer, 2H stacking** (6 atoms): gap 1.247 eV
- **WSe2 bilayer, 2H stacking** (6 atoms): gap 1.196 eV

All with spin-orbit coupling (PseudoDojo's fully relativistic files) and the spin texture switched on: after the bands run, bands.x writes ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ of every state along the path. The structures are experimental (or, for Janus MoSSe, between MoS2 and MoSe2), not relaxed.

## Against experiment

Experiment: spin-resolved photoemission: spin-split, spin-polarised valence bands at K in 3R MoS2 (Suzuki et al., Nat. Nanotech. 2014); in 2H WSe2 a spin polarisation locked to each layer although the bands are degenerate - the hidden spin (Riley et al., Nat. Phys. 2014).

This project: OK: 3R MoS2 keeps a spin-polarised K valley (the two highest valence states σz -0.998 and -1.000, opposite at K′); in 2H MoS2 and 2H WSe2 every state is in a degenerate pair (inversion × time reversal).

## What it shows

- **3R: the K valley stays spin-polarised.** The two highest valence states at K have σz -0.998 and -1.000 - both the same spin, one from each layer, 70 meV apart (the two layers are not equivalent in the polar group P3m1). At K′ the signs reverse. This is what spin-resolved photoemission sees on 3R MoS2.
- **2H: every state grey.** With an inversion centre (P-3m1) and time reversal, each band is a degenerate pair at every k (100 % of the states in MoS2, 100 % in WSe2, each pair within a fraction of a meV). The page says so above the plot. The spin of one state is then not defined: any mixture of the two is an equally good state, and their spins add to zero.
- **Hidden spin.** Yet each layer of 2H WSe2 on its own is a WSe2 monolayer with locked valleys, and photoemission, which looks mostly at the top layer, sees its spin polarisation (Riley et al. 2014). Making it visible needs the 2 × 2 spin matrix of each pair, including the cross terms between the two states, projected on the layers - which bands.x does not write; the Wannier route (.spn) will.

## Lessons

- The same layers, stacked two ways: inversion symmetry, not the chemistry, decides whether the spin of a single band is defined.
- The layers sit at each polytype's bulk spacing (6.15 Å in 2H, 6.12 Å in 3R): PBE alone hardly binds them, and relaxing would need a van der Waals correction.

## Where to look

- **Spin texture** tab: the bands coloured by σz, σx, σy or the in-plane size; hover a point for its band, energy and all three components. Grey open circles are states in degenerate pairs.
- **Bands** and **Projections**: the energies and the orbital character (the run shown).
- **Compare**: tick these runs in the run history to overlay their bands.
