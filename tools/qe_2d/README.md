# 2D honeycomb test materials with Quantum ESPRESSO (Windows via WSL)

`run_qe_2d.sh` computes the band structure and orbital projections of a 2D material with Quantum ESPRESSO and packs
the files SKFitter reads for Quantum ESPRESSO (the same four files as `tools/qe_f_material`):

| File | What | Needed for |
| --- | --- | --- |
| `qe_bands.xml` | pw.x XML of the bands run (k-path, eigenvalues, structure) | the bands (required) |
| `qe_bands.in` | the bands input | the k-path labels (Γ, M, K) |
| `qe_scf.out` | the SCF output | the Fermi energy |
| `qe_projwfc_up` | projwfc.x projections per atom and orbital | orbital colours, on-site starting values |
| `summary.txt` (`soc_summary.txt` for `graphene_soc`, `efield_summary.txt` for `graphene_efield`) | the gaps along the path and at K / K′ (and the SOC splitting at Γ), read from the bands | checking the result |

| Case | Material | Pseudopotential (downloaded by the script) | Time (4 cores) |
| --- | --- | --- | --- |
| `graphene_soc` | graphene with spin-orbit coupling | `C.rel-pbe-n-kjpaw_psl.1.0.0.UPF` (fully relativistic PAW) | about 15-40 min |
| `graphene_efield` | graphene with spin-orbit coupling in a perpendicular electric field (Rashba) | the same as `graphene_soc` | about 15-40 min |
| `hbn` | monolayer hexagonal boron nitride | `B.pbe-n-kjpaw_psl.1.0.0.UPF`, `N.pbe-n-kjpaw_psl.1.0.0.UPF` | about 5-15 min |
| `graphene_hbn` | graphene on hBN (1×1) | the two above and `C.pbe-n-kjpaw_psl.1.0.0.UPF` | about 15-40 min |

(If a file is not in the library under this name, the script tries older / alternative names; any B, N or C
`.UPF` already in `pseudo/` under one of those names is used as is.)

### What hBN and graphene on hBN show

Both have graphene's honeycomb lattice with two *different* sublattices, so inversion symmetry is broken. The Dirac
cone gets a gap, and the Berry curvature is no longer zero: it peaks at K and K′ with **opposite signs**
(valley-contrasting; Xiao, Yao & Niu, PRL 99, 236809, 2007). No spin-orbit coupling is needed.

* `hbn`: B and N differ strongly - a large gap (PBE about 4.7 eV) and broad, modest curvature peaks at K and K′.
* `graphene_hbn`: hBN makes graphene's two carbon atoms slightly different (one sits above B, the other above
  the centre of the hBN hexagon; Giovannetti et al., PRB 76, 073103, 2007). The gap is only about 50 meV, so the
  curvature peaks are tall and narrow - the massive Dirac fermion of graphene on a substrate. Fixed geometry: a =
  2.48 Å (between graphene and hBN), 3.35 Å between the layers.

The k-path is Γ-K-M-K′-Γ so that both valleys are on it (K′ = (2/3, -1/3) in crystal units; M is the middle of the
zone edge between K and K′).

### What graphene with spin-orbit coupling shows

* The σ (px, py) bands at Γ split by the atomic spin-orbit coupling of carbon (about 9 meV). This fixes λ(C, p)
  in an s + p model with spin-orbit coupling.
* A gap opens at the Dirac point K (Kane-Mele), but only tens of micro-eV (Gmitra et al., PRB 80, 235431, 2009).
  Most of it comes from carbon's d orbitals, which an s + p model does not have, so the fitted model gives a
  smaller gap. The value found by DFT also depends on the pseudopotential.
* Time reversal pairs the spins, so the ordinary Berry curvature is zero. The spin Berry curvature is not; it is
  concentrated in a tiny region around K, and its integral is the spin Hall conductivity.

### What graphene in an electric field shows (`graphene_efield`)

The same calculation as `graphene_soc`, with a sawtooth electric field perpendicular to the sheet (`tefield`,
`edir = 3`; the field strength is `EFIELD_V_PER_A`, default 0.3 V/Å). The field breaks the mirror symmetry of the
sheet and adds a Rashba term λ_R. At K the four Dirac states move from the Kane-Mele pattern (±λ_SO, two-fold) to
four separate levels; their spacing gives λ_R. Gmitra et al. (PRB 80, 235431, 2009) find about 5 μeV per V/nm.
With 0.3 V/Å the run gives levels at about −34, −1, +2 and +32 μeV, so λ_R ≈ 11 μeV. The field removes all
symmetries, so the k mesh is not reduced and the run takes longer.

```bash
EFIELD_V_PER_A=0.3 bash run_qe_2d.sh graphene_efield
EFIELD_V_PER_A=0 bash run_qe_2d.sh graphene_efield   # the zero-field reference
```

Rashba of μeV gives no visible effect. The example `graphene-rashba` raises λ_R and adds an exchange field by hand
in Properties (Modify model) to show the quantum anomalous Hall effect (Chern number 2).

## 1. Quantum ESPRESSO in WSL (once)

If you already did step 1 of `tools/qe_f_material/README.md` (conda environment `qe`), just run
`conda activate qe`. Otherwise, in Ubuntu (WSL):

```bash
cd ~
curl -L -O https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash Miniforge3-Linux-x86_64.sh -b          # installs into ~/miniforge3
~/miniforge3/bin/conda init bash && exec bash
conda create -y -n qe -c conda-forge qe
conda activate qe                            # in every new Ubuntu window before running the script
```

(Ubuntu's own `quantum-espresso` package often stops at once with `*** buffer overflow detected ***`.)

## 2. Pseudopotential

Nothing to do: the script downloads it into `pseudo/` from the Quantum ESPRESSO library. If that fails, download
it in a browser from https://pseudopotentials.quantum-espresso.org/legacy_tables (search `C.rel-pbe-n-kjpaw_psl`)
and put it into `pseudo/`, or point `PSEUDO_DIR` to your folder.

## 3. Run

Work inside the Linux file system (the OneDrive folder is slow and would sync the large temporary files):

```bash
cp -r "/mnt/c/Users/sunde/OneDrive - Harvard University/Research/NQM/PRAYOG-Code/tools/qe_2d" ~/
cd ~/qe_2d
conda activate qe
bash run_qe_2d.sh graphene_soc          # or: graphene_efield, hbn, graphene_hbn
cp graphene_soc_skfitter.zip /mnt/c/Users/sunde/Downloads/
```

It runs a fully relativistic SCF (24×24 k-points), the bands along Γ-M-K-Γ (113 points, K exactly on the path)
and projwfc.x, then prints the Fermi energy, the gap at K and the σ splitting at Γ (also in `soc_summary.txt`).
For `hbn` and `graphene_hbn`: SCF on 24×24 k-points, bands along Γ-K-M-K′-Γ (129 points), and the band gap and
the gaps at K and K′ (in `summary.txt`).
Options: `NP=4` (MPI processes), `PSEUDO_DIR=~/pseudo`.

## 4. Use in SKFitter

* **web**: new Quantum Materials project → upload the four files → DFT data: *Quantum ESPRESSO* → Read the DFT data.
* **command line**: SKFitter's `skfitter` with a config naming the four files.

Then build the model and fit with the settings of the demo below, and compute the spin Berry curvature and the
spin Hall conductivity in the properties step (step 4).

## Demo: graphene with spin-orbit coupling (tested)

The result of this script (run on 2026-09-29) is kept in `examples/skfitter/graphene-soc/` (the illustrative project "Graphene-Spin-Orbit") and checked by
`tests/test_skfitter_soc_qe.py`. DFT (`soc_summary.txt`): σ splitting at Γ **9.22 meV**, gap at K **0.9 µeV**,
Dirac point 10 meV below the SCF Fermi level (smearing).

Settings that work (web: steps 2-3):

| Setting | Value |
| --- | --- |
| Orbitals | C: **s, p** |
| Neighbour shells | 3, **fit the distance decay** (η) |
| Non-orthogonal (overlaps) | **on** |
| Spin-orbit coupling | on (detected from the files) |
| Bands below / above E_F | **4 / 1** (the 8 valence spinor bands and π\*) |
| Starting values from | **Harrison** |
| λ(C, p) | start **0.0077**, bounds **0.00769 - 0.00771** (fixed, see below) |
| Optimiser | least squares, 8 starts |

Why λ is fixed: spin-orbit effects in graphene are a few meV, far below the ~130 meV RMSE of an s + p fit, so a free
λ is not determined by the bands (it ends at 0 or at its bound). It is set from the one clear SOC signature, the
σ splitting at Γ. In the non-orthogonal model λ = 7.7 meV gives exactly the 9.22 meV of DFT (the overlap enlarges
the splitting by about 1.2).

Expected results:

* Fit: RMSE about 130 meV over all fitted bands, about 7 meV within 0.5 eV of E_F (both π bands and the Dirac
  cone are reproduced; the largest errors are in the σ bands near K). Near Γ the lowest empty DFT band is a
  nearly-free-electron state of the vacuum (at +3.2 eV; the true π\* is at +8.3 eV there), which the fitted
  "π\*" band follows - harmless for the properties near E_F.
* Model at Γ: σ splitting 9.22 meV. Model at K: gap about 0.2 µeV (DFT 0.9 µeV; the rest comes from states outside
  an s + p basis, e.g. carbon d, Gmitra et al. 2009).
* Ordinary Berry curvature: zero (time reversal).
* Spin Berry curvature Ω^z_xy along Γ-M-K-Γ (properties step, path spacing 0.005-0.01 1/Å): per Kramers pair, sharp
  peaks where spin-orbit coupling splits bands that would otherwise touch - near Γ in the σ bands and near K in
  the deep σ / s bands; the Fermi-sea sum at E_F (top panel) is almost zero along the whole path.
* Spin Hall conductivity σ^z_xy vs E_F (properties step; k-mesh 120 × 120 × 1, E_F from -4 to 1 eV, smearing
  0.003 eV): a peak of about 60 (ħ/e) S/cm at **-3.14 eV**, where the SOC-split σ bands meet at Γ, and **zero near
  E_F**: the micro-eV Kane-Mele gap is far too small to be resolved by any k-mesh. (Values per volume of the cell
  with its 20 Å of vacuum; multiply by 20 × 10⁻⁸ cm for the sheet conductivity.)

## Demo: hBN and graphene on hBN - valley Berry curvature (tested)

The results of this script (run on 2026-09-30) are kept in `examples/skfitter/hbn-valley/` and `examples/skfitter/graphene-on-hbn/` (illustrative projects)
and checked by `tests/test_skfitter_berry_qe.py` (web: `server/tests/test_skfitter_berry_web.py`).
DFT (`summary.txt`): hBN gap at K **4.70 eV** (the smallest gap, 4.67 eV, is K → Γ, to a vacuum state);
graphene on hBN gap at K **32 meV**.

Both are fitted with a **pz model** and the new set-up option **"Fit only DFT states of the model's orbitals"**
(web: step 2, band window). Without it, the band window is cut by band number and a pz
model is forced onto the σ bands near Γ (they lie above the π band there) and onto the vacuum states above E_F;
with it, the window follows the states with at least half of their weight on pz at every k-point. Entries with
no such state among the computed bands (π\* near Γ) are left out of the fit.

| Setting | hBN | graphene on hBN |
| --- | --- | --- |
| Orbitals | B: **pz**, N: **pz** | B, N, C: **pz** |
| Bands below / above E_F | **1 / 1** | **2 / 2** (hBN π, graphene π, π\*, hBN π\*) |
| Fit only DFT states of the model's orbitals | **on** | **on** |
| Neighbour shells, non-orthogonal, fit η | 3, on, on | 3, on, on |
| Starting values from | **Harrison** | **Harrison** |
| Optimiser | least squares, 8 starts | least squares, 8 starts, **weights on the bands near E_F** (×10 within 1 eV) and at the high-symmetry points |

Expected results:

| | hBN | graphene on hBN |
| --- | --- | --- |
| RMSE (all / near E_F) | about 58 / 17 meV | about 310 / 6 meV (the hBN π\* bands far from E_F fit less well) |
| Model gap at K | 4.75 eV (DFT 4.70) | 34 meV (DFT 32) |
| π electrons of the model | 2 (N 2, B 0) | 4 (N 2, C 1, C 1) |
| Berry curvature of the occupied bands at K / K′ (properties step, path spacing 0.005 / 0.001 1/Å) | about ∓2 Å² | about ±4.7 × 10⁴ Å² |
| Berry curvature map (map grid 120 / 200) | broad lobes of opposite sign at the K and K′ corners | the same, with tiny, very tall spots at the corners (the graphene gap) |

The sign alternates between K and K′ (valley-contrasting), and the size follows the massive-Dirac law
Ω(K) ≈ 2(ħv)²/Δ²: the 140 times smaller gap of graphene on hBN gives a curvature about 20 000 times larger. The
path plot scales its axis to the bulk of the curve, so the graphene/hBN peaks run off the top; the data table and
the .dat file hold the full values.

## Troubleshooting

* *SCF did not converge*: lower `mixing_beta` in the script (0.3 → 0.1) and run again.
* *mpirun complains about slots* in WSL: `NP=` the number of physical cores, or `NP=1`.
* *pw.x not found*: `conda activate qe` first.
* The run can be repeated; it overwrites its own folder.

## Recipe

The cases of this script are also Quantum ESPRESSO recipes (`dft/prayoga_dft/qe_recipes/`, format in
`docs/QE_RECIPES.md`): the web version writes the same inputs from them and runs them on the server.
