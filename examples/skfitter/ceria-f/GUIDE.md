# Ceria-f: an empty f band between two elements' bands

**Shows:** Quantum ESPRESSO files, f orbitals in a compound with two elements (Ce d, f and O p), p-f integrals, and
starting values from the DFT band centres (the default).

## The material and the DFT data

CeO₂ in the fluorite structure (a = 5.411 Å), Quantum ESPRESSO (PBE, SSSP, no spin-orbit coupling;
`tools/qe_f_material`). An insulator: the O 2p valence band, an **empty, narrow 4f band in the gap**, and the Ce 5d
conduction band above it.

## Step by step

| Step | What is set for you | Why |
| --- | --- | --- |
| 1 DFT data | QE files | colour by element: O below the gap, Ce 4f in the gap |
| 2 Set-up | Ce: **d, f**; O: **p** | 5 + 7 + 2 × 3 = 18 orbitals |
| | bands **6 below / 7 above** E_F | the six O 2p bands and the seven 4f bands |
| | **3 shells**, orthogonal, η fixed | O-O and Ce-O neighbours |
| | Starting values: **default** (each orbital's on-site energy at its DFT band centre) | |
| 3 Result | - | about **125 meV**; the flat f band in the gap is reproduced |
| 4 Export & properties | Wannier export 8 × 8 × 8, band check; **Continue in Properties**: bands with s / p / d / f weights, projected DOS | the empty 4f band in the gap |

## What makes the fit work

* The **band window** is chosen from the projections: 6 O 2p bands below E_F and the 7 f bands above. The window
  preview in step 2 shows which DFT bands are fitted.
* **p-f integrals** (O p - Ce f: σ, π) carry the small covalency of the 4f states; **f-f** stays small.
* The default starting values put e(Ce, f) at the centre of the f band in the gap and e(O, p) in the valence band.

## Try next

* Leave out Ce d and compare the bands above the 4f band.
* The Cerium-f project: the same 4f shell in a metal, at E_F instead of in a gap.

## References

* J. C. Slater and G. F. Koster, Phys. Rev. 94, 1498 (1954).
