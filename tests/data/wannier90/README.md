# Real Wannier90 output for the NEGF Wannier90 reader

Taken unchanged (the large `.dat` files gzipped) from the test samples of TBmodels
(https://github.com/Z2PackDev/TBmodels, `tests/samples/`, Apache License 2.0, see `LICENSE-TBmodels.txt`).

| Files | System | Spin | Notes |
|---|---|---|---|
| `silicon_hr.dat.gz`, `silicon_wsvec.dat.gz`, `silicon.win`, `silicon_centres.xyz` | bulk Si, 8 sp3 Wannier functions (Wannier90, 2017) | none | centres on the Si-Si bonds, 0.80 Å from the atoms |
| `bi_hr.dat.gz`, `bi_wsvec.dat.gz`, `bi.win`, `bi_centres.xyz` | Bi with spin-orbit coupling, 10 Wannier functions (2017) | spinor (interleaved up/down) | random projections: centres up to 2.6 Å from the atoms; the `.win` says `spinors : false` |

No public collinear spin-polarised (`_up`/`_dn`) pair was found; the collinear path is tested with synthetic files in
`test_negf_wannier.py`.
