# hBN with k-points off the path (test fixture)

Monolayer hBN (a = 2.504 Å, 15 Å vacuum, PBE, PAW pslibrary 1.0.0, 40 / 320 Ry, 12 x 12 SCF mesh), Quantum ESPRESSO
7.6. All runs come from the same SCF (`make_fixture.sh`):

| file | what |
|---|---|
| `qe_scf.out` | SCF output (highest occupied / lowest unoccupied level -3.464 / 1.153 eV) |
| `qe_bands.in`, `qe_bands.xml`, `qe_projwfc_up` | bands along G-K-M-K'-G (65 k-points, 12 bands) and their projections |
| `extra_bands.in`, `extra_bands.xml`, `extra_projwfc_up` | bands at 27 k-points off the path and their projections |

The off-path points (`make_kpoints.py`): an 18 x 18 Gamma-centred grid, one point per star of the hexagonal point group
with time reversal (no two points with the same bands, so any of them can be held out), none on the path or on any of
its images. Used by server/tests/test_skfitter_confidence.py
(M1 graded on unseen points) and the off-path parts of the fit report.
