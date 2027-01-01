# Starting charges per species (prayoga_dft.qe.starting_charges)

`toy_superlattice_relax.yaml` is a made-up test fixture, not a studied material: a hexagonal [0001] superlattice of V
and Ga layers and Co and Se layers, with two magnetic species pairs (V1 / V2, Co1 / Co2) and a made-up Hubbard U.
tests/test_qe_starting_charge.py renders it with stand-in UPF files whose atomic densities hold less than their valence
(V 12 of 13, Co 16.5 of 17, Ga 12.2 of 13 electrons; Se its valence), as some ultrasoft files do, and checks that every
species then starts from its own valence.
