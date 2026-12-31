# MoS2 monolayer with spin-orbit coupling and its spin texture (test fixture)

MoS2 (a = 3.19 Å, 15 Å vacuum, S at ±1.56 Å), PBE with spin-orbit coupling (`noncolin`, `lspinorb`; PseudoDojo 0.4
fully relativistic norm-conserving pseudopotentials, 40 Ry, 9 x 9 SCF mesh), Quantum ESPRESSO 7.6 (`make_fixture.sh`):

| file | what |
|---|---|
| `qe_scf.out` | SCF output (highest occupied / lowest unoccupied level 0.695 / 2.278 eV) |
| `qe_bands.in`, `qe_bands.xml` | bands along G-K-M-K'-G (41 k-points, 36 bands) |
| `qe_spin`, `qe_spin.1`, `.2`, `.3` | bands.x with lsigma: energies and <S_x>, <S_y>, <S_z> of every state |

No inversion symmetry: the valence bands at K are split by about 140 meV with opposite <σz> (±1), so the spin
texture has states outside degenerate pairs (42 % of the states are pairs). Used by
server/tests/test_skfitter_spin_bands.py. The small cut-off makes the bands rough; they only need to be consistent.
