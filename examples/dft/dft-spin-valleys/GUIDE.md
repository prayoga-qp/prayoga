# Spin texture: locked valleys and a broken mirror

Colour the bands by their spin: in WSe2 the spin of the top valence band points up at K and down at K′ and never tilts out of the axis; in Janus MoSSe, with different atoms above and below the metal, the spin tilts into the plane.

## What was run

- **WSe2 monolayer** (3 atoms): gap 1.333 eV
- **Janus MoSSe monolayer** (3 atoms): gap 1.564 eV

All with spin-orbit coupling (PseudoDojo's fully relativistic files) and the spin texture switched on: after the bands run, bands.x writes ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ of every state along the path. The structures are experimental (or, for Janus MoSSe, between MoS2 and MoSe2), not relaxed.

## Against experiment

Experiment: spin-valley locking in WSe2 monolayers (valley-selective circular dichroism; A - B exciton splitting about 0.43 eV); Janus MoSSe made by replacing the top S layer of MoS2 with Se (Lu et al. 2017; Zhang et al. 2017), its Rashba splitting predicted from the built-in field.

This project: OK: WSe2's top valence state has σz -0.998 at K and +0.998 at K′, no in-plane spin (0.000), the valence pair at K split by 0.457 eV (A - B excitons 0.43 eV); Janus MoSSe's band-edge spin tilts into the plane (up to 0.99).

## What it shows

- **Spin-valley locking.** The top valence state of WSe2 has σz = -0.998 at K and +0.998 at K′: fully polarised, and opposite in the two valleys, as time reversal demands (E(k, ↑) = E(−k, ↓)). The state just below it at K has σz +0.978: the pair at K is split by spin, by 0.457 eV. Circularly polarised light of one handedness excites one valley only.
- **No in-plane spin in WSe2** (at most 0.000 at the band edges). The metal plane is a mirror plane of the monolayer; a spin, being an axial vector, survives that mirror only when it points along z. The grey points on the path are degenerate pairs - at Γ and M (time reversal) and along Γ-M - 41 % of the states, whose spin is not defined state by state.
- **Janus MoSSe breaks the mirror**: S below, Se above. The spin now tilts into the plane - up to 0.99 in a band-edge state, most where two nearly degenerate conduction bands near K and K′ mix. The built-in field along z adds a Rashba term (spin perpendicular to k) to the valley splitting, which stays (0.167 eV at K, between MoS2's and MoSe2's).

## Lessons

- ⟨σ⟩ of a state is a number between −1 and 1 along each axis; |⟨σ⟩| close to 1 means a pure spin state. bands.x itself writes the spin in units of ħ (half of σ); PRAYOGA stores σ.
- Grey is not zero: a degenerate pair can be mixed freely, so its states have no spin of their own, but the pair as a whole still carries spin information (its hidden spin).

## Where to look

- **Spin texture** tab: the bands coloured by σz, σx, σy or the in-plane size; hover a point for its band, energy and all three components. Grey open circles are states in degenerate pairs.
- **Bands** and **Projections**: the energies and the orbital character (the run shown).
- **Compare**: tick these runs in the run history to overlay their bands.
