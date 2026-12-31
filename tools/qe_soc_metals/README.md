# Fe and Pt with spin-orbit coupling: QE → Slater-Koster → Properties (the SKFitter method paper)

The illustrative projects `dft-fe-soc`, `dft-pt-soc` (DFT), `iron-soc-qe`, `platinum-soc-qe` (Tight Binding) and
`props-iron-ahc-qe`, `props-platinum-shc-qe` (Properties) were made entirely in PRAYOGA:

1. **DFT.** The recipes in `runs.json` (PseudoDojo fully relativistic files, the lattice constants and k-paths of the
   VASP data of *Iron-Magnetic* and *Platinum-SOC*, 16³ SCF mesh) ran as `dft.qe` jobs on the local server (QE 7.5,
   4 processes: Fe 300 s, Pt 150 s). `runs.json` also holds each job's summary.
2. **Comparison with VASP.** Bands on the same paths, E − E_F: Fe 0.17 eV RMS (0.11 eV after a 0.13 eV shift of
   E_F; a collinear PAW run in QE differs from VASP by as much), Pt 0.09 eV RMS (0.016 eV after a −0.09 eV shift).
3. **Fits** (`fits.json`), hoppings per neighbour shell (4 shells), two stages: a decay-law fit, then the per-shell fit
   started from it (the decay-law integrals evaluated at each shell distance). The final set-up and starting values
   are stored as the examples' `cfg`, `opts` and `overrides`.
   * Pt: λ(Pt, d) fitted (0.57 eV); RMSE 28 meV, 16 meV within 0.5 eV of E_F.
   * Fe: λ(Fe, d) cannot be fitted (it drifts to 26-43 meV without changing the RMSE); it is fixed at 57 meV from the
     spin-orbit splittings at the high-symmetry points (`lambda_from_splittings.py`); RMSE 200 meV, 24 meV within
     0.5 eV of E_F.
4. **Properties**, 40³ mesh with refinement, kT = 0.02 eV: SHC(Pt) = 2113 (ħ/e) S/cm (first principles ≈ 2000);
   AHC(Fe) = 629 S/cm (first principles 751; 411 S/cm with the free λ).

Make the example folders from the DFT project's zip ("Download as zip"), then the Properties models:

    python3 tools/qe_soc_metals/make_examples.py "Paper_ Fe and Pt with spin-orbit (QE).zip"
    python tools/properties_examples/make_models.py iron-soc-qe platinum-soc-qe
