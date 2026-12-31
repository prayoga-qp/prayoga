## What this project shows

In Bernal (AB) bilayer graphene the two layers' π bands touch at K, parabolically. A field across the layers puts
them at different potentials and opens a **gap at K that a gate can tune** - one of the few semiconductors whose gap
is set in the device. The model here holds the four p_z Wannier functions **with their position matrices r(R)**
(Wannier90's _tb.dat), so a field acts on it as on the DFT Hamiltonian: on each function's centre and between the
functions.

| Choice | Value | Why |
| --- | --- | --- |
| Structure | AB stacking, d = 3.35 Å, 20 Å cell | one atom of each layer above the other (the "dimer" pair, coupled by γ1 ≈ 0.4 eV) |
| Mesh | 18 × 18 × 1 | one k-point across the vacuum |
| Projections | C: p_z | four functions, two per layer |
| Bands | 24 | the outer window must hold at least four bands at every k |
| Frozen window | E_F ± 2.5 eV | only the four π bands live here: the bands near K are kept exactly |

## What to look at

* **Results → Bands:** the model on the four π bands - two touch at K, two are pushed to about ±0.4 eV by γ1.
* **Spreads and centres:** four functions of about 0.95 Å² on the atoms, 3.37 Å apart between the layers.
* **The field:** *Continue in Properties* (or *Use in NEGF Transport*), then on the model step **Band edges → Gap vs
  E**: a sweep of the field across the layers, 0 … 0.3 V/Å. The gap opens almost linearly (the layers 3.33 Å apart:
  about 167 meV at 0.05 V/Å right at K), then the bands bend into a "Mexican hat" and the smallest gap, slightly off
  K, saturates near 265 meV. **Modify model → Electric field** applies one field to the model for the other tools.

| E (V/Å) | smallest gap (model) | gap at K: model / DFT in the same field |
| --- | --- | --- |
| 0.05 | 138 meV | 166.6 / 166.6 meV |
| 0.1 | 214 meV | 333.1 / 333.1 meV |
| 0.2 | 261 meV | 666.3 / 666.2 meV |
| 0.3 | 264 meV | 999.4 / 999.3 meV |

## What the field means here

The model's field is the field **inside** the bilayer: the electrons do not respond to it. That is what Quantum
ESPRESSO gives with the field added to the zero-field charge density, and there the model agrees to 0.1 meV at K
(without the position matrices - the orbital centres only - it is 1 % off). A gate's field is screened by the
bilayer itself: a self-consistent DFT run in the same field gives only 12 % of that gap at 0.05 V/Å and 33 % at
0.3 V/Å. So give the model the screened field (or compare trends), and remember that a displacement field from a
gate is larger than the field the electrons feel.

## Further

With a sublattice mass or a Zeeman field on top of the gate field (Modify model), the two valleys and the two spins
split - the bilayer is a test bed for valley and spin physics. The comparison with DFT in a field is made by
`tools/wannier_efield/compare_bilayer.py` (docs/WANNIER.md, "W4f").
