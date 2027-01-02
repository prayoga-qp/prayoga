# Quantum ESPRESSO on the server: the DFT module

**DFT (Quantum ESPRESSO)** is a module of its own, like SKFitter and NEGF Transport: a DFT project runs a recipe
([QE_RECIPES.md](QE_RECIPES.md)) on the server and shows its band structure, lattice and run summary - a user can stop
there - and **Use in SKFitter** makes an SKFitter project from the result. In SKFitter, step 1 "DFT data" has
**Import from a DFT project** next to VASP and Quantum ESPRESSO files. Preparing and checking a recipe is open to
every plan (`dft.enabled`); running Quantum ESPRESSO is an Advanced-plan feature (`dft.qe_run`). Internally the module
is general (`dft`): each run names its code (`qe` today), so another code can be added later as a job kind
`dft.<code>` with its own queue and plan switch.

## When a run fails

Optional steps after the band projections do not fail a run: the spin texture (bands.x), the work function (pp.x),
the moments per atom and the **density of states** (projwfc.x on the DOS k-mesh: "d_matrix: D_S not orthogonal"
stopped hexagonal runs of Dec 2026) end with a warning, and the run succeeds with what it has.

A failed run keeps, in its project, `<seed>_qe_failed.zip`: every input and output file, the programs' error
streams, Quantum ESPRESSO's CRASH file(s) (the message of the process that stopped), the recipe and the job log; and,
when its SCF had finished, the SCF's charge density and output, so that a new run can start from them (`from_run`
below) instead of repeating the SCF. On the web page a run whose SCF is kept shows **From this SCF** in the run
history: it loads that run's recipe (the relaxed structure, without the relaxation) and the next runs start from its
charge density - change the band path, bands, diagonalisation, DOS or projections (the seedname becomes
<seed>_bands2, _bands3, ... - the first not used in the project - to edit; the page warns if another run has it); "Run with its own SCF" goes back.
**Continue this SCF** (P2, 20 Dec 2026) runs that SCF again, starting from its charge density (pw.x `startingpot =
'file'`), then everything a run does after its SCF: to tighten conv_thr (before phonons, say), use another SCF k-mesh
or more bands, or finish an SCF that stopped unconverged (a time limit, electron_maxstep). conv_thr and the other
electrons' settings, nbnd, the SCF k-mesh and `tstress` / `tprnfor` may change; the structure, pseudopotentials,
cutoffs, spin, U, occupations, the expert system settings and any electric field / dipole / gate stay. The run keeps
its own density (seedname <seed>_scf2, _scf3, ...), so it can be continued again; the page switches between the two
modes. Both start from the run's relaxed recipe without the relaxation (a relaxation left in the recipe is refused by
the server; the page drops it and its Relaxation tab offers no relaxation then). `GET /api/dft/projects/{id}/runs`
gives each run without a kept SCF `scf_missing`, the reason: an illustrative project's run, a run that used another
run's SCF, an expired density (`dft.density_retention_days`), an SCF that did not finish. A continued run's
`scf_from` records `density_read` (pw.x printed "The initial density is read from file") and the SCF's `iterations`
(stack, 20 Dec 2026: Si 3 iterations against ~9 from scratch); without that line the run carries a warning that the
SCF may have started from atomic densities.
**Phonons** (P3; the recipe's `phonons` block, docs/guide/RECIPES.md; `dft.phonons`, Advanced): ph.x runs on the
worker after the SCF, then q2r.x and matdyn.x (the image has all three). Check (`POST /api/dft/check`, `phonons`)
gives the q-points after symmetry, the perturbations, ph.x's rough time on the worker's processes and the **parts**:
the q-points split into whole q-points (ph.x's time per q from its k-points - the SCF mesh reduced by the small group
of q, k and k+q - times its modes, ×1.75 for a large moment; `prayoga_dft.qe_phonons.q_work`, `time_factor`) so that each part, with its SCF and the rest of a
run, fits in 80 % of the plan's job time limit; refused only when one q-point does not fit (D2), and with a relaxation
when there is more than one part. A run in parts is a chain of jobs: each part that is not the last runs its SCF and
ph.x on its q-points and keeps the dynamical matrices so far (`<seed>_qe_ph_dyn_part<n>.zip`); when it finishes, the
next part is queued as the same user with the limits of then (`phonon_continue`; a part that cannot be queued leaves
`phonons_stopped` in the result); the last part adds the earlier matrices, q2r.x, matdyn.x and the bands, DOS and
projections. Each part counts in the QE hours. A run with phonons keeps `<seed>_qe_phonons.json` (`GET
/api/dft/runs/{job}/phonons`) and `<seed>_qe_ph_dyn.zip` (the matrices and the force constants).
**Phonons by finite displacements** (P4; `phonons.method: finite_displacement`; `dft.phonons` and, on the Advanced
plan, `dft.phonon_max_supercell_atoms` 128 and `dft.phonon_max_displacements` 24, D7): phonopy chooses the displaced
supercells; each is an SCF with forces on the worker (`prayoga_dft.qe_phonopy_run`), and the last part runs the cell
itself (SCF, bands, projections; ph.x at Γ for ε∞ and the Born charges when the LO-TO term comes from DFPT) and
phonopy's force constants (symfc), dispersion and DOS. Check gives the supercell, its atoms, the displaced supercells,
one supercell's rough time and the parts: items 1..N are the supercells, N + 1 the cell and phonopy, cut into whole
items within 80 % of the job limit (D2), a chain of jobs as for DFPT; each part keeps the forces so far
(`<seed>_qe_fd_forces_part<n>.zip`). The run keeps `<seed>_qe_phonons.json` (the same format as DFPT, with `method`,
`supercell`, `displacements`, `nac`), `<seed>_qe_phonopy.yaml` (phonopy's file with the force constants) and
`<seed>_qe_fd_forces.zip` (each supercell's forces and SCF output). The Check also estimates a displaced
supercell's memory and time by pseudopotential type (`prayoga_dft.qe_phonopy.SUPERCELL_MEMORY_FACTORS` /
`SUPERCELL_SCF_FACTORS`, the recipe's largest; memory_need's arrays × 3.15 ultrasoft, × 1.5 PAW, × 2.4
norm-conserving until measured, each about 5 % above pw.x's own report for the 64-atom Si and MgO supercells, plus
each process's own memory; the SCF × 0.456 ultrasoft, × 0.30 PAW): over the small queue's QE_SMALL_MEMORY the run goes to the main queue and the note says so;
over QE_MEMORY it is refused. Either way the message offers the smallest supercell when the default chose a larger one
for its q-grid, with the labelled points it would interpolate. The memory guard's message names the worker's own
setting (QE_SMALL_MEMORY on the small queue).
**A magnet in ph.x's time.** ph.x's linear response converges more slowly with a large moment: a run whose moment is
2 Bohr magnetons or more per magnetic atom (the SCF's absolute magnetisation) counts ×1.75 (bcc Fe, 2.32; fcc Ni,
0.75, and hcp Co, 1.84, need none - the model already runs long for metals: Cu 0.69 of its estimate). The moment comes
from the newest finished run of the same project with the same structure (the same atoms, spin and U, the cell within
2 %, positions within 0.02) - every run records its SCF's magnetisation; without one a magnet gets the factor and the
Check says the time is an upper bound. The factor rests on one large-moment case (bcc Fe). The job keeps the moment
(`magnetic`), and every part of a run uses the first part's. Every run also records its gap on the SCF mesh (`scf_edges`).
A bands run that fails under the Davidson diagonalisation - with an error box, or with one MPI process aborting and no
message - is run again once with `cg`; `bands.diagonalization` sets it for
the bands and DOS runs from the start. The first attempt's output, error stream and CRASH file are kept as `*.1`
(in the failed or cancelled run's `<seed>_qe_failed.zip`, the finite-displacement supercells' `disp_NNN/` too), and
the job's messages say why it was retried and what the first attempt printed. No retry with `cg` when the step's SCF
had converged (the failure came after it: forces, stress, writing), or when `cg` - about 4 × the first attempt's
time (`qe_run.CG_SLOWDOWN`) - would need more than 1.5 × what the job has left: the run fails with the first error.
A finite-displacement job's supercell SCFs run in k-point pools (`pw.x -nk`, `qe_phonopy.supercell_pools`): the
largest divisor of the processes that is at most the supercell's k-points, keeps 4 processes or more a pool, and
keeps the memory - each pool has its own grids and work arrays, which the Check's estimate counts - within
QE_MEMORY; the job's messages name the pools. A supercell with a HUBBARD card has its SCF time × 4.9
(`SUPERCELL_HUBBARD_FACTOR`, from one NiO U+V run on 24 processes in one pool).

## Memory (28 Nov 2026)

A pw.x run on N MPI processes needs its arrays (spread over the processes) plus each process's own memory (the
program, MPI buffers, FFT plans): 150 MB + 1.05 x the process's share of the arrays, at most ~0.75 GB - the value
measured on the 292-atom twisted bilayer below (`prayoga_dft.qe.process_overhead_mb`; graphene on 2 processes: ~0.2 GB
each). Three things look at it:

- **Check (before Run):** `prayoga_dft.qe.memory_need(estimate, N)` adds up the SCF's wavefunctions, beta
  projectors, dense-grid arrays and the largest work array - the diagonaliser's work space (Davidson: 3 x
  diago_david_ndim x the wavefunctions), the starting wavefunctions, or, with PAW / ultrasoft files, the augmentation
  charges on the dense grid (dense G-vectors x (atoms of a species + projector pairs); this grows with atoms x grid
  and is the largest part for big PAW cells) - plus N x that own memory. Above 90 % of `QE_MEMORY` the check warns with the
  numbers and what to change. The command line (`python -m prayoga_dft.qe_run ... --check-only --np N`) prints it.
- **At start-up (memory guard):** pw.x prints its own estimate ("Estimated total dynamical RAM > X", a lower bound)
  before the first SCF iteration. The runner reads it and stops the run at once when that plus a third of each
  process's own memory is more than the smallest of: the worker's limit (`QE_MEMORY`, or its cgroup's), what is left
  of the cgroup's limit (memory.max less memory.current), and the memory available on the machine - MemAvailable from
  /proc/meminfo, read by the runner (the host's inside a container without a limit; pw.x's own "available memory"
  figure - QE 7.5's c_getMemAvail, sysinfo's free + buffer memory without the page cache - is used only when that
  cannot be read: on a CI runner just after an image build it showed 0.4 GB of 16 GB).
  It would be killed later anyway. It warns when that plus the whole own memory is more. The log has one `memory:`
  line with every figure; `PRAYOGA_QE_MEMORY_GUARD=0` switches the stop off.
- **When killed:** a pw.x process killed by signal 9 (the kernel's or the container's out-of-memory killer; the
  only trace is mpirun's "exited on signal 9 (Killed)" in the error stream) is reported as out of memory with the
  processes, the diagonaliser, pw.x's estimate and what was available, not as an MPI start-up problem. Quantum
  ESPRESSO's citation and news boxes (vdW-DF prints two) are no longer taken for the error message.

What lowers it, in the order the advice gives: `extra.electrons.tqr: true` (real-space augmentation: no dense-grid
augmentation array; less accurate - compare the energies with a run without it on a smaller cell);
`extra.electrons.diagonalization: ppcg` or `paro` (a smaller work space than Davidson; `cg` the smallest, slowest);
fewer MPI processes (`QE_NPROCS`; each carries its own memory, up to ~0.75 GB); a lower `ecutrho`, fewer bands or k-points; more
`QE_MEMORY`.

Example (22 Nov 2026, the Windows stack): the 11.64 deg twisted bilayer - 292 atoms, PAW, rev-vdW-DF2, nbnd 620,
45 / 360 Ry, 24 processes, Davidson - was killed three times at the first SCF iteration. pw.x's own estimate: 44.6 GB
(1.86 GB per process, of which the augmentation charges 1.27 GB); with the processes' own memory ~62 GB, against
`QE_MEMORY=44g` and 42-54 GB available in Docker's VM. The model: arrays ~46 GB, ~64 GB on 24 processes; with `tqr` on
12 processes ~39 GB. That stack's `deploy/.env` also had `WORKER_MEMORY=50g` and `QE_SMALL_MEMORY=4g`: 98 GB of limits
on a ~55 GiB VM, so a big QE run and a big WannierBerri job at the same time could fill the VM. Keep the sum of the
job workers' limits (`QE_MEMORY` + `QE_SMALL_MEMORY` + `WORKER_MEMORY`) at least 5 GB below the VM's memory - e.g. 24g
/ 6g / 20g for everyday use, and 41g / 1g (`QE_SMALL_MINUTES=0`) / 8g for a session of big QE runs (switch with no
jobs running): the memory profiles of docs/guide/INSTALL.md, which `tools/stack_check.py` checks.

**postw90 on the QE worker (23 Dec 2026).** Properties' postw90 jobs (BoltzWann Boltzmann transport, the Kubo optical
conductivity, postw90's own AHC) run in `worker-qe` (queue `qe`, next to the wannier90.x that made the runs), so
`QE_MEMORY` limits them too. Their memory grows with the number of Wannier functions squared times the k-points:
the EuMn₂Bi₂ O1 Boltzmann run (128 spinor functions, 48 × 48 × 12) peaked at **27.6 GiB** in worker-qe on the
Windows stack - more than the everyday profile's 24g, so such runs need the big-QE profile (41g). A smaller model or
mesh scales down accordingly (half the k-points, about half the memory; 64 functions, about a quarter).

## The work folder and disk space (1.0.x, 29 Dec 2026)

Every job works in a folder of its own under `/data/work` (`job_<id>_...`) and removes it when it ends. A worker
process that is killed - out of memory, the hard time limit, a container restart or crash - never gets there: on the
desktop stack 14 such folders of failed jobs (4 dft.qe, 2 wannier.qe the largest) held ~325 GB (Oct-Dec 2026) and
helped fill the host drive. Now **the sweep** (prayoga_server/workdirs.py) removes every job folder whose job is no
longer queued or running: at each worker's start, every 10 minutes (beat) and in the nightly clean-up. A job folder
younger than 10 minutes is kept whatever its job's status (a grace period, in case a job's folder appears before its
status says so). By hand:

    docker compose ... exec worker python -m prayoga_server.workdirs --dry-run      # what would go, what is kept

**Kept folders** (`/data/work/kept/<name>`) outlive their job on purpose (a run that a later job continues). Each has
`KEPT.json`: the job that made it and the jobs that used it, why, its last use and how many days it is kept after
that. The sweep removes one only when it has expired and none of its jobs is queued or running; the work that made it
removes it when it is done. Kept charge densities, a transport chain's region files and the T(k||) passed between its
pwcond.x stages, and a run's results are stored files (the `files` volume), not work folders: the retention clean-up
handles them.

**Disk space.** Inside Docker Desktop (Windows, Mac) `df` in a container shows Docker's virtual disk (~1 TB), not the
host drive's free space, so the server cannot see the host drive filling. Set `WORK_MAX_GB` in deploy/.env below the
host drive's free space (minus what the database and stored files need): new QE jobs are refused above it, and the
administrators get a notice at 90 % (once a day). `python -m prayoga_server.live_check` prints the folder's size,
its kept part and the cap. Check the host drive itself from Windows (e.g. `Get-PSDrive C`), and keep Docker's disk
image (`docker_data.vhdx`) on a drive with room.

## Charge-density formats (.dat / .hdf5, 29 Nov 2026)

A run that starts from an earlier SCF (bands or DOS from a saved density, a Wannier run from a DFT run) unpacks that
run's `qe_density.zip`. Quantum ESPRESSO stores the density as `charge-density.dat` when it is built without HDF5 and
as `charge-density.hdf5` when built with it, and each build reads only its own: a build without HDF5 stops in
pw2wannier90.x with "Error in routine read_rhog (1)" on an `.hdf5` density (issue 37, 28 Nov). The QE worker image
compiles QE 7.5 without HDF5 (`.dat`); conda-forge's QE (`QE_LIBXC=0`, images before QE was compiled here, and the
environment some illustrative examples were made with) writes `.hdf5`.

- **On restore** the density is converted to the format of the worker's pw.x (`prayoga_dft.qe_density`, with h5py:
  the same G-vectors and coefficients, exactly) and the job log says so. The format is detected from pw.x (`ldd`:
  linked to libhdf5 or not); `PRAYOGA_QE_DENSITY_FORMAT=dat|hdf5` overrides it. The image build prints it ("QE
  charge-density format: dat").
- **When it cannot be converted** (no h5py on the worker) the run stops before pw.x starts: "The earlier run's charge
  density is stored as ... Run the SCF again (DFT -> Run, same recipe) and start this run from the new SCF."
- **A server's stored densities (read-only):** `tools/wb_audit/qe_density_formats.py`, copied into the API
  container and run there (tools/wb_audit/README.md), lists every stored `qe_density.zip` with its format and counts
  them (the live server's migration).
- **Stored densities, one pass:** `python -m prayoga_dft.qe_density --check FILE...` lists the format of each
  `qe_density.zip` (or `<prefix>.save` folder); `--to dat FILE...` converts them in place (the other entries and the
  dates unchanged; without `--to`, the local pw.x's format).
- The illustrative examples' densities are all `.dat` (wannier-iron-soc, -iron-spd and -gaas-sp were converted on
  29 Nov 2026; `tests/test_qe_density.py` keeps it so). Checks: `.dat` -> `.hdf5` -> `.dat` gives the same file for
  real QE files (copper example, QE 6.7; WannierBerri's Fe and diamond data); QE 7.6's own `.hdf5` (nspin 2 / 4,
  Gamma) comes back with the same attributes and numbers; pw.x 7.6 started from the converted copper density and the
  converted iron-soc density gives their converged energies in the first iteration (-213.09711608 vs -213.09711609
  Ry, written by QE 6.7; -250.64568967 Ry exactly).

## On the web page (a DFT project)

1. **The recipe**: a ready-made one (the materials of the illustrative projects and "Graphene (quick test)"),
   a **structure file** (CIF, POSCAR / CONTCAR, XSF: read into a complete recipe - the standard primitive cell, the
   standard conventional cell or the file's own, scaled, the vacuum of a 2D layer; the standard band path; the
   library's pseudopotentials and cutoffs; the summary says the space group, atoms, dimensionality, path and k-mesh,
   with warnings and notes; see QE_RECIPES.md "From a structure file"), an entry of a **structure database** (COD,
   OPTIMADE providers, the Materials Project - searched on the server, then read like a structure file; see
   "Structure databases" below), a recipe file (.yaml / .json), or pw.x inputs
   made with another tool (Materials Cloud's input generator, BURAI, PWgui, ASE): the SCF input and, for the k-path,
   the bands input. The form shows the main settings (spin, cutoffs, occupations, SCF k-mesh, bands, conv_thr); the
   **Structure** tab draws the cell in 3D (with the starting moments as arrows) and lists the atoms (species and
   coordinates to change, add, remove); **Magnetism** sets a starting magnetisation per atom, lists the cell's
   ferro- and antiferromagnetic orders and makes supercells; **DFT+U** sets a U per species with suggestions; **Band
   path** edits the k-path from the cell's special points (QE_RECIPES.md, "Magnetism, DFT+U and the band path"),
   or loads a list of k-points from a file ("k1 k2 k3 [label]" per line in crystal coordinates, a K_POINTS crystal /
   crystal_b card, or recipe rows): a list becomes nodes with no points in between, so pw.x computes exactly those
   points - an off-path grid, for example, kept with "From this SCF";
   **Defects** makes a defect supercell - the supercell with the defect's periodic images at least a given distance
   apart (10 Å; the smallest is recommended), vacancies, substitutions, antisites and interstitials picked from the
   host's sites by symmetry class (in the table or by clicking an atom in the 3D view) and its empty places, several
   for a complex - and sets the **relaxation** of the atoms (pw.x relax before the SCF; atoms held fixed by number
   or beyond a distance from the defect) for any recipe (QE_RECIPES.md, "Relaxation and defects"); the defect can be
   spin-polarised (a starting moment on the defect and its nearest neighbours, the total moment free or fixed) and
   its symmetry broken before the relaxation (Jahn-Teller); a defect supercell's tab offers **Make the host
   reference** (the perfect supercell with the same settings, D-2);
   everything else - the k-path, expert settings - is edited in the **Recipe (YAML)** tab, which the form and the
   checks follow. "Download recipe" saves it.
2. **Pseudopotentials**: the **protocol** (Fast / Balanced / Precise) and the **library** (SSSP efficiency or
   precision, PseudoDojo SR or FR, ... - the ones installed here) set the pseudopotentials, cutoffs, SCF k-mesh,
   smearing and SCF accuracy together (QE_RECIPES.md, "Libraries and protocols"); notes say when an element is not
   in the library or spin-orbit takes fully relativistic files. Then one row per species, prefilled with the
   library's recommended file (★); each file shows its source, type, relativistic kind, functional, valence, atomic
   wavefunctions and suggested cutoffs, and warnings such as "no f wavefunction". "Use the recommended files and
   cutoffs" fills both in; the choice and the cutoffs stay the user's. **Your own pseudopotentials**: UPF files
   added to the project (at most 10 MB each) are checked by the server (element, type, relativistic kind,
   functional, valence, wavefunctions - or why a file cannot be used) and offered in the table as "your file", for
   this project only; a run fetches them like any input file. **Checks** (live, against the user's plan and the server's library): errors (Run stays
   off), warnings and notes, the size of the calculation with a rough run time, and the files SKFitter will get.
   The **Inputs** tab shows the three Quantum ESPRESSO inputs.
3. **Run**: the job waits in the Quantum ESPRESSO queue (its position is shown), then reports its progress (SCF
   accuracy, k-point of the bands run) and can be cancelled. When it is done: the band structure and the lattice
   (SKFitter's views), a summary (Fermi energy, gap along the path, time per step), "Download data" (the run:
   inputs, outputs, recipe, provenance, and projwfc.x's files in `pdos/`) and "Download figures" (the band
   structure, the density of states per element, the spin texture <σz> along the path and a slab's planar-averaged
   potential, whichever the run has, as PNG at 300 dpi and SVG, drawn on the server by `prayoga_core.figures` with a
   footer naming the run, the recipe, the project and the QE version; `<seed>_dft_figures.zip`). The recipe and the run are remembered in
   the project. Under Run: the user's **Quantum ESPRESSO hours** this month (used and left); with none left Run is
   off. The summary also gives whether the gap along the path is direct, and for spin-polarised runs the
   magnetisation (total, absolute and per site, from pw.x).
   - **Send feedback** (under the calculation): a kind, a rating and a message, sent with the page, the project and
     the run on screen. Admins read it in **Admin → Feedback** (new / read / done, with a note).
   - **Density of states** (a box in the settings, with its k-spacing): the run adds pw.x nscf on a dense uniform
     mesh and projwfc.x; a **Density of states** tab then draws the total and the DOS per element or per element
     and orbital (E - E_F; spin down below zero for spin-polarised runs). Older runs have only the projections
     along the k-path in their zip (`pdos/`), which the summary says.
   - **Spin texture** (a box in the settings, only for spin-orbit or non-collinear runs): bands.x adds
     ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ for every state along the path; a **Spin texture** tab colours the bands by one component
     (or the in-plane magnitude) within an energy window, and the runs table marks such runs **spin**. States in a
     degenerate pair (inversion × time reversal, Kramers pairs at the time-reversal invariant points, or a pair
     closer than the threshold whose spins cancel) are grey open circles: their spin is not defined state by
     state, which is not the same as zero spin. A crystal with inversion × time reversal says so above the plot.
     The run keeps `<seed>_qe_spin_texture.json` and `<seed>_qe_spin.1/.2/.3` (QE_RECIPES `spin_texture`).
     A spin map (`spin_texture.map`, QE_RECIPES) shows instead: at an energy you choose, each band's
     constant-energy contour on the kx-ky grid with arrows of its in-plane spin, the arrowheads coloured by σz.
   - **Relaxation** (a recipe with `relax`): the summary gives its steps, the energy change and the largest move;
     a **Relaxation** tab lists how far each atom moved (the largest first) and has "Continue from the relaxed
     structure" (a new calculation with the relaxed positions, no relaxation). The lattice and the bands are those
     of the relaxed structure; `<seed>_qe_relaxed.yaml` and the zip (`relax.in`, `relax.out`) keep it.
   - **Defect levels** (a defect supercell, D-2): a level diagram - the host's valence and conduction bands shaded,
     the supercell's bands as lines, the localised ones thick and coloured by occupation, one column per spin, the
     Fermi level dotted - and a table of the localised states near the gap (energy from the host's valence top,
     width, in the gap or a band, filled / empty / electrons, share on the defect and its neighbours, orbital
     character, atoms), with the moments: the total, on the defect and its shells, and per atom (Lowdin from
     projwfc.x on the SCF, which spin-polarised defect runs add; pw.x's sphere values beside). The band edges
     come from the project's newest **host
     reference** of the same supercell (or one chosen; else the defect cell's own bulk-like bands, with a warning).
     `GET /api/dft/runs/{job}/defect_levels?host=<job>|none&window=2` gives the same; `<seed>_qe_defect_states.json`
     (and the zip) keep the analysis. The density of states of a defect run adds "On the defect and its shells".
     `POST /api/dft/defects/reference` makes the host reference (from the defect recipe, or `{recipe: host, matrix,
     like}`); `/defects/build` takes `spin` and `distort` (QE_RECIPES.md, "Defect levels").
   - **Formation energy** (a defect supercell, D-3): the formation energy against the Fermi level - a line per
     charge state, the lowest thick, the transition levels marked - from the project's runs of the same defect in
     its charge states (made in the Defects tab: "Make this charge state"), its host reference and the elements'
     references ("Chemical potentials" in the Defects tab: one button per element), with the rich limit (a host of two
     elements) or delta mu, and the static dielectric constant for charged states; a table gives each charge state's
     terms and its correction (E_PC, the potential alignment on the far atoms). QE_RECIPES.md, "Formation energies".
   - **Work function** (a slab made in the Surfaces tab, D-4): the planar-averaged electrostatic potential along the
     normal (pp.x after the SCF), the Fermi level and the vacuum levels on both sides, the work function of each face
     (two with the dipole correction); `<seed>_qe_potential.json` keeps it; `GET /api/dft/runs/{job}/work_function`.
   - **Surface energy** (a clean slab): gamma of the unrelaxed and the relaxed face(s) in J/m^2 against the project's
     oriented bulk reference of the same slab ("Make the oriented bulk reference" in the Surfaces tab).
   - **Adsorption energy** (a slab with adsorbates): per adsorbate against the clean slab ("Make the clean slab
     reference") and the gas references (a molecule in a box, or an element's reference such as 1/2 O2), with the
     change of the work function. QE_RECIPES.md, "Surfaces and adsorbates". The QE worker needs `pp.x` (in the
     image's Quantum ESPRESSO).
   - **Runs of this project**: every run (status, the main settings, gap, time) with **Show** (puts it back on
     screen), **Duplicate** (a new recipe from its settings), **Provenance** (`<seed>_provenance.json`: recipe,
     pseudopotential files with md5 and the libraries' citations, Quantum ESPRESSO's version, processes, the time of
     each step, who ran it and when, the results, what to cite) and **Compare**: tick two or three finished runs -
     their bands in one plot (one colour per run, Fermi levels at zero; different paths are stretched to the first
     one's length) and their settings side by side (protocol, library, pseudopotentials, cutoffs, k-mesh, spin, U,
     moments, ..., gap, Fermi energy, time), the ones that differ marked; "Only the settings that differ".
4. **Use in SKFitter**: a new SKFitter project with copies of the run's files, which reads them as soon as it
   opens and continues with the fit set-up.

Base-plan users can prepare and check a recipe (against their own plan's limits) and get a "Request access" button;
Run stays off.

**In SKFitter** (step 1 "DFT data"), **Import from a DFT project** lists the finished runs of the user's DFT projects
(`GET /api/dft/runs`); **Import** copies the run's Quantum ESPRESSO files into the SKFitter project as uploaded files
(`POST /api/skfitter/import_dft`) and reads them. The copies (file kind "copy") belong to the SKFitter project:
deleting the DFT project later does not touch them; they count against storage like uploads and are kept as long as
results.

## DFT - Illustrative Projects

Ten finished runs of the G-6 pilot, in `examples/dft/dft-<id>/` (shipped in the server image with the Materials ones):
the run's files (SKFitter's QE files, DOS, provenance, run zip; large ones gzipped), `recipe.json`, `summary.json`,
`example.json` (name, material, speciality, reference, the check, "try this") and `GUIDE.md`. The page lists them
(`GET /api/examples`, `product: "dft"`), **Open** (`POST /api/examples/{id}/open`) makes a DFT project of the user's own
and a `dft.example` job (normal queue, no QE hours) copies the run in and reads it as `dft.qe` would, so the bands, DOS,
summary, provenance, Compare and "Use in SKFitter" work. **Try this** (`POST /api/examples/{id}/try/{try}`) makes a new
DFT project with the recipe changed (protocol, library, spin - the protocol is applied again so spin-orbit gets fully
relativistic files -, set / unset fields, lattice scale, DOS), ready to check and run. Access as for the Materials
ones (Admin → Illustrative Projects). To remake them from new pilot runs:

```
docker compose -f deploy/docker-compose.local.yml cp tools/dft_pilot/export_examples.py api:/tmp/export_examples.py
docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/export_examples.py --user <pilot user>
docker compose -f deploy/docker-compose.local.yml cp api:/tmp/dft-examples.zip build/dft-examples.zip
python tools/dft_pilot/make_examples.py build/dft-examples.zip
```

## Structure databases

The "Database" source of a DFT project searches, on the server: the **COD** (experimental structures), **OPTIMADE
providers** (computed structures) and the **Materials Project** (needs an API key). Searches and the structures taken
are cached for a day (Redis, else the API process's memory); each user may reach the databases 20 times a minute (cached
answers are free). The server needs outbound HTTPS to the databases' sites.

- **The Materials Project key of the site**: Admin → Structure databases → paste the key from the Materials Project
  dashboard → "Check and save" (the Materials Project is asked first; a wrong key is refused). It is stored encrypted
  (table `secrets`, Fernet with a key derived from `PRAYOGA_SECRET_KEY`) and shown only by its last characters; "Test
  the key" asks the Materials Project again; "Remove" takes it away. With it, every DFT project can search the
  Materials Project.
- **A user's own key**: in a DFT project, "Search the Materials Project with your own API key..." (or "Use your own
  ...", when the site has a key). Checked the same way, stored encrypted for that project only, removed with the
  project; it is used before the site's key.
- If `PRAYOGA_SECRET_KEY` changes, stored keys can no longer be read: the Admin console and the project say so, and the
  key is entered again.
- **What is offered** (`deploy/.env`):

  | Setting | Default |
  | --- | --- |
  | `PRAYOGA_STRUCTURE_DATABASES` | `["cod","optimade","mp"]` (leave one out to switch it off) |
  | `PRAYOGA_OPTIMADE_PROVIDERS` | JSON, name → address: Alexandria (PBE, PBEsol), Materials Cloud MC3D (PBEsol) and MC2D, OQMD, JARVIS-DFT |
  | `PRAYOGA_COD_URL`, `PRAYOGA_MP_API_URL` | the public sites |
  | `PRAYOGA_DB_TIMEOUT_S`, `PRAYOGA_DB_CACHE_HOURS`, `PRAYOGA_DB_SEARCHES_PER_MINUTE` | 25 s, 24 h, 20 |

## How it runs

- The job kind is `dft.qe` (`server/prayoga_server/products/dft.py`; routes `api/dft.py`). It runs `pw.x` (SCF),
  `pw.x` (bands along the recipe's path) and `projwfc.x`, saves SKFitter's files (`<seed>_qe_bands.xml`,
  `_qe_bands.in`, `_qe_scf.out`, `_qe_projwfc_up` [, `_down`]) and `<seed>_qe_run.zip` (inputs, outputs, recipe,
  summary) in the project, then reads them as the `skfitter.dft` job does. Its result has the same shape as a
  `skfitter.dft` result, plus `qe` (Fermi energy, gap along the path, time per step, warnings) and `qe_files`.
- QE jobs go to the queue **`qe`**, served by its own worker (`worker-qe`) with **one job at a time for all
  users**. Each user may have one QE job queued or running (`dft.max_active`); at most
  `PRAYOGA_QE_MAX_QUEUE` (20) wait. A queued job reports its `queue_position`; `GET /api/dft/queue` lists
  the queue. The other workers (SKFitter fits, Transport, ...) are not held up.
- The job's time limit is the plan's `platform.job_time_limit_s` (Advanced: 4 h). Cancel and the time limit
  first ask pw.x to stop cleanly, then stop the processes. CPU time of the QE programs counts towards the user's
  monthly compute budget.
- **Quantum ESPRESSO hours** (`dft.qe_hours_month`): the wall time of a user's QE runs (started to finished, or to
  now while running) in the current UTC month. A run is refused once they are used up (the message says how much
  was used of how many hours); a run already going is not stopped. Base 0, Advanced 20; an admin can set another
  value per user (Admin -> Users -> limits).
- Each run saves, besides SKFitter's files, `<seed>_provenance.json` and - with a `dos` recipe - `<seed>_qe_dos.json`;
  both are in the zip too.
- Each run also keeps its **charge density**: `<seed>_qe_density.zip`, pw.x's save folder without the wavefunctions
  (`wfc*.dat`, `atomic_proj.xml`): a few hundred kB to a few MB. A Wannier run (Tight Binding → Wannier, route A;
  docs/WANNIER.md) starts its nscf from it without a new SCF. It is kept `dft.density_retention_days` (default 30,
  set by the admin), shorter than the other results; once it has gone, a Wannier run from that DFT run runs the
  recipe again.
- The QE hours count the Wannier runs from DFT (`wannier.qe`) too; Wannier90 on uploaded files (`wannier.w90`) and
  restarts use the QE worker's queue but no QE hours.
- An illustrative project with "Advanced resources" does **not** lift the QE limits: QE runs follow the user's
  own plan.

## Plan limits (admin panel)

| Limit | Base | Advanced |
| --- | --- | --- |
| `dft.enabled` DFT module (prepare and check) | on | on |
| `dft.qe_run` run Quantum ESPRESSO | off | on |
| `dft.max_atoms` atoms in the cell | 2 | 128 (40 before D-1) |
| `dft.qe_max_ecutwfc` / `dft.qe_max_ecutrho` (Ry) | 40 / 320 | 120 / 1200 |
| `dft.max_kpoints_scf` SCF k-mesh n1 x n2 x n3 | 400 | 20 000 |
| `dft.max_kpoints_bands` k-points on the path | 200 | 2000 |
| `dft.max_bands` bands | 50 | 1000 |
| `dft.max_active` QE jobs queued or running | 1 | 1 |
| `dft.qe_hours_month` QE hours a month (wall time, UTC month; DFT and Wannier runs) | 0 | 20 |
| `dft.density_retention_days` days a run's charge density is kept | 30 | 30 |
| `dft.phonons` phonons (the recipe's `phonons` block) | off | on |
| `dft.queue_choice` choose the queue (Main / Small) in the Run section | off | on |

As with every limit, an admin can raise them for single users.

## Setting it up (pilot server, the same machine)

1. **Pseudopotentials.** Copy the UPF files into `deploy/pseudo/` on the server (mounted read-only at
   `/srv/pseudo` in the api and QE worker). For example, from WSL:

   ```bash
   scp ~/qe/pseudo/*.upf ~/qe/pseudo/*.UPF ~/qe_2d/pseudo/*.UPF  <user>@<server>:~/prayoga/deploy/pseudo/
   ```

   Or let `tools/qe_pseudo/collect_pseudos.py` do it: it copies the files the ready-made recipes need from
   folders you have (`--from ~/qe/pseudo ~/qe_2d/pseudo`; `--all` copies the whole collection), downloads the
   ones the Quantum ESPRESSO site hosts (`--download`), checks each file, and lists what is still missing (the Ce
   and O files come from the SSSP library on Materials Cloud). While the library is empty the page says so.

   Optional source tables with recommended cutoffs (e.g. SSSP's JSON) go in `deploy/pseudo/sources/`.
   The library is re-read when the folder changes. Check it with
   `docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec api python -m prayoga_dft.qe_library /srv/pseudo`.
   The ready-made recipes need: `C.rel-pbe-n-kjpaw_psl.1.0.0.UPF`, `C.pbe-n-kjpaw_psl.1.0.0.UPF`,
   `B.pbe-n-kjpaw_psl.1.0.0.UPF`, `N.pbe-n-kjpaw_psl.1.0.0.UPF`,
   `Ce.paw.pbe.z_12.atompaw.wentzcovitch.v1.0.legacy.upf`, `O.paw.pbe.z_6.ld1.psl.v0.1.upf`.
   **Pseudopotential libraries** (the protocols' SSSP and the library choice): on the server, from the
   repository folder (needs internet; ~150 MB):

   ```bash
   python3 tools/qe_pseudo/install_libraries.py              # sssp-efficiency sssp-precision dojo-sr dojo-fr
   docker compose -f deploy/docker-compose.yml --env-file deploy/.env restart api worker-qe
   ```

   It downloads SSSP PBE efficiency and precision (the newest 1.x from the Materials Cloud Archive) and
   PseudoDojo 0.4 PBE standard, scalar and fully relativistic (pseudo-dojo.org), checks the files against the
   libraries' md5 sums, puts them into `deploy/pseudo/` (PseudoDojo files renamed `El.dojo04-pbe-sr.upf` /
   `-fr.upf`, so the two do not clash) and writes a table per library into `deploy/pseudo/sources/`. Files already
   there are kept; where a file of the same name has other contents (e.g. `C.pbe-n-kjpaw_psl.1.0.0.UPF` from the
   Quantum ESPRESSO site), the library's file is added as `C.pbe-n-kjpaw_psl.1.0.0.sssp.UPF` and its table names
   that. www.pseudo-dojo.org sends an incomplete certificate chain (only its own certificate), which Python cannot
   verify (browsers fetch the missing one): the installer then fetches the issuing certificate from the address the
   site's certificate names and verifies the chain with it - still against this computer's trusted roots. If that
   fails too, download the two archives in a browser and use `--from <folder>`. `--list` shows the
   archives; without internet on the server, download them elsewhere and use `--from <folder>`. Licences: SSSP files
   keep their origins' licences; PseudoDojo is CC BY 4.0 - the page shows each library's citation.
2. **Settings** in `deploy/.env`:

   ```bash
   QE_AVAILABLE=true      # switch the option on
   QE_NPROCS=2            # MPI processes of one QE job
   QE_CPUS=2              # cores the QE worker may use; the other workers keep the rest
   QE_MEMORY=6g           # the QE worker's memory cap (local set-up: 36g by default)
   QE_SPARE_CPUS=2        # CPUs a QE job never takes (default 2)
   ```

   A QE job runs on QE_NPROCS processes, but at most `QE_CPUS` and never on the machine's (or Docker VM's) last
   `QE_SPARE_CPUS` CPUs; when it gets fewer, the job's log says so. One OpenMP thread per process. The api gets
   `PRAYOGA_QE_CPUS` too, so the checks' times use the processes the run will get.
   The local set-up also has a small QE worker (`worker-qe-small`, queue `qe-small`): a run whose rough time on
   `QE_SMALL_NPROCS` processes (default 4) is at most `QE_SMALL_MINUTES` (default 90; 0 switches it off) goes there,
   so short runs (examples, tests) need not wait behind a long one; each worker runs one job at a time. The Check
   names the lane the run will take ("small queue, 4 processes" or "main queue, 24 processes") and gives that lane's
   time; a phonon run counts ph.x in it, and all its parts go to the lane chosen for the first. Give the
   user `dft.max_active` 2 or more (Admin -> limits) to have one of each running.
   **Choosing the queue (1.0.1):** the Run section's Queue - Automatic (the rule above, the default), Main or Small,
   with each queue's load next to it (running / waiting). Small is refused when the run's memory estimate (with the
   margin of 1.2) is over `QE_SMALL_MEMORY`, with the reason; a long run on Small is the user's choice (it still has
   the plan's time per job). No choice changes another limit. Who may choose: the plan limit `dft.queue_choice` (on
   for Advanced) and site admins; `QE_QUEUE_CHOICE=false` switches it off for everyone, and without a small worker
   (`QE_SMALL_MINUTES=0`) there is nothing to choose. Without it the control is not shown and Automatic applies (a
   choice sent anyway is refused). The run card says the queue used and whether it was chosen. The Wannier page's
   Run step (route A) has the same Queue and Automatic rule, on the whole run: its DFT part (none when the DFT run's
   density is kept), the nscf on the full mesh, pw2wannier90.x (about half the nscf) and wannier90.x; the Check lists
   the time of each. Phonons by finite displacements take the DFT page's Queue with every part on the lane of the
   first. Size it with the main worker:
   `QE_CPUS` + `QE_SMALL_NPROCS` + the other workers' cores within the machine.
   **k-point pools (1.0.1):** pw.x and ph.x run with `-nk` pools when that helps: for each step (relax / SCF /
   phonons on the irreducible k-points, bands on the path, the DOS nscf, the Wannier nscf on its full mesh) the
   largest divisor of the process count that is at most the step's k-points and keeps the memory estimate (with the
   margin of 1.2) within the worker's cap. A small cell with many k-points on 4 processes then shares out k-points
   instead of splitting a small FFT four ways. projwfc.x has none (it runs on one process). The Check gives the pools
   per step next to the queue; the job's log has a `[pools]` line. The recipe-level `pools=` of
   `prayoga_dft.qe_run.run_recipe` (default "auto") takes an int or a mapping per step to set them by hand.
   **Time calibration (1.0.1):** each QE and route-A Wannier run records the rough time it was queued with; the
   Check scales its time by the median of actual / estimated over the last 20 runs of that kind on the same queue
   (from 3 runs of a minute or more, within 0.2-5 x) and says "calibrated on N runs here". The rough time
   includes projwfc.x (about 2 s plus 1.1e-7 s per band x k-point x plane wave; measured with QE 7.5).
   `QE_MEMORY` caps the QE worker: a run that needs more is stopped instead of using up the machine (see "Memory"
   below). **`WORKER_MEMORY` is the other worker's** (Properties, SKFitter, WannierBerri): it does not change what a
   QE run may use. On Docker Desktop (WSL) keep `QE_MEMORY` a few GB below the VM's memory (`.wslconfig` `memory=`):
   a VM that runs out can panic its kernel, which restarts every container and stops the running job.

   Size `QE_CPUS` + `WORKER_CONCURRENCY` to the machine's cores; e.g. on 8 cores: QE 4 (QE_NPROCS=4),
   `QE_CONCURRENCY` (default 1) runs that many QE jobs at once; give it `QE_CPUS` = `QE_CONCURRENCY` x
   `QE_NPROCS` (two jobs on the same cores only slow each other down) and memory for both. A user then needs
   `dft.max_active` of 2 or more (Admin -> the user's limits) to have two running.
   two other workers.
3. **Start** (the first build compiles Quantum ESPRESSO with libxc, about 20-40 minutes on 4 cores; later builds
   reuse it; see "libxc" below):

   ```bash
   docker compose -f deploy/docker-compose.yml --env-file deploy/.env --profile qe up -d --build
   ```

   Without `--profile qe` the QE worker is not started; leave `QE_AVAILABLE` false then, or QE jobs would wait
   for ever.
4. **Try it:** an Advanced user opens a DFT project and runs the
   ready-made recipe "Graphene (quick test)" (well under a minute). `tools/qe_pilot/check_server.py` says whether
   the server is ready (settings, library, recipes, MPI in the QE worker); the full run-through with expected results
   is [QE_PILOT_CHECKLIST.md](QE_PILOT_CHECKLIST.md).

With `QE_AVAILABLE=true` in `deploy/.env`, `deploy/update.sh` rebuilds and restarts the QE worker together with the
other services.

**Run times.** The page's "run time about ..." comes from a run-time model (`prayoga_dft.qe.estimate_size`,
`rough_seconds`): the SCF k-points after symmetry (counted as pw.x does), pw.x's smooth FFT grid, the bands and the
k-points of the path, and `QE_NPROCS`. Calibrated in the QE-5 pilot (docs/QE_PILOT_CHECKLIST.md) on the six ready-made
recipes in the Docker QE worker on a laptop: 13 s (graphene quick test) to 4.3 min (graphene with spin-orbit coupling)
on 2 processes, real / model between 0.74 and 1.11; the bands agreed with the illustrative projects within 0.3 meV.
hBN took 118 / 76 / 63 s on 1 / 2 / 4 processes there: more processes than physical cores help little, so set
`QE_NPROCS` = `QE_CPUS` to at most the physical cores you give QE (on an Azure D8s v5/v6, 8 vCPU = 4 cores: 4). Since D-1 the model also counts the orthogonalisation and subspace work of each band (npw x nbnd, `ORTHO_FACTOR`):
without it, defect supercells with 100-250 bands ran 2.6-7 times longer than estimated (hBN C_B, 32 atoms: 2.9 h;
Si V_Si, 63 atoms: 2.5 h, on 8 processes); refitted on both, they are now within 20 %, and the ready-made recipes'
estimates rose by 0-30 % (a little on the safe side).

On your own computer: the same with `deploy/docker-compose.local.yml`:
`QE_AVAILABLE=true docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build`.

## libxc

The QE worker's Quantum ESPRESSO is compiled with **libxc** (the library of exchange-correlation functionals):
`server/Dockerfile`, stage `qe`. conda-forge's `qe=7.5` is built without libxc, so the image keeps conda-forge's
Open MPI, FFTW, BLAS/LAPACK and Wannier90 and compiles QE 7.5 itself (the whole suite) and libxc 6.2.2 against them,
in a throw-away build environment; the programs replace conda-forge's in `/opt/qe`. libxc is built with its Fortran
interface and with `DISABLE_FHC` (as QE's user guide recommends for libxc after 5.0.0). The build stops if pw.x does
not link libxc or does not start.

- **Use a functional of libxc** in a pw.x input with `input_dft`, e.g. PBE from libxc:
  `input_dft = 'XC-000I-000I-101L-130L-000I-000I'` (the numbers are libxc's functional ids; see QE's user guide,
  "libxc"). The DFT module's own recipes do not set `input_dft`: they use the functional of the pseudopotentials
  as before, so their results do not change.
- **Check it:** `tools/qe_pilot/check_server.py` in the QE worker prints `libxc: libxcf03.so..., libxc.so...`;
  or `docker compose ... --profile qe exec worker-qe sh -c "ldd /opt/qe/bin/pw.x | grep xc"`.
- **Versions:** build arguments `QE_VERSION` (7.5), `LIBXC_VERSION` (6.2.2).
- **Compile jobs and compilers (25 Nov 2026):** `QE_BUILD_JOBS` (default 8; `0` = one per core) caps the parallel
  compile jobs of libxc and QE, and `QE_GCC_VERSION` (default 15.3.0) pins conda-forge's GCC / gfortran in the
  throw-away build environments (empty, `QE_GCC_VERSION=`, takes whatever conda-forge's `c-compiler` /
  `fortran-compiler` pick at the time). Both can be set in `deploy/.env` (or `$env:QE_BUILD_JOBS="4"` on the laptop).
  Why: on a 32-core WSL VM the build ran `-j 32` next to a running stack and gcc stopped with an *internal compiler
  error* while parsing a libxc file. If it happens again, lower `QE_BUILD_JOBS` (4) or stop the other containers during
  the build. The image records what built it:
  `docker compose ... --profile qe exec worker-qe cat /opt/qe/share/doc/prayoga/build-compilers.txt`.
  Changing either argument rebuilds the QE layers (20-40 minutes).
- **natx - atoms with a HUBBARD card (22 Dec 2026):** QE's `Modules/parameters.f90` sizes the HUBBARD card's arrays
  for `natx` atoms (QE's own 50); pw.x stops a larger DFT+U / U+V cell in `card_hubbard` with "Too many atoms.
  Increase the value of natx" - a 64-atom NiO U+V supercell for finite-displacement phonons did. The image compiles QE
  with `natx` = build argument `QE_NATX` (default 256: the Advanced plan's phonon supercells reach 128 atoms; the
  input's Hubbard_V array is natx × 27 natx × 4 numbers, 57 MB per MPI process at 256 and 864 MB at 1000, so it is not
  raised further by default). The other limits in that file (`ntypx` 10 species, `npk` 40000 k-points, `lmaxx`) do not
  grow with a supercell. The build stops if natx is not found or not changed, prints the file's parameters and where
  natx is used, and records them: `docker compose ... --profile qe exec worker-qe cat
  /opt/qe/share/doc/prayoga/qe-limits.json`. The runner reads that file and refuses a recipe over its natx before
  pw.x starts; the API's Check uses `PRAYOGA_QE_NATX`, which the compose files set from the same `QE_NATX` (default
  256; `prayoga_dft.qe.QE_NATX` without it) - with `QE_LIBXC=0` (conda-forge's QE, natx 50) set `QE_NATX=50` in
  `deploy/.env`. Over it the Check refuses the recipe
  (`hubbard.natx`) or the phonon supercell (`phonons.natx`, with the largest supercell that fits). Changing
  `QE_NATX` rebuilds the QE layers.
- **An internal compiler error that does not repeat on a retry points to the machine, not the image.** The build is
  deterministic (fixed sources, pinned compilers): a compiler crash that moves to another file, or goes away when the
  build is run again unchanged, means the machine computed something wrong under load: run a memory test (Windows
  Memory Diagnostic, MemTest86), and try the RAM at its standard speed (XMP / EXPO off in the BIOS); with WSL, also
  give its VM less memory and fewer processors (`.wslconfig`). Seen 25-26 Nov 2026 on the Windows stack: gcc crashed
  on a libxc file at `-j 32`, then, with `QE_BUILD_JOBS=4`, gfortran 15.3.0 crashed on Wannier90's `parameters.o` in
  its serial make; the retry built cleanly with nothing changed.
- **Without libxc** (conda-forge's programs, a build of a few minutes): `QE_LIBXC=0` in `deploy/.env` (or
  `$env:QE_LIBXC="0"` before `docker compose` on the laptop), then rebuild the QE worker.
- The CI job "QE worker image" (`.github/workflows/qe.yml`) builds the image and runs an SCF of diamond with libxc's
  PBE inside it.

## Upgrading: the QE workers too

The QE worker's image (`prayoga-qe-worker`, target `qe-worker`) carries PRAYOGA's server code and SKFitter as well as
QE, so every upgrade rebuilds and recreates it - **with `--profile qe`** (its QE layers come from Docker's build cache
unless the stage `qe` changed, so this takes about as long as the server images), then checks that every container
runs the image just built:

```bash
QE_AVAILABLE=true docker compose -f deploy/docker-compose.local.yml --profile qe up -d --build
python tools/stack_versions.py --fix          # every container on its current image, the same PRAYOGA / SKFitter
```

On a server `deploy/update.sh` does both (with `--profile qe` when deploy/.env has `QE_AVAILABLE=true`). Services of
the `qe` profile are neither built nor started nor recreated by a command without `--profile qe`: QE workers that are
running keep running on their old image (their server code and SKFitter older than the api's - found on the Windows
stack, 10 Dec 2026, worker-qe / worker-qe-small on SKFitter 1.1.4 after the rebuild); `tools/stack_versions.py`
names them and `--fix` recreates them. To stop them instead:
`docker compose -f deploy/docker-compose.local.yml --profile qe stop worker-qe worker-qe-small`. While no QE worker
runs, set `QE_AVAILABLE=false` (and restart the api), or QE and postw90 jobs wait in the queue until one starts.

The QE layers are reused from Docker's build cache as long as the stage and its arguments are unchanged; a cleaned
build cache (`docker builder prune`, `docker system prune`, Docker Desktop's "Clean / Purge data", or its automatic
clean-up when the disk fills) or a newer `condaforge/miniforge3:latest` pulled since makes the next `--profile qe`
build compile QE and libxc again. `docker buildx du --verbose` lists what the cache still holds.

## Moving QE to a machine of its own

When QE jobs wait too long, run `worker-qe` on a second machine: the same image (target `qe-worker`), the same
`deploy/.env`, with `PRAYOGA_DATABASE_URL` and `PRAYOGA_REDIS_URL` pointing to the main server (open those ports to
the second machine only, e.g. a private network in the same Azure region) and the files in S3 / Azure-compatible
object storage (`PRAYOGA_STORAGE_BACKEND=s3`), because the `files` volume is local to the main server. Then stop
`worker-qe` on the main server. Nothing else changes: the queue and the web page are the same.

## API

| Route | What |
| --- | --- |
| `GET /api/dft` | available here?, allowed for this user?, QE limits, ready-made recipes, library, the libraries and protocols, queue, `budget` {hours, used, left} |
| `GET /api/dft/templates/{id}` | a ready-made recipe (JSON and YAML) |
| `GET /api/dft/pseudos?elements=Ce,O&spin=none&library=&project_id=` | the choices per element (recommended first; the library's file first; the project's own files too) and the cutoffs of the recommended set |
| `POST /api/dft/protocol` `{recipe or template, protocol, library}` | the recipe with a protocol and library applied, and notes |
| `GET /api/dft/projects/{id}/pseudos` | the project's own UPF files: what each is, or why it cannot be used |
| `POST /api/dft/check` `{recipe}` or `{template}`, optional `project_id` (its own UPF files) | issues against this user's plan and the library, size estimate, files SKFitter gets, the three inputs, the recipe as YAML |
| `POST /api/dft/parse` `{text}` | a recipe file's text (YAML / JSON) as a recipe |
| `POST /api/dft/import` `{scf, bands}` | a recipe from pw.x inputs made with other tools |
| `GET /api/dft/queue` | jobs running and waiting, positions of this user's jobs |
| `POST /api/jobs` `{kind: "dft.qe", project_id, params: {template or recipe, seed}}` (a DFT project) | run it (the server finds the project's own UPF files the recipe names: `params.pseudo_files`) |
| `POST /api/jobs` `{kind: "dft.qe", project_id, params: {recipe, seed, from_run: <job id>}}` | the bands, projections and DOS from an earlier run's SCF: no relaxation and no SCF; that run's kept charge density and SCF output (`<seed>_qe_density.zip`, `<seed>_qe_scf.out`, kept by a finished run and by a failed one whose SCF had finished) are used. The recipe's SCF must be the same (structure, species, cutoffs, spin, U, occupations, extra.system); only bands, DOS and projections settings (e.g. `bands.diagonalization`, the path, nbnd) may differ. The result's `scf_from` names the run (and `mode: reuse`). |
| `POST /api/jobs` `{kind: "dft.qe", project_id, params: {recipe, seed, from_run: <job id>, scf: "continue"}}` | that run's SCF again, from its kept charge density (`startingpot = 'file'`; P2), then the bands etc.; conv_thr / electrons, nbnd, the SCF k-mesh and tstress / tprnfor may differ, the rest as above plus `extra.control` (but tstress / tprnfor / disk_io) must match; no relaxation. The run keeps its own density. `scf` is `reuse` (the default: no SCF) or `continue`, and only with `from_run`. The result's `scf_from` has `mode: continue` (and `converged: false` when it finished an unconverged SCF; no warning then). |
| `POST /api/dft/structure/read` `{text, filename, cell, scale, vacuum, source, protocol, library}` | a structure file as a complete recipe, and what was found (`info`) |
| `POST /api/dft/structure/view` `{recipe}` or `{template}` | the 3D view of a recipe's cell (lattice, space group, sites, shells, bonds) |
| `GET /api/dft/databases?project_id=` | the structure databases this user can search for this project (the Materials Project only with a key), and whether the project has its own key |
| `POST /api/dft/databases/search` `{database, provider, project_id, kind, value, only}` | rows of a search (`kind`: formula, elements, id, text) |
| `POST /api/dft/databases/fetch` `{database, provider, project_id, id}` | one entry as a structure file `{filename, text, source}` (then `structure/read` with `source: label`) |
| `PUT` / `DELETE /api/dft/projects/{id}/mp_key` `{key}` | a user's own Materials Project key for one DFT project |
| `GET /api/admin/services`, `PUT` / `DELETE /api/admin/services/materials_project`, `POST .../test` | the site's Materials Project key and what is offered (admins) |
| `POST /api/dft/edit/moments` `{recipe, moments}` | the recipe with a starting magnetisation per atom (species split by moment) |
| `POST /api/dft/edit/orders` `{recipe, elements, magnitude}` | the ferromagnetic and the distinct antiferromagnetic orders |
| `POST /api/dft/edit/supercell` `{recipe, matrix}` | the recipe for a supercell (atoms, path, k-mesh) |
| `POST /api/dft/edit/hubbard` `{recipe}` | per d / f species: its DFT+U shell, U and a suggested U |
| `POST /api/dft/edit/kpoints` `{recipe}` | the cell's special points, the standard path, the reciprocal vectors |
| `GET /api/dft/runs` | the finished runs of the user's DFT projects |
| `GET /api/dft/projects/{id}/runs` | a DFT project's QE runs, newest first: status, main settings, gap, times, DOS?, provenance and zip file ids |
| `GET /api/dft/runs/{job_id}/dos` | a run's density of states (energies, total, per element and orbital, spin) |
| `GET /api/dft/runs/{job_id}/spin_texture?emin&emax` | a run's spin texture (`qe_spin_texture.json`, see QE_RECIPES `spin_texture`): only the bands within [emin, emax] eV of the Fermi energy somewhere on the path (a display window; `band_index` keeps the pw.x numbers, `bands_total` says how many there are); 404 for a run without it |
| `POST /api/feedback` `{product, kind, rating, message, context}`; `GET /api/feedback/mine` | "Send feedback" (20 a day per user); `GET /api/admin/feedback?status=&product=`, `PATCH /api/admin/feedback/{id}` `{status, note}` for admins |
| `POST /api/dft/compare` `{job_ids: [2-3], emin, emax}` | the runs' bands (E - E_F, one x axis, the path's labels) and their settings, one row each with `differs` |
| `POST /api/dft/runs/{job_id}/to_skfitter` | "Use in SKFitter": a new SKFitter project with copies of the run's files |
| `POST /api/skfitter/import_dft` `{project_id, job_id}` | "Import from a DFT project": copies into an SKFitter project |

Tests: `server/tests/test_dft_web.py` (stand-in pw.x / projwfc.x), `server/tests/test_dft_databases.py` (stand-in
databases), `server/tests/test_dft_protocols.py` and `tests/test_qe_libraries.py` (libraries installed from
stand-in archives with the real layouts, protocols, a user's own files in checks and a run),
`server/tests/test_dft_edit.py` and `tests/test_qe_edit.py` (moments, orders, supercells, DFT+U, k-points),
`server/tests/test_dft_results.py` and `tests/test_qe_results.py` (DOS, provenance, runs, compare, hours,
magnetisation), `server/tests/test_dft_pilot.py` (the G-6 pilot script, docs/DFT_PILOT.md), `server/tests/test_feedback.py`;
the web
page:
`web/src/lib/qe.test.ts`, `web/src/pages/dft/QeCalculation.test.tsx`, `web/src/pages/dft/DftModule.test.tsx`, `web/src/pages/dft/DatabaseSearch.test.tsx`, `web/src/pages/dft/RunResults.test.tsx`, and the browser tests
`web/e2e/dft-qe.cjs`, `web/e2e/dft-databases.cjs` (stand-in databases: `tests/fake_structure_dbs.py`) and
`web/e2e/dft-protocols.cjs`, `web/e2e/dft-physics.cjs`, `web/e2e/dft-results.cjs`
(a running stack with a QE worker; stand-in programs: `PRAYOGA_QE_BIN_DIR` with wrappers of `tests/fake_qe.py` and
`FAKE_QE_DATA=examples/skfitter/hbn-valley`). GitHub workflow `qe.yml` builds the QE worker image and runs the quick
recipe inside it.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
