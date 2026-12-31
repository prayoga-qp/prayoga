# Mn3Ir: a non-collinear Quantum ESPRESSO recipe (example)

Three PRAYOGA Quantum ESPRESSO recipes for Mn3Ir with its 120-degree Mn order and spin-orbit coupling: the test case
for non-collinear Slater-Koster fits (SKFitter) and their anomalous and spin Hall conductivities. The anomalous Hall
conductivity of Mn3Ir comes entirely from the non-collinear order with spin-orbit coupling (Chen, Niu & MacDonald,
PRL 112, 017205 (2014), arXiv:1309.4041: 218 S/cm along [111]; later calculations give -280 to -312 S/cm, the sign
depending on the convention and on which of the two time-reversed orders is taken).

These are recipes only (no finished run), so they are not an illustrative project: there is no example.json, and
the server does not list this folder. Open the DFT page and paste one, or submit it as below.

| File | SCF k-points | Cutoffs (Ry) | Smearing (Ry) | conv_thr | Use |
| --- | --- | --- | --- | --- | --- |
| `mn3ir.json` | 12x12x12 (as the reference) | 100 / 400 | 0.01 | 1e-9 | the full recipe; slow: the 120-degree order leaves little symmetry (about 1700 k-points) |
| `mn3ir_k8.json` | 8x8x8 | 90 / 360 | 0.01 | 1e-9 | lighter |
| `mn3ir_k6.json` | 6x6x6 | 84 / 336 | 0.02 | 1e-8 | light SCF: the one to start with on a small server |

Common to all three:

| Setting | Value |
| --- | --- |
| Structure | L1_2, simple-cubic cell, 4 atoms, a = 3.785 A (experimental, as in the reference); Ir (0,0,0); Mn1 (1/2,1/2,0), Mn2 (1/2,0,1/2), Mn3 (0,1/2,1/2) |
| Order | triangular T1: each Mn moment in the (111) plane along its <112> direction, away from the triangle centre; 120 degrees apart, zero net moment |
| Moment angles (angle1 = from z, angle2 = from x, degrees) | Mn1 [1,1,-2]: 144.7356, 45; Mn2 [1,-2,1]: 65.9052, 296.5651; Mn3 [-2,1,1]: 65.9052, 153.4349; Ir: no starting moment |
| Spin | non-collinear with spin-orbit coupling (`spin: soc`) |
| Functional | PBE, no U (as in the reference) |
| Pseudopotentials | PseudoDojo 0.4 PBE fully relativistic: Mn.dojo04-pbe-fr.upf (15 e), Ir.dojo04-pbe-fr.upf (17 e); 62 electrons |
| Bands | G-X-M-G-R-X / M-R, 20 points per segment, 100 bands; projwfc.x runs after the bands |
| Mixing | mixing_beta 0.2, Marzari-Vanderbilt smearing |

The `"format": "prayog-qe-recipe"` marker is the current format name of PRAYOGA's QE recipes: the file-format
markers keep their pre-rename spelling until readers accept both spellings (docs/RENAME_PRAYOGA.md, "Kept on
purpose").

**Running it.** Check the recipe with `POST /api/dft/check`, then submit one job
`{"kind": "dft.qe", "project_id": ..., "params": {"recipe": ...}}`, or paste the JSON into the DFT page. On the
command line: `python -m prayoga_dft.qe_run examples/dft/recipes/mn3ir/mn3ir_k6.json --library <pseudopotential folder> --out mn3ir_k6`.

**Checks after the run (SCF output):**

- Mn moments about 2.9 muB each (reference 2.91), Ir about 0, total magnetization near 0.
- The three Mn moments still about 120 degrees apart and in the (111) plane: their final directions should stay close
  to the starting angles above. A large rotation means the SCF found another order; check the moments before fitting.
- No gap (a metal).

The opposite choice (all moments pointing towards the triangle centre) is the time-reversed state: the same bands,
the opposite sign of the anomalous Hall conductivity.
