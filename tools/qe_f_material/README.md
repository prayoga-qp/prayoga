# f-electron test material with Quantum ESPRESSO (Windows via WSL)

`run_qe_f.sh` computes the band structure and orbital projections of a small f-electron material with Quantum
ESPRESSO (free, open source) and packs the four files SKFitter reads for Quantum ESPRESSO:

| File | What | Needed for |
| --- | --- | --- |
| `qe_bands.xml` | pw.x XML of the bands run (k-path, eigenvalues, structure) | the bands (required) |
| `qe_bands.in` | the bands input | the k-path labels (Γ, X, …) |
| `qe_scf.out` | the SCF output | the Fermi energy |
| `qe_projwfc_up` | projwfc.x projections per atom, l and m (incl. f) | orbital colours, on-site starting values |

Two materials, both non-magnetic and without +U, so they run in minutes on a laptop:

| | `ce` - fcc (γ) cerium | `ceo2` - CeO₂ (fluorite) |
| --- | --- | --- |
| Atoms / cell | 1 | 3 |
| Character | metal, the 4f band at the Fermi level, hybridised with 5d / 6s | insulator, an empty, narrow 4f band in the O 2p - Ce 5d gap |
| Tests | f-f and d-f hoppings, f on-site | p-f hoppings, a flat f band |
| Time (4-8 cores) | about 5-15 min | about 10-30 min |

Start with `ce`; `ceo2` is the second case.

## 1. Quantum ESPRESSO in WSL (once)

In **PowerShell as administrator** (skip if you already have Ubuntu in WSL):

```powershell
wsl --install -d Ubuntu-24.04
```

Restart Windows when asked, open **Ubuntu** from the Start menu and choose a user name and password.

**Option A - conda-forge (recommended).** Quantum ESPRESSO 7.5 with its own MPI, BLAS and FFTW, independent of
Ubuntu's packages:

```bash
cd ~
curl -L -O https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash Miniforge3-Linux-x86_64.sh -b          # installs into ~/miniforge3
~/miniforge3/bin/conda init bash && exec bash
conda create -y -n qe -c conda-forge qe zip
conda activate qe                            # in every new Ubuntu window before running the script
which pw.x projwfc.x mpirun                  # all three should be in ~/miniforge3/envs/qe/bin
```

**Option B - Ubuntu's package** (`sudo apt install quantum-espresso openmpi-bin zip`): quicker to install, but the
builds shipped with Ubuntu 22.04 and 24.04 are known to stop at once with `*** buffer overflow detected ***`
(a packaging fault, not a problem of the input). If you see that message, use option A; with the conda environment
active its `pw.x` comes first, the Ubuntu package can stay (or remove it: `sudo apt remove quantum-espresso`).

## 2. Pseudopotentials (once)

The Ce pseudopotential must have the **4f in the valence and atomic wavefunctions** (needed by projwfc.x). The
SSSP library does: download "SSSP Efficiency" (PBE) from https://www.materialscloud.org/discover/sssp and unpack it,
or download just the two files from its table. In SSSP Efficiency these are typically
`Ce.GGA-PBE-paw-v1.0.UPF` (Wentzcovitch PAW) and `O.pbe-n-kjpaw_psl.0.1.UPF`; any Ce / O `.UPF` works - the script
takes the file whose name starts with `Ce` / `O`.

Put them in a folder `pseudo` next to the script (or point `PSEUDO_DIR` to your folder).

The cut-offs in the script (50 Ry wavefunctions, 400 Ry density) are at or above the usual recommendations for these
files. For spin-orbit (`SOC=1`, optional) a *fully relativistic* Ce pseudopotential is needed ("rel" in its name).

## 3. Run

Work inside the Linux file system (fast; the OneDrive folder is slow and would try to sync the large temporary files):

```bash
cp -r "/mnt/c/Users/sunde/OneDrive - Harvard University/Research/NQM/PRAYOG-Code/tools/qe_f_material" ~/
cd ~/qe_f_material
mkdir -p pseudo && cp /path/to/Ce*.UPF /path/to/O*.UPF pseudo/     # your pseudopotentials
bash run_qe_f.sh ce              # then, if you like:  bash run_qe_f.sh ceo2
```

The script checks the tools and files, writes the inputs (`scf.in`, `qe_bands.in`, `projwfc.in`), runs

1. `pw.x` SCF (16×16×16 k-points for Ce, 8×8×8 for CeO₂) → `qe_scf.out` (Fermi energy),
2. `pw.x` bands along Γ-X-W-K-Γ-L-U-W-L-K (181 points) → `qe_bands.xml`,
3. `projwfc.x` on those k-points → `qe_projwfc_up`,

and reports the Fermi energy and whether f (l = 3) states were found in the projections. The result is
`ce_skfitter.zip` (or `ceo2_skfitter.zip`); all intermediate files stay in `ce/` (or `ceo2/`).

Options: `NP=8` (MPI processes; default: the number of cores, at most 8), `PSEUDO_DIR=~/pseudo`, `SOC=1`.

## 4. Check it in SKFitter

Copy the zip to Windows, e.g. `cp ce_skfitter.zip /mnt/c/Users/sunde/Downloads/`, unpack it, and

* **web**: new Quantum Materials project → upload the four files → DFT data: *Quantum ESPRESSO* (the files are
  recognised by their names) → Read the DFT data. With "colour by orbital family" the f band shows in its own colour.
* **command line**: SKFitter's `skfitter` with a config naming the four files.

Then send the zip back (or put the four files in `examples/skfitter/cerium-f/` (CeO₂: `ceria-f/`) of the repository): they become the f-orbital
test case, like graphene for p. They are small (a few MB).

## Troubleshooting

* *SCF did not converge*: lower `mixing_beta` in the script (0.3 → 0.1) and run again.
* *no f (l=3) states in the projections*: the Ce pseudopotential has no 4f wavefunction - use the SSSP one.
* *`*** buffer overflow detected ***`* right at the start: Ubuntu's quantum-espresso package - use option A of step 1.
* *mpirun complains about slots* or prints shared-memory ("vader" / "CMA") warnings in WSL: run with `NP=` equal to
  the number of physical cores, or `NP=1`; the warnings alone are harmless.
* *pw.x not found*: `conda activate qe` first (option A).
* The run can be repeated; it overwrites its own folder.

## Recipe

The cases of this script are also Quantum ESPRESSO recipes (`dft/prayoga_dft/qe_recipes/`, format in
`docs/QE_RECIPES.md`): the web version writes the same inputs from them and runs them on the server.
