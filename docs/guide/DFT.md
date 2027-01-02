# DFT: Quantum ESPRESSO on the server - bands, relaxation and phonons

The **DFT** module runs [Quantum ESPRESSO](https://www.quantum-espresso.org) (pw.x, projwfc.x, bands.x, dos; ph.x,
q2r.x and matdyn.x for phonons, with phonopy for finite displacements) on the server from a **recipe**: the crystal,
the pseudopotentials, the cutoffs and k-points, spin and the band path, and optionally a relaxation and phonons. No
input files to write: the page builds the recipe, checks it, estimates the cost, runs it and shows the bands, the
density of states, the relaxed structure, the phonons and more. A finished run carries on into **Tight Binding** (a Slater-Koster fit) or **Wannier functions**.

Running Quantum ESPRESSO is in the **Advanced** plan, with a number of **QE hours** a month (shown under the Run
button: used and left this month, UTC). The **illustrative projects** (*DFT → Illustrative projects*) open with their
run finished - no QE hours needed to look at them - and can be copied with a change (**Try this**).

The walk-through uses the illustrative project **Si - an indirect gap**: bulk silicon with the *balanced* protocol,
a 38 s run on 4 processes.

## 1 The recipe

**Where the recipe comes from:**

| Source | What |
| --- | --- |
| Ready-made | a recipe from the library (silicon, monolayer hBN, MoS₂, iron, ...): look at it, change it, run it |
| Structure file | a CIF, POSCAR or Quantum ESPRESSO input of your own; a vacuum for a layer; the spin to start from |
| Database | search the **COD** (experimental structures), an **OPTIMADE** provider, or the **Materials Project** (with a key: the site's, or your own for one project) by formula, elements or ID, then **Use** an entry |
| Recipe file | a `prayoga-qe-recipe` (YAML or JSON) - e.g. downloaded from another run |
| pw.x inputs | an existing pw.x input (and its bands input): imported into a recipe |

The recipe's tabs:

- **Structure** - the cell in 3D (atoms by element, the cell, the space group); a supercell, a strain.
- **Magnetism** - starting moments per atom (or **Find the magnetic orders**: ferro- and antiferromagnetic orders of
  the cell to compare), and the spin: *none*, *collinear* or *soc* (spin-orbit coupling, non-collinear).
- **DFT+U** - Hubbard U on chosen orbitals (a suggested U per element), and an inter-site V between atom pairs for
  oxides with covalent metal-oxygen bonds (values from a paper or hp.x; write where they come from).
- **Relaxation** - relax the atoms (pw.x `relax`) or the atoms and the cell (`vc-relax`) before the SCF: the force and
  energy thresholds, the number of steps, atoms held fixed, and for the cell what may change (`cell_dofree`: *all*,
  *ibrav*, *2Dxy* for layers and slabs, ...), the target pressure, its tolerance and `cell_factor`; switches for the
  SCF's forces (`tprnfor`) and stress (`tstress`). Two presets fill the thresholds: *Standard* (forces below 1e-3
  Ry/bohr, energy 1e-4 Ry, the pressure within 0.5 kbar) and *Phonon-grade* (1e-5 Ry/bohr, 1e-6 Ry, SCF conv_thr
  1e-12 Ry, 0.1 kbar) - phonons need the structure at its minimum.
- **Band path** - the k-path (the crystal's standard path by default) and its points; the number of bands.
- **Phonons** (Advanced plan) - phonons after the SCF, by density-functional perturbation theory (ph.x) or by finite
  displacements (phonopy): see [4 Phonons](#4-phonons).
- **Inputs** - cutoffs, the SCF k-mesh (from a spacing), occupations and smearing, convergence, the **density of
  states** (an extra run on a dense mesh) and the **spin texture** (bands.x: ⟨σ⟩ of every state along the path).
- **Recipe (YAML)** - the recipe as text: edit it there, or download it.

**Defects** and **Surfaces** build cells from the recipe: a vacancy, a substitution or an interstitial in a supercell
(with its charge and the atoms that may move), or a slab of a crystal face (Miller indices, layers, vacuum, which
layers move, a dipole correction, adsorbates), with the reference calculations they need.

## 2 Pseudopotentials and checks

Choose a **protocol** - *fast*, *balanced* (the default) or *precise* - which sets the pseudopotential library (SSSP
efficiency or precision; PseudoDojo for spin-orbit), the cutoffs the library tested and the k-point spacing. Every
species needs a file (★ = the library's recommendation); a project can upload its own UPF files.

The **Checks** run by themselves after each change ("checking…", then the time they last ran) and list errors (the
run would fail - fix them first), warnings (it runs; look again) and **notes on this recipe** grouped by section, each
with the field it is about, and the run's size: atoms, electrons, bands, k-points, where it will run (the small or the
main queue of the Quantum ESPRESSO workers, and on how many processes), an estimated time there and memory against
the server and your plan - with phonons, their q-points, perturbations and ph.x's time too. For silicon: Si.pbe-n-rrkjus_psl.1.0.0.UPF, cutoffs 30 / 240 Ry, an 11 × 11 × 11 SCF mesh, 12
bands along the path.

## 3 Run and results

**Run Quantum ESPRESSO**: the job waits in the queue (Quantum ESPRESSO runs one job at a time per worker; short runs
may go to a second, smaller worker), then shows each step's progress. **Queue** (1.0.1, where the server has a small
worker and your plan allows it, `dft.queue_choice`): Automatic (the default: the small queue for a short run), Main or
Small, with each queue's running and waiting jobs next to it. Small is refused when the run needs more memory than the
small queue has, and says so. The run card says which queue the run used and whether you chose it. The Check's
line gives the run time, "calibrated on N runs here" once this server has finished a few of its own runs on that
queue, and the k-point pools of each step (pw.x `-nk`: k-points shared out among the processes). The results:

| Tab | Shows |
| --- | --- |
| Band structure | the bands along the path, coloured by orbital family, element or one orbital; spin up and down for a magnet; the gap (direct or not) |
| Density of states | total, per element and per orbital (spin down below zero) |
| Spin texture | ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ of each state along the path (when asked for) |
| Phonons | the dispersion along the path and the phonon DOS (cm⁻¹, THz or meV); the frequencies at Γ with the acoustic sum rule (ph.x's own on request; finite displacements: without the LO-TO term on request), ε∞ and the Born charges; a warning for imaginary modes away from Γ; for finite displacements the supercell, the displaced supercells and where the LO-TO term came from ([4 Phonons](#4-phonons)) |
| Relaxation | steps, energy change, the largest move and, for a cell relaxation, the cell before and after; **Continue from the relaxed structure** (a new recipe with it, no relaxation), **Relax again from here** (the same settings - a cell relaxation is often repeated until the cell stops changing), **Download the relaxed recipe** (JSON: the relaxed structure with the run's own relaxation settings - mode, thresholds, the cell block, atoms held fixed, forces / stress - the same recipe *Relax again from here* loads; *From a recipe file* reads it) |
| Defects, surfaces | defect levels and formation energies against the chemical potentials; work function and surface or adsorption energies |
| Lattice structure | the cell that was run |

The summary gives the gap, the Fermi energy, moments, the time and processes, and any warnings from Quantum
ESPRESSO. For silicon: **0.575 eV, indirect** - the valence band top at Γ, the conduction band bottom about 85 % of
the way to X. (PBE gives about half the measured 1.17 eV: the band-gap problem of semi-local functionals, not an
error of the run.)

**An SCF that will not reach conv_thr.** Some SCFs fall fast and then sit on a noise floor above conv_thr - spin-orbit
runs of magnetic metals, for instance (below 1e-6 Ry by iteration ~20, then between 1e-8 and 1e-6 Ry for 280
iterations, 4-10 hours each). The recipe's `convergence` field (recipe formats: "The
convergence ladder") lists looser levels to accept, e.g. `{accept: [1e-8, 1e-7, 1e-6]}`: when the SCF stops improving
(by default: not 10 x better in 40 iterations) the run stops pw.x and accepts the tightest level the median accuracy
over those 40 iterations meets. The run succeeds with a warning, the card says **SCF accepted at 1.00e-6 Ry (target
1.00e-9 Ry)**
and gives the energy as **mean ± std over the tail** with its **spread** - the run's energy uncertainty. Use the tail
mean, not the last energy, for energy differences, and compare the std with the difference you need. A run that meets
no level fails as before and keeps its density: **Continue** its SCF with other settings (a smaller mixing_beta, more
smearing).

**The SCF tab** of the recipe holds the SCF's settings: conv_thr; the mixing (mixing_beta - lower, 0.1-0.2, for
magnets and spin-orbit runs -, mixing_mode - local-TF for slabs, interfaces and junctions -, mixing_ndim); the
diagonalisation (david, cg, ppcg); and the convergence ladder (off by default: an accepted run stops above conv_thr).
Presets fill them in: **Default** (pw.x's own), **Magnetic / spin-orbit** (beta 0.1, ndim 12, the ladder at 1e-8 /
1e-7 / 1e-6 Ry) and **Slab / interface** (local-TF, beta 0.2). The tab and the YAML tab edit the same recipe. After
**From this SCF**, changes there (or settings-only edits in the YAML tab) keep the run linked; a recipe whose
structure, pseudopotentials, cutoffs, spin, U or occupations no longer match that run says so - "this recipe no longer
matches run …; continuing is off" - and then runs with its own SCF.

**Download data (.zip)** holds every file the run made - the inputs, outputs, recipe, the bands and projections, the
DOS, the charge density, the phonons with ph.x's matrices and force constants and matdyn.x's `<seed>.freq` /
`.freq.gp`, SKFitter's read of the bands (`_dft_cache.npz`) - and the **provenance** record (programs, versions, the files with their checksums, what to cite);
**Files of this run** on the run card lists each with its own download; **Download figures (.zip)** the plots as PNG
and SVG with a footer naming the run. The run card's time lists every step. A project's download (all its files) gives
older files of the same name an id prefix, and then adds `index.csv`: each file with the run that made it, the run's
date and status, and whether it is the newest of its name.

## 4 Phonons

Phonons are in the **Advanced** plan (plan limits *DFT: phonons*; for finite displacements also the largest
supercell, 128 atoms, and the most displaced supercells, 24, by default). The **Phonons** tab of the recipe switches
them on; the **Method** switch chooses how.

**The order of a phonon run.** Phonons need the structure at its minimum and a tightly converged SCF:

1. **Relax** with the *Phonon-grade* preset (Relaxation tab: forces below 1e-5 Ry/bohr, energy 1e-6 Ry, SCF conv_thr
   1e-12 Ry, the pressure within 0.1 kbar) - or keep an experimental cell on purpose (the silicon and MgO examples do:
   PBE's own lattice differs by about 1 %, which moves the frequencies by a few per cent).
2. **Continue from the relaxed structure** (Relaxation result), or **Continue this SCF** on a finished run with
   conv_thr 1e-12 Ry (*Runs of this project*, below) - the Check warns when conv_thr is looser than 1e-12 Ry (or 100 ×
   tr2_ph) or the relaxation's forces than 1e-4 Ry/bohr.
3. **Phonons** on that recipe. With DFPT the relaxation may be in the same recipe; with finite displacements it may
   not (relax first, then continue from the relaxed structure).

**By DFPT (ph.x).** After the SCF, ph.x on a q-mesh, then q2r.x (the force constants) and matdyn.x (the dispersion
along the band path, the phonon DOS):

- the q-mesh, or a spacing (0.5 Å⁻¹ by default); ph.x's threshold `tr2_ph` (1e-14; 1e-16 for polar crystals and soft
  modes); the acoustic sum rule (*crystal* by default); ε∞ and the Born charges (*auto*: insulators with fixed
  occupations); the phonon DOS (on by default);
- the Check shows the q-points after symmetry, the perturbations and ph.x's time; a magnet with a large moment (2 μB
  per magnetic atom or more, from an earlier run of the same structure) counts × 1.75;
- **parts**: a q-mesh too long for one job runs as parts of whole q-points, one job after another, each with its own
  SCF; the last part gathers the earlier parts' matrices. The Check lists the parts.
- ph.x cannot do hybrids and meta-GGA, Tkatchenko-Scheffler, DFT+U with a projector other than *atomic* or with V
  (U+V), DFT+U or PAW with non-collinear magnetism, ε∞ and Born charges for metals: the Check refuses them with the
  reason. Use finite displacements for those.

**By finite displacements (phonopy).** phonopy moves each atom that symmetry needs by the displacement (0.01 Å) in a
supercell; each displaced supercell is an SCF with forces (the SCF k-mesh reduced to keep the same k-points per
reciprocal length, conv_thr scaled with the atoms), and phonopy builds the force constants from the forces. Also a
check on DFPT. In the recipe this is the `phonons` block with `method: finite_displacement` ([RECIPES.md](RECIPES.md#quantum-espresso-recipe-prayoga-qe-recipe-version-1)).

- **The supercell.** *auto* takes the smallest one (the cell or its conventional cell repeated) whose atoms are at least
  10 Å from their periodic images, or one up to 25 % larger with more of the band path's labelled points on its
  q-grid: phonopy computes the frequencies there and interpolates them elsewhere. Or n1 × n2 × n3 of the cell, or a
  matrix in the YAML. For an antiferromagnet the supercell is built on the crystal's own conventional cell when that
  keeps the magnetic order (NiO: 2 × 2 × 2 of the cubic cell, 64 atoms, 8.4 Å, instead of 2 × 2 × 2 of the 4-atom
  cell at 5.9 Å).
- **The Check** gives the supercell and its atoms, the distance to the nearest image, which labelled points are
  computed and which interpolated, the displaced supercells, a supercell's time and memory, the queue and the parts.
  The memory and time of a supercell SCF are estimated by pseudopotential type (ultrasoft, PAW, norm-conserving; a
  supercell with a Hubbard card takes about 5 × longer): over the small queue's memory the run goes to the main queue;
  over the QE worker's memory it is refused, and the message offers the smallest supercell with the labelled points it
  would interpolate.
- **Parts**: the displaced supercells run as parts of whole supercells, one job after another, when they do not fit
  in one job; then the cell's own run (bands, DOS, the LO-TO term). Each supercell SCF runs in k-point pools (pw.x
  `-nk`), named in the job's messages.
- **The LO-TO term** (ε∞ and the Born charges): *auto* runs ph.x at Γ for an insulator (fixed occupations) whose Γ
  point ph.x can do; *off*; or given values in the YAML (`nac`). An insulator run with smearing only to help its SCF
  (an antiferromagnet with U+V, say) is not taken for a metal once an earlier SCF of the same structure in the project
  shows a gap: the Check then says the LO-TO term is missing because of the method (ph.x's electric field needs fixed
  occupations, and ph.x has no Hubbard V) and that published ε∞ and Born charges can be given instead.
- **When a supercell's SCF fails** under Davidson, it is run again once with the slower `cg`, keeping the first
  attempt's output (`*.1` in `disp_NNN/` of the failed run's zip) - but not when the SCF had converged (the failure
  came after it) or when `cg` (about 4 × the time) would not finish in the time the job has left: then the run fails
  with the first error.

**Results** - the **Phonons** tab: the dispersion with the DOS beside it (cm⁻¹, THz or meV); the frequencies at Γ with
the acoustic sum rule (*ph.x's own* shows them without; finite displacements: also without the LO-TO term), ε∞ and the
Born charges with the charge-neutrality sum rule; a warning for modes below −10 cm⁻¹ away from Γ; for finite
displacements the supercell, the displaced supercells and where the LO-TO term came from. The run's **Download data**
holds `qe_phonons.json` and ph.x's matrices and force constants (`qe_ph_dyn.zip`) with matdyn.x's files.

**Pitfalls**

- **Supercell commensurability** (finite displacements): only the q-points on the supercell's grid are computed;
  the rest is interpolated. Silicon: 2 × 2 × 2 of the cubic cell (64 atoms) has X and L on its grid; 3 × 3 × 3 of the
  primitive cell (54 atoms) has neither and gave the TA mode at X 12 % low. Read the Check's list of computed and
  interpolated points; *auto* prefers a supercell with more of them.
- **Acoustic sum rule at Γ**: without it the three acoustic modes at Γ are not exactly zero (a few to tens of cm⁻¹,
  from the finite grids). Keep *crystal*; *ph.x's own* in the result shows the raw values. Small imaginary acoustic
  modes next to Γ usually mean noisy forces or a loose SCF: a tighter conv_thr, a denser k-mesh or (finite
  displacements) a larger displacement.
- **No LO-TO term** for a metal (bcc Fe), or with *auto* for a layer (hBN, MoS₂): phonopy's term is the bulk one,
  while in a 2D crystal LO and TO meet at Γ and split only linearly with |q|; give `nac` to apply it anyway.
- **natx**: Quantum ESPRESSO sizes its Hubbard card for at most `natx` atoms. The QE worker is built with 256 (QE's own
  is 50); a DFT+U or U+V supercell above the build's natx is refused by the Check, which names the largest supercell
  allowed.
- **Polar crystals** (MgO): tr2_ph 1e-16, and the LO-TO term - without it LO = TO at Γ.

## Runs of a project

**Runs of this project** lists every run with its main settings and result:

- tick two or more → **Compare**: the bands overlaid and the settings that differ;
- **Show** brings a run back; **Duplicate** starts a new recipe from it; **Provenance** downloads its record;
- a run whose SCF is kept (its charge density, for `dft.density_retention_days`; also a failed run whose SCF had
  finished): **From this SCF** - new bands, DOS or projections from its density, no SCF again; **Continue this SCF** -
  the SCF runs again from its density (pw.x `startingpot = 'file'`) with a tighter conv_thr (e.g. 1e-12 Ry before
  phonons), another SCF k-mesh, more bands or the forces / stress switches, or to finish an SCF that stopped
  unconverged; the structure, pseudopotentials, cutoffs, spin, U and occupations stay. Both load the run's relaxed
  structure (its cell too) without the relaxation; in the Relaxation tab such a run relaxes nothing - its presets
  set only the SCF's conv_thr, with the forces / stress switches. The form says which of the two it does and switches
  between them. A run without a kept SCF shows both buttons greyed with the reason (an illustrative project's run, a
  run that used another run's SCF, a density that has expired, an SCF that did not finish);
- **Use in SKFitter** makes a Tight Binding project that fits a Slater-Koster model to this run's bands; a Wannier
  project starts from a DFT run in the same way (*Wannier functions → New project*, choose the run).

## Illustrative projects

Each opens with its finished run and a short guide (what it shows, the choices, the lessons from the pilot):

| Project | Shows |
| --- | --- |
| Si, MgO, bcc Fe - phonons | silicon by DFPT (Γ 514 cm⁻¹ against 518, X and L against neutron scattering, Nilsson & Nelin 1972; ε∞ by regression: PBE gives 14.0 against 11.9) and by finite displacements (the same within 2 cm⁻¹); MgO by DFPT and by finite displacements with the LO-TO term from ph.x at Γ (TO 396 against He et al. 2014; LO at q = (0.1, 0.1, 0.1) 2π/a and at X against Sangster et al. 1970's 724.8 and 554.0; ε∞ 3.1 against 2.96; Z*(Mg) 1.96 derived); bcc Fe, a magnetic metal by DFPT (H and the upper N branches against neutron scattering, Minkiewicz et al. 1967; the lowest N branch and P - hard for semilocal functionals - as reference values, checked by regression) |
| Si, diamond (C), MgO, ZnO, GaAs | gaps against the reference and experiment: indirect / direct, the lattice, the d-band problem, a failing diagonalisation |
| Cu, Fe, Fe with spin-orbit, Pt with spin-orbit | metals, a ferromagnet (2.25 μB per atom), the spinor bands behind the anomalous and spin Hall effects |
| NiO with DFT+U, NiO with DFT+U+V | an antiferromagnetic Mott-type insulator; three Hubbard recipes against the measured gap |
| MoS₂ and the TMD family; Bi₂Se₃ | layers with vacuum, spin-orbit splittings and valleys, stacking and spin texture; a topological insulator |
| Vacancies (Al, Si, MoS₂, the TMDs), NV⁻ in diamond | defect cells, formation energies and levels against experiment |
| Al(111), Cu(111), O and CO on Pt(111) | slabs: work functions, surface energies, adsorption sites |

The recipe format, field by field: [RECIPES.md](RECIPES.md#quantum-espresso-recipe-prayoga-qe-recipe-version-1).
Technical reference: [docs/QE_RECIPES.md](../QE_RECIPES.md) and [docs/QE_SERVER.md](../QE_SERVER.md).

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
