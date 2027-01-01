# Quantum ESPRESSO recipes (format version 1)

A recipe is a small YAML or JSON file that describes a material and how to calculate it. From it,
`prayoga_dft.qe.render_inputs()` writes the three Quantum ESPRESSO inputs:

| Input | Program | Gives SKFitter |
| --- | --- | --- |
| `scf.in` | `pw.x` (self-consistent run) | `qe_scf.out` (Fermi energy) |
| `qe_bands.in` | `pw.x` (bands along the k-path) | `qe_bands.xml` (bands, k-path) and `qe_bands.in` itself (path labels) |
| `projwfc.in` | `projwfc.x` | `qe_projwfc_up` (+ `qe_projwfc_down` with collinear spins): orbital weights |

These are the same files the scripts in `tools/qe_2d` and `tools/qe_f_material` make, and what SKFitter's
DFT data step reads under "Quantum ESPRESSO". The scripts' cases are ready-made recipes in
`dft/prayoga_dft/qe_recipes/` (`graphene_soc`, `hbn`, `graphene_hbn`, `ce`, `ceo2`).

A recipe holds **no file or folder names** except the pseudopotential file names, which must be plain
names in the server's pseudopotential library. `prefix`, `outdir`, `pseudo_dir`, `max_seconds` and the
calculation types are set by whoever runs the inputs. No shell commands, ever.

## Example

```yaml
format: prayoga-qe-recipe
version: 1
name: Monolayer hBN
description: Hexagonal boron nitride, 20 A of vacuum.
structure:
  lattice: {ibrav: 4, a: 2.504, c: 20.0}        # Angstrom
  positions: crystal
  atoms:
    - [B, 0.333333333333, 0.666666666667, 0.0]
    - [N, 0.666666666667, 0.333333333333, 0.0]
species:
  B: {mass: 10.811, pseudo: B.pbe-n-kjpaw_psl.1.0.0.UPF}
  N: {mass: 14.007, pseudo: N.pbe-n-kjpaw_psl.1.0.0.UPF}
spin: none
cutoffs: {ecutwfc: 60, ecutrho: 480}            # Ry
occupations: {kind: fixed}
electrons: {conv_thr: 1.0e-10, mixing_beta: 0.3, diago_full_acc: true}
scf: {kmesh: [24, 24, 1], nbnd: 8}
bands:
  nbnd: 12
  conv_thr: 1.0e-13
  path:
    units: crystal_b
    points:
      - [0.0, 0.0, 0.0, 40, G]
      - [0.333333333333, 0.333333333333, 0.0, 24, K]
      - [0.5, 0.0, 0.0, 24, M]
      - [0.666666666667, -0.333333333333, 0.0, 40, "K'"]
      - [0.0, 0.0, 0.0, 1, G]
projwfc: {deltae: 0.05, lsym: false}
```

## Fields

| Field | Meaning | Default |
| --- | --- | --- |
| `format`, `version` | `prayoga-qe-recipe`, `1` | required values |
| `name`, `description` | shown to the user | |
| `protocol` | `{name: fast, balanced or precise, library: <a library's name>}`: how the recipe was made (informative; set by `apply_protocol`) | none |
| `structure.lattice` | `ibrav` (Quantum ESPRESSO's Bravais lattice index) with either `a`, `b`, `c` (Angstrom) and `cosab`, `cosac`, `cosbc`, or `celldm: {1: a in bohr, 2: b/a, 3: c/a, 4-6: cosines}`, exactly as in pw.x; or `ibrav: 0` with `vectors` (three rows, Angstrom). The Check warns (`lattice.nearly_ibrav`) when the vectors are within 0.1 % / 0.05 deg of a cubic, hexagonal, tetragonal or orthorhombic lattice but not on it (to 1e-8 / 1e-6 deg), and names the ibrav and parameters to use (`prayoga_dft.qe.nearly_bravais`) | required |
| `structure.positions` | `crystal`, `alat`, `angstrom` or `bohr` | `crystal` |
| `structure.atoms` | list of `[species, x, y, z]` | required |
| `species` | `{label: {pseudo, mass, starting_magnetization, angle1, angle2, starting_charge}}`; a label is an element symbol plus an optional one-character tag (`Fe1`, `Mn_`) | mass from the periodic table |
| `spin` | `none`, `collinear` (nspin 2), `noncollinear`, `soc` (noncollinear + spin-orbit) | `none` |
| `hubbard` | `{projector: ortho-atomic, u: {Ce-4f: 4.5}, v: [{pair: [Ni-3d, O-2p], shell: 1, value: 3.15}], source: ...}` (eV; pw.x 7.1+ HUBBARD card; V lines written from the structure, see "DFT+U+V") | none |
| `cutoffs` | `ecutwfc`, `ecutrho` (Ry) | ecutrho: pw.x's 4 x ecutwfc |
| `occupations` | `{kind: smearing, smearing: mv, degauss: 0.01}` or `{kind: fixed}` | smearing, mv, 0.01 Ry |
| `electrons` | `conv_thr`, `mixing_beta`, `diago_full_acc` (both runs) | 1e-9, 0.3, false |
| `scf` | `kmesh` [n1, n2, n3], `kshift`, `nbnd`, `conv_thr`, `diago_full_acc` (override for the SCF run); `kspacing` (1/Angstrom) chooses the mesh when `kmesh` is left out | mesh from kspacing 0.2, 1 along vacuum |
| `bands` | `nbnd` (or `auto`), `conv_thr`, `diago_full_acc`, `diagonalization` (`david`, `cg`, `ppcg`, `paro`, `rmm-davidson`: the bands and DOS runs only, the SCF keeps its own; a bands run that fails under Davidson is tried again once with `cg` by the server), `path: {units: crystal_b or tpiba_b, points: [[kx, ky, kz, n, label], ...]}` (n = points to the next node) | nbnd auto: the atomic-orbital bands + 4, at least 20 % empty |
| `projwfc` | `deltae`, `lsym` | 0.05, false |
| `dos` | a density of states: `{kspacing (1/Angstrom) or kmesh [n1, n2, n3], degauss (Ry, Gaussian broadening), deltae (eV)}`, or `true` for the defaults. Adds `dos_nscf.in` (pw.x nscf on the uniform mesh, the bands' nbnd) and `dos_projwfc.in` (projwfc.x, `filpdos = qe_dos`, symmetrised) after the projections; the mesh counts against `max_kpoints_scf` and the run-time estimate. When projwfc.x fails on that mesh (e.g. "d_matrix: D_S not orthogonal", 23 Dec 2026) or writes no DOS, the run keeps the SCF, bands and band projections and succeeds with a warning and no DOS (`prayoga_dft.qe_run.dos_failed_warning`) | none (no DOS); kspacing 0.1, degauss 0.01, deltae 0.02 |
| `spin_texture` | the spin texture: `true` or `{pair_tol_meV, map}` (spin `soc` or `noncollinear` only). `map: {centre: [k1, k2, k3], extent: 0.4, n: 41}` makes a constant-energy spin map instead of the path: an n x n square grid (n odd, 5 - 101) in the Cartesian kx-ky plane through `centre` (crystal coordinates; A of a hexagonal crystal is [0, 0, 0.5]), `extent` 1/Angstrom on a side (2 pi included, at most 3); the bands run computes exactly those points (bands.path is not needed), best started from a kept SCF (from_run). The texture then has layout `grid` (`grid`: n, extent_inv_A, centre_frac, centre_cart_inv_A, kx_inv_A, ky_inv_A; point j n + i is (kx_i, ky_j)) and keeps only the bands within 3 eV of E_F (`band_index`; bands.x's files keep them all). Adds `spin_bands.in`: bands.x with `lsigma(1:3) = .true.`, `lsym = .false.`, `filband = 'qe_spin'`, right after the pw.x bands run (before the DOS nscf, which overwrites the wavefunctions). bands.x writes `qe_spin` (energies) and `qe_spin.1`, `.2`, `.3`: <sigma_x>, <sigma_y>, <sigma_z> of every band and k-point, ten values per line in F9.3: the spin in units of hbar, s = sigma / 2 (a fully polarised state 0.5), to 0.001, the k-points Cartesian in 2 pi / alat. The run keeps `<seed>_qe_spin.1-3` and `<seed>_qe_spin_texture.json` (format `prayoga-qe-spin-texture`, version 2: sigma = 2 s, the Pauli expectation values (|sigma| <= 1, to 0.002; version 1 held s itself and is doubled when read), along the Cartesian axes of the input cell with the lattice and reciprocal vectors, k in crystal coordinates as in qe_bands.xml, all bands with their pw.x numbers, absolute energies in eV with the Fermi energy, the degenerate pairs). Pairs whose per-state spin is not defined: with inversion x time reversal (P*T, from the structure and starting moments) every band; at the time-reversal invariant k-points of a non-magnetic run every band (Kramers pairs); elsewhere neighbours within pair_tol_meV whose spins cancel (|s_n + s_m| < 0.2 |s_n|). A grey (paired) state is a state whose spin is not defined on its own, not one without spin: the pair's hidden spin needs the cross terms between the two states, which bands.x does not write. A failing bands.x is a warning; the run goes on | none; pair_tol_meV 5 |
| `relax` | relax the atoms first (pw.x `relax`, BFGS, the cell fixed): `{forc_conv_thr (Ry/bohr), etot_conv_thr (Ry), nstep, fixed: [atom numbers, 1-based], free_radius (Angstrom), center: [x, y, z] (crystal)}`, or `true` for the defaults. Adds `relax.in` (with `0 0 0` after the coordinates of the atoms held fixed: those in `fixed` and those farther than `free_radius` from `center`, nearest periodic image; `center` defaults to the defect's); the runner then writes the SCF, bands and DOS inputs again with the relaxed positions (see "Relaxation and defects"). `cell: {cell_dofree, press (kbar), press_conv_thr (kbar), cell_factor}` (or `true`) relaxes the cell too: pw.x `vc-relax` with `&IONS ion_dynamics = 'bfgs'` and `&CELL cell_dynamics = 'bfgs'`; `cell_dofree` is one of pw.x's (`all`, `ibrav`, `shape`, `volume`, `x`, `y`, `z`, `xy`, `xyz`, `2Dxy`, `2Dshape`, `epitaxial_ab`, ...). The SCF, bands and DOS then run on the final cell and positions; the relaxed recipe (`qe_relaxed.yaml`, the run's `relaxed_recipe`, which "From this SCF", "Continue from the relaxed structure" and Wannier runs use) has the final cell as `ibrav: 0` vectors (pw.x's own vectors, so a band path in crystal coordinates keeps its meaning) and the summary the cell before and after, the volume change and the final pressure. Checks: a warning when ecutwfc is below 1.3 x a pseudopotential's suggested value (Pulay stress: the cell comes out too small), when conv_thr is looser than about 1e-9 Ry per atom (stresses), and when `all` / `shape` / `volume` would shrink the vacuum of a layer or slab (use `2Dxy`) | none (no relaxation); 1e-3, 1e-4, 50 steps; cell: all, 0 kbar, 0.5 kbar, 2 |
| `starting_charge` | `auto` (default) or `off`. With `auto`, every input that starts from atomic charges (scf, relax, vc-relax; not an SCF with startingpot 'file', not nscf / bands) gets `starting_charge(i) = zp - zp^2 / Q` for each species whose UPF file's atomic density Q (the integral of PP_RHOATOM over PP_RAB, Simpson as pw.x) differs from its valence zp by more than 1e-3: pw.x then starts each species from its own valence instead of scaling the total (`prayoga_dft.qe.starting_charges`; the Check notes the species, `pseudo.starting_charge`, and files without PP_RHOATOM, `pseudo.no_rhoatom`). Some ultrasoft files hold about one electron less than their valence (Q = 13 for zp = 14: -1.0769); the pslibrary Fe / Mg / O PAW files hold their valence (none). A species' own `starting_charge` (a number, or `off`) overrides | `auto` |
| `convergence` | the SCF convergence ladder (1.0.x; `prayoga_dft.qe_ladder`): `{max_iterations (electron_maxstep, default 300), accept: [looser conv_thr levels, Ry], stall: {iterations, factor} (default 40, 10)}`. pw.x runs with `scf_must_converge = .false.`; the runner stops a stalled SCF through `<prefix>.EXIT`, accepts the tightest level the median estimated accuracy over the stalled window (`stall.iterations`; at max_iterations the last 50) meets, adds a warning naming both levels (3 significant digits) and `summary.scf_convergence` (target, accepted, median_Ry and median_iterations, iterations, stopped: converged / stall / max_iterations, energy mean and std over the tail - the stalled window or the last 50 iterations -, spread over the last 20; for an SCF pw.x converged by itself these three only over the iterations below the loosest accept level, and left out when there are fewer than 10); a soft exit's incomplete save is completed by a finishing pass (one iteration from the saved density, `qe_scf_finish.out`). No level met: the run fails as before and keeps its density. Refused with `relax`, `phonons` and `extra.electrons.electron_maxstep` | none |
| `defect` | what the defect builder made (informative, not read by pw.x): `{label, host, host_atoms, supercell, cells, image_distance_A, operations, center, atoms, vacancies, atoms_total, shells, spin, distortion, host_recipe}`; a host reference has `reference: true` | none |
| `surface` | what the surface builder made (informative, not read by pw.x; D-4): `{kind: slab, bulk, adsorbate or molecule, label, host, miller, termination, layers, layer_z_A, layer_atoms, top_layer, fixed_layers, area_A2, vacuum_A, slab_z, dipole: {emaxpos, eopreg} or null, bulk_cell, adsorbates, coverage_ML, host_recipe}`; a slab or a slab with adsorbates adds the run's pp.x step (the work function) | none |
| `extra` | expert keywords for `control`, `system`, `electrons`; only an allowed list (`prayoga_dft.qe.EXTRA_KEYS`: `input_dft`, `tot_charge`, `tot_magnetization`, `nosym`, `assume_isolated`, `vdw_corr`, dipole/field settings, a gate electrode (`gate`, `zgate`, `block`, `block_1`, `block_2`, `block_height`), mixing and diagonalisation options, `tqr` (real-space augmentation for big PAW / ultrasoft cells: QE_SERVER.md "Memory"), ...) | none |

Numbers may be written as `1.0e-10`, `1e-10` or Fortran's `1.0d-10`.

## Checks

`check_recipe(recipe, pseudos=..., limits=...)` returns a list of issues (`level`, `code`, `where`,
`message`), errors first. `render_inputs` refuses a recipe with errors.

- **Errors** (the run would fail or give SKFitter nothing): unknown fields; unsafe pseudopotential names;
  extra keywords outside the allowed list; missing lattice parameters, `celldm` mixed with `a, b, c`; atoms of
  unknown species, species without atoms, atoms on top of each other; ecutrho below 4 x ecutwfc; a k-path
  with fewer than two points or not `crystal_b` / `tpiba_b`; fixed occupations with collinear spins and no
  `tot_magnetization`; hybrid functionals (no bands run); plan limits (`max_atoms`, `max_species`,
  `max_ecutwfc`, `max_ecutrho`, `max_kpoints_scf`, `max_kpoints_bands`, `max_bands`). With the
  pseudopotential library: a file not in the library, a file of another element, spin-orbit with a
  scalar-relativistic file, a file without atomic wavefunctions (projwfc.x cannot project), nbnd not above
  the occupied bands.
- **Warnings** (runs, but look again): k-points along a vacuum direction, a coarse k-mesh, cutoffs below the
  file's suggestion or ecutrho below 8 x ecutwfc for PAW/ultrasoft, an f element without an f wavefunction,
  mixed functionals, few empty bands, collinear spins without a starting moment, large degauss or U, loose
  conv_thr, path points without labels, an odd electron count with fixed occupations.
- **Notes**: the chosen k-mesh and nbnd, vacuum found (2D layer), checks skipped without the library.

## Python

```python
import prayoga_dft.qe as Q

recipe = Q.load_template("hbn")                        # or Q.load_recipe("my.yaml")
issues = Q.check_recipe(recipe, pseudos=library, limits={"max_atoms": 20})
files = Q.render_inputs(recipe, prefix="job42", outdir="./tmp", pseudo_dir="/srv/pseudo", pseudos=library)
Q.expected_outputs(recipe)                             # the files SKFitter will get
Q.estimate_size(recipe, library)                       # plane waves, k-points, bands, memory, relative work

info = Q.read_upf_info("/srv/pseudo/B.pbe-n-kjpaw_psl.1.0.0.UPF")   # library entry of one file

recipe, issues = Q.recipe_from_pw_inputs(scf_text, bands_text)       # import inputs made by other tools
```

`recipe_from_pw_inputs` reads a pw.x SCF input made by any tool (Materials Cloud's input generator,
BURAI, PWgui, ASE, ...) and, if given, the bands input; settings a recipe cannot hold are listed as
warnings instead of being carried over.

## From a structure file (`prayoga_dft.qe_structure`)

A CIF, POSCAR / CONTCAR (VASP 5, with the element names) or XSF file becomes a complete recipe - the DFT module's
"Structure file" source:

```python
import prayoga_dft.qe_structure as QS
recipe, info = QS.recipe_from_structure(open("CeO2.cif").read(), "CeO2.cif", library=lib)          # standard primitive
recipe, info = QS.recipe_from_structure(text, "POSCAR", cell="as_given", vacuum=20.0, library=lib)  # a 2D layer as it is
```

- **Refused, with the reason**: no unit cell (XYZ), partial occupancies (a disordered structure), a POSCAR without the
  line of element names (pymatgen would otherwise make every atom hydrogen), atoms closer than 0.5 Å.
- **The cell**: `primitive` (the standard primitive cell, default: fewest atoms), `conventional` (the standard
  conventional cell) or `as_given` (the file's cell); `scale` scales the lattice; `vacuum` sets the cell length along
  the empty direction of a 2D layer (the layer centred). Symmetry tolerance 0.01 Å.
- **The band path**: the standard path of Setyawan & Curtarolo (Comput. Mater. Sci. 49, 299 (2010); pymatgen's
  `HighSymmKpath` on the standard primitive cell), carried over to the chosen cell by the rotation between the two
  lattices, so the labels stay Γ (`G`), X, M, K, L, ...; about 150 k-points shared out by the length of each segment;
  branches joined by a jump. For a 2D layer only the in-plane part (e.g. Γ-M-K-Γ). Tested: every special point has
  the same |k| in all three cells, for the ready-made recipes and the illustrative projects.
- **The rest**: the library's recommended pseudopotential per element and their cutoffs (50 / 400 Ry when the files
  suggest none), smearing (Marzari-Vanderbilt, 0.01 Ry; safe for metals), the SCF k-mesh from a spacing of
  0.2 Å⁻¹ (1 along vacuum), `nbnd: auto`. ``info`` says what was found: format, formula, space group, atoms in each
  cell, lattice, 2D vacuum, path labels, k-mesh, missing pseudopotentials, warnings (little vacuum, ...) and notes
  (elements that can be magnetic).

`structure_meta(recipe)` gives a recipe's cell in the form of SKFitter's structure view (the DFT module draws any
recipe's cell in 3D without a calculation).

## Magnetism, DFT+U and the band path (`prayoga_dft.qe_edit`)

The DFT module's **Magnetism**, **DFT+U** and **Band path** tabs change a recipe with these functions (the server's
`/api/dft/edit/*`):

- **Moments.** `set_site_moments(recipe, moments)`: a starting magnetisation per atom (pw.x's `starting_magnetization`,
  a fraction of the valence charge, -1 ... 1; with non-collinear spins also `theta` / `phi` = `angle1` / `angle2`).
  pw.x sets these per species, so atoms of one element with different values become species of their own (`Fe1`,
  `Fe2`, ...; at most 9 per element) with the pseudopotential, mass and U of the species they came from; the spin is
  switched to collinear (or non-collinear, with angles) when it was off. All zero: one species per element again.
- **Magnetic orders.** `magnetic_orders(recipe, elements, magnitude)`: the ferromagnetic order, and the
  antiferromagnetic ones of the cell's magnetic atoms (up / down with no net moment; ferrimagnetic, closest to zero,
  for an odd count), each listed once - orders related by a symmetry of the crystal or by flipping every moment are
  the same - the most symmetric first, with the space group of the ordered crystal; up to 12 magnetic atoms. One
  magnetic atom in the cell: make a supercell first.
- **Supercell.** `supercell(recipe, [n1, n2, n3])` or a 3 x 3 integer matrix (the sqrt2 x sqrt2 cell: `[[1, 1, 0],
  [-1, 1, 0], [0, 0, 1]]`), at most 16 times the cell and 400 atoms: the lattice as vectors, the atoms (and so their
  species and moments) repeated, the band path the same k-points in the new cell's coordinates (the bands fold), the
  SCF k-mesh at the same spacing.
- **DFT+U.** `hubbard_suggestions(recipe)`: per species of a d or f element its shell (3d, 4d, 5d, 4f, 5f), the
  recipe's U and a U to start from - the Materials Project's values for oxides (Co 3.32, Cr 3.7, Fe 5.3, Mn 3.9,
  Mo 4.38, Ni 6.2, V 3.25, W 6.2 eV; Jain et al., PRB 84, 045115 (2011)) and 4.5 eV for Ce 4f as usual for ceria;
  starting points only. The recipe's `hubbard` section is written as pw.x's HUBBARD card (QE 7.1 or newer).
- **DFT+U+V.** `hubbard.v` holds rules (`prayoga_dft.hubbard_v`): a manifold pair and a shell (1 = nearest) or a
  cutoff in Angstrom, and V in eV. pw.x's `V <A-nl> <B-nl> i j value` lines are written from the structure each time
  the input is written: i an atom of the cell, j an atom of QE's 3x3x3 supercell numbered as QE 7.5 does
  (Modules/read_cards.f90, PW/src/intersite_V.f90: the cell's atoms, then one block of nat atoms per cell
  (nx, ny, nz) in -1..1, nx outer, the origin left out), both directions as hp.x writes them. Checked against pw.x's
  own neighbour table (NiO AFM-II: 24 pairs, Ni-O 2.0885 A, tests/fixtures/qe_hubbard_v) and after every run (a
  mismatch stops the run with the pairs named). Facts behind it (QE 7.5 source; pw.x 7.6 runs): the second manifold
  needs no U (a V pair makes it Hubbard-active); the projectors atomic, ortho-atomic and norm-atomic all run, but
  relax / vc-relax need atomic or ortho-atomic (QE has no Hubbard forces or stress for norm-atomic; the check refuses
  it); noncollinear and spin-orbit runs accept V. A rule whose pairs reach beyond the 3x3x3 supercell (sc_size = 1),
  or finds none, is refused with the nearest distance; a species split into magnetic sublattices with V on one label
  only gets a warning. The importer reads V lines back into rules (a whole shell, else a cutoff with a note).
  **When to use V:** for compounds whose bonds are strongly covalent between a localised shell and its ligands
  (transition-metal oxides such as NiO, MnO, the cuprates and nickelates; band insulators where U alone over-localises).
  On-site U alone localises and opens the gap; V between a metal d shell and the ligand p shell favours the hybridised
  states and partly undoes that, which is why U+V values come as a set (U and V computed together - hp.x, or a paper,
  with the files and projectors they were computed for; the recipe's `hubbard.source` says where they come from, and
  the DFT+U tab shows it). Values moved to other pseudopotentials or projectors are an approximation. The DFT+U tab of
  the page has the V table: the manifold pair, the shell or a cutoff, V, and the atom pairs the rule gives in this
  cell, live.
  **Moments of a DFT+U(+V) run.** The run summary keeps pw.x's sphere-integrated moments (`site_moments`, radius R)
  and, for every Hubbard atom, the moment on the Hubbard projectors (`hubbard_moments`: Tr[n(up)] - Tr[n(down)] of the
  last occupation matrices pw.x prints, "Atomic magnetic moment for atom"; with its definition and projector) - the one
  DFT+U(+V) papers quote. The run summary in the page shows both; the provenance record keeps them.
  **The NiO example** (`examples/dft/dft-nio-uv`): one AFM-II cell, dft-nio's settings, three Hubbard sections - U
  Ni 3d 6.2 eV (dft-nio); U Ni 3d 7.6 and O 2p 3.0 eV; and U Ni 3d 7.65, U O 2p 2.52, V Ni 3d - O 2p 3.15 eV, the
  PBE+U+V set of arXiv 2205.02972 (Table 1; extended ACBN0, PseudoDojo norm-conserving files; they report 3.79 eV,
  1.77 uB) - compared for the gap, the smallest direct gap, the Ni moment and the character of the band edges, against
  experiment (3.7-4.3 eV, 1.77-1.90 uB). On the stack (QE 7.5, GBRV / pslibrary files): 3.12 / 3.79 / 3.71 eV and Ni
  1.71 / 1.78 / 1.65 uB on the Hubbard projectors - the U+V gap within 0.1 eV of the paper's, its moment lower
  (other pseudopotentials: U and V belong to the files they were computed for). Made with
  `tools/dft_pilot/run_uv_examples.py` (in the API container, as a
  user; `--dry-run` first), `export_uv_examples.py` and `make_uv_examples.py`, as the other illustrative projects.
- **Band path.** `kpoint_choices(recipe)`: the cell's special points (labels and coordinates, in or out of the plane of
  a 2D layer), the standard path and the reciprocal vectors; the page's editor picks nodes from them, sets the points
  per segment or a jump, reorders, and shares a total number of points by segment length.

## Relaxation and defects (`prayoga_dft.qe_defects`, D-1)

**Relaxation** (field `relax`, any recipe). pw.x `relax` runs first, with the SCF's k-mesh and settings and the cell
kept as it is; the atoms move (BFGS) until every force is below `forc_conv_thr` (and the energy change below
`etot_conv_thr`), at most `nstep` steps. The runner then reads pw.x's last positions, writes `scf.in`, `qe_bands.in`
and `dos_nscf.in` again with them, and runs the usual steps. A relaxation that reaches `nstep` goes on from its last
positions with a warning. The run's summary (`relax`) holds the steps, the energies (eV), the last total force, the
atoms held fixed and each atom's displacement (Angstrom, nearest periodic image); `qe_relaxed.yaml` is the recipe
with the relaxed positions and without `relax` (the page's "Continue from the relaxed structure"). The checks note
how many atoms move, refuse a relaxation with every atom fixed, and warn about a loose force threshold or SCF
accuracy; the run-time estimate adds 5-20 BFGS steps (3 + one per 8 free atoms) of about 11 SCF iterations each (`estimate_size`:
`relax_steps`, `work_relax`).

**Defects.** The DFT module's **Defects** tab uses these functions (the server's `/api/dft/defects/sites` and
`/build`):

- `host_sites(recipe)`: the atoms by symmetry class (spglib; species labels count, so Fe1 and Fe2 differ) with the
  Wyckoff letter, how many in the cell and the nearest neighbours. One atom stands for its class.
- `interstitial_sites(recipe)`: the empty places - the holes (centres of the empty spheres of the Delaunay
  tetrahedra of the atoms that lie inside their tetrahedron: the local maxima of the distance to the nearest atom),
  the places half way between neighbouring holes (saddles, e.g. diamond's hexagonal site) and the bond centres -,
  each on its exact symmetric position, with its free radius, neighbours and kind (tetrahedral, octahedral,
  hexagonal, bond-centred, ...). A 2D layer: only within the layer's thickness.
- `supercell_options(recipe, min_distance=10, max_atoms=128)`: for each size (1, 2, ... host cells) every supercell
  (Hermite normal forms), the one whose shortest periodic repeat - the distance between the defect's images - is
  longest; the smallest that reaches `min_distance` is recommended (or, when none fits in `max_atoms`, the one with
  the images farthest apart). The options add a few larger ones, n x n x n of the cell and of the conventional cell
  (Si: the 48-atom cell at 10.2 Angstrom, 54 = 3 x 3 x 3, 64 = conventional 2 x 2 x 2). The vectors are
  LLL-reduced and right-handed; a 2D layer is repeated in the plane only.
- `make_defect(recipe, matrix, operations, library=, relax=)`: the supercell (`prayoga_dft.qe_edit.supercell`), then the
  operations: `vacancy` (an atom of a `site` class, or a given supercell `atom`, taken away), `substitution` (replaced
  by `element`), `antisite` (replaced by another element of the host) and `interstitial` (`element` added at
  `position`, fractional in the host cell, e.g. from `interstitial_sites`). The first operation takes the atom of its
  class nearest the middle of the supercell; each next one the nearest to the first, so several make a complex
  (N_Si + V_Si: the NV centre's shape). The cell is shifted to put the defect in its middle. New elements get the
  library's file (of the recipe's protocol library) and the cutoffs are raised to the new files' (protocol level);
  occupations become a narrow smearing in a semiconductor or insulator (mv, 0.002 Ry: a defect level may be partly
  filled, and must be able to split - spins, Jahn-Teller - and keep a charge on the defect; the D-3 pilot's 0.02 Ry
  left Si V_Si+ without its moment and V_Si without its distortion), a metallic host (all its elements metals; or
  `metal=`) keeps its own; the bands run gets the occupied
  bands and the lowest empty ones (at least 8, or 15 %; with a library, else `auto`), a threshold of 1e-9 Ry per
  electron (pw.x's bands run converges each eigenvalue to 0.1 conv_thr / nelec: about 1e-10 Ry; a fixed 1e-8 Ry was
  2e-12 Ry for 410 electrons, and MoS2 V_S's bands never converged) without diago_full_acc, and a band path of about 40 points (the supercell's bands fold); with `relax` the relaxation is
  added (its `center` the defect's). The recipe's name says the defect (`Si: V_Si (47 atoms)`) and its `defect` field
  what was made. A recipe that is already a defect supercell is refused: start from the host.

The Advanced plan runs up to 128 atoms (`dft.max_atoms`; an admin can raise it per user). Formation energies and
charged defects (D-3) follow.

**Neighbour shells, spins and symmetry breaking (D-2).** `make_defect` also records the defect's neighbour shells
(`defect.shells`: the atoms nearest its sites - its atoms and vacancies, periodic images counted - then the next ones;
distances grouped within 0.15 Angstrom) and the host's recipe (`defect.host_recipe`, for the host reference).
`spin=True` or `{on: shell | defect, start, moment}` makes the run collinear with a starting moment (`start`,
default 0.5) on the defect's own atoms and, with `on: shell` (the default; a vacancy has no atom of its own), its
nearest neighbours: those atoms get their own species (`N` -> `N1`, the same file; a Hubbard U is copied).
`moment` fixes the total moment (`extra.system.tot_magnetization`, Bohr magnetons: e.g. a triplet's 2); without it the
moment is free. `distort=True` or `{amplitude (Angstrom, default 0.1), seed}` moves the defect's atoms and nearest
neighbours by `amplitude` in random directions (the same seed, the same structure) so that the relaxation can find a
lower-symmetry (Jahn-Teller) structure; it needs `relax`.

**Host reference.** `make_host_reference(host, matrix, library=, like=defect_recipe)` is the perfect supercell with
the defect run's cutoffs, k-meshes, smearing, band path and protocol (its own number of bands), not relaxed, with
`defect: {label: "host", reference: true, ...}`; `host_reference_for(defect_recipe)` makes it from a defect recipe
alone (its `host_recipe` and `supercell`). Run it once per host and supercell.

## Defect levels (`prayoga_dft.qe_defect_states`, D-2)

After the projections of a run whose recipe has a `defect` field the runner writes `qe_defect_states.json`
(`defect_states(folder, recipe)`) and puts a short `defect_states` in the summary; a DOS run adds the DOS on the
defect's atoms and its first and second shells (`read_pdos(..., groups=)`: `groups` in `qe_dos.json`).

- `read_projwfc(path)`: projwfc.x's projections (`qe_projwfc_up` / `_down`, along the band path) read block by
  block: the weight of each band at each k-point on each atom, by angular momentum.
- The defect's region is its atoms and first shell (`defect_region`: from `defect.shells`, or worked out from the
  structure when the field is missing or empty - recipes written by scripts often carry `"shells": []`). A band's
  localisation is the share of its projected weight on the region, averaged over the path; a band is localised when
  that share is at least 0.25 and at least 3 times the region's share of the atoms. A vacancy (no atoms of its own:
  its region is its neighbour shell) is judged by enrichment instead (`localised_by: "enrichment"`): the share of the
  band's weight on the shell's element(s) that sits on the shell, divided by the shell's fraction of those atoms
  (`shell_fraction`; host bands about 1). Localised: at least 0.25 on the shell and an enrichment of at least 1.4
  (`defect_states(..., enrichment_min=)`); every band and level carries its `enrichment`. When the shells hold half
  of their element's atoms or more (dense vacancies) a note says that localisation is weak at that concentration.
  With dense vacancies the share rule (3 x the region's share of the atoms) misses vacancy bands that enrichment
  finds; the tests use synthetic fixtures of a toy rock-salt crystal (`tests/data/defect_toy`, made-up bands).
  A level's occupation comes from the SCF's Fermi energy (both, with a fixed moment) and the recipe's smearing.
- The cell's own band edges are those of its bulk-like (not localised) bands; the levels are the localised bands from
  1 eV below the valence top to 1 eV above the conduction bottom, with energy, width along the path, occupation,
  electrons, localisation (with the second shell too), participation (atoms), orbital character (element and l, at
  least 5 %) and the atoms they sit on.
- Moments: the total and absolute moment (pw.x), and the moment of each atom - for a spin-polarised defect the
  runner adds projwfc.x on the SCF (step `moments`, after the SCF, before the bands run replaces its data;
  `moments_projwfc.in/.out`, a few minutes) and its Lowdin populations give each atom's moment (spin up - spin
  down, on the SCF's own k-mesh; they add up to about the total). Without that step (older runs, or when it fails:
  a warning, the run goes on) the moments are estimated from the band path's projections (occupied spin-up minus
  spin-down weight per atom - rougher). pw.x's own "moments per site" are integrated in small spheres around the
  atoms and miss most of the spin between them (hBN C_B: 0.23 uB on C of a 1 uB total); they are kept beside
  (`sphere`). `moments.method`: lowdin | band path | spheres; `region` (defect + first shell), `region_2` (with the
  second), `per_atom_sum`.
- `align_levels(defect, host)`: the levels from the host reference's valence top (0 eV), each one in the gap or a
  band, and every band of the defect cell within a window for the level diagram. With the host, a band of the
  defect cell wholly inside the host's gap is a level too (second criterion): `criteria` = ["localised"],
  ["localised", "host gap"] or ["host gap"]; the diagram's rows carry `in_host_gap`. Beside the host's edges,
  `frontier`: the cell's highest occupied and lowest empty states whatever their character (`homo_eV`, `lumo_eV`,
  `gap_eV`, with their bands; also in `defect_states`, absolute): with filled vacancy bands in the gap and empty
  levels on their neighbours, the cell's own gap is between those, inside the host's. The two runs are aligned on the
  far atoms (`far_shift`): per element, the centroid of the occupied states projected on the atoms outside the
  defect's first two shells, matched to the same in the host (all atoms) - like a potential alignment far from the
  defect, with no energy window to choose. D-2 pilot, hBN C_B (32 atoms): the defect cell's own band edges then
  agree with the host's within 0.08 eV, where the bottom of the valence bands (the first version) was 0.3 eV off -
  the C 2s state lies 1.1 eV below hBN's N 2s band and perturbs it. `alignment.edge_check_eV` gives the cell's own
  bulk-like edges against the host's: both off by more than 0.25 eV in the same direction is a warning (the
  alignment); one alone is a note (the defect's states take weight from that edge - Si V_Si's t2 levels lower the
  bulk-like valence top by 0.3 eV in 63 atoms). Without the host, the defect cell's own bulk-like edges (with a
  warning). A host reference of another supercell is refused. Occupations use pw.x's smearing function (Gaussian,
  Marzari-Vanderbilt, Methfessel-Paxton, Fermi-Dirac) at the recipe's width. A states file of the first version
  (no far atoms) is read again from the run's files by the server.

These are Kohn-Sham levels: with PBE the gap is too small and the levels' positions follow; the localisation,
occupation and spin of each state are what they are for. Non-collinear runs are not analysed.

## Formation energies and charge states (`prayoga_dft.qe_formation`, D-3)

E_f(q, E_F) = E_D(q) - E_H - sum_i n_i mu_i + q (E_VBM + E_F) + E_corr(q), with E_F from the host's valence top to
its conduction bottom:

- E_D(q), E_H: the SCF total energies (the run summary's `total_energy_eV`, pw.x's last "!" line; older runs: read
  from their qe_scf.out) of the defect supercell in charge state q and of its host reference; n_i: the atoms of each
  element added (+) or taken away (-); E_VBM: the host reference's valence top (its states file).
- **Charge states.** `with_charge(defect_recipe, q, library=)`: `extra.system.tot_charge = q` (a positive q: electrons
  taken away), the bands run's bands for the new count, the relaxation on (each charge state relaxes on its own; start
  from the neutral one's relaxed structure), and for an odd number of electrons without spins collinear spins with a
  moment on the defect's first shell. The builder's `charge` does the same when the defect is made. `defect.charge`
  says the state.
- **Chemical potentials.** `element_reference(element, library=, like=defect_recipe)`: the element's standard state
  from a small table - fcc, bcc, hcp, diamond (C: diamond, not graphite), A7 (As, Sb, Bi), molecules in a 12
  Angstrom box (H2, N2, O2 as the spin triplet, F2, Cl2, Br2, I2) and S as the S8 ring - at experimental lattice
  constants, with the defect run's file for the element, cutoffs, smearing and protocol k-spacing; Fe, Co, Ni
  ferromagnetic. Any run of one element alone in the project counts as that element's reference (another structure,
  e.g. alpha-boron, made by the user). `chemical_potentials(host_cell, e_host_cell, refs, rich=, delta=)`: an
  elemental host gives its own mu; a host of two elements the rich limit of either (that element at its reference,
  the other from the host's energy: mu_A + 2 mu_B = E(AB2)); more elements and impurities by `delta` (mu - mu_ref,
  <= 0; competing phases are not checked). The host's formation enthalpy per cell is reported with all references.
- **The image-charge correction** (`charge_correction`; Freysoldt-Neugebauer-Van de Walle / Kumagai-Oba in spirit):
  E_corr = E_PC - q dV. E_PC = -q^2 psi / (2 eps): the periodic energy of a point charge q with a compensating
  background, by Ewald summation (`ewald_potential`; psi = -alpha_M / L: simple cubic 2.8373), screened by the static
  dielectric constant eps (given by the user). dV: the potential alignment, the average over the atoms farther than
  0.45 x the shortest image distance of the defect cell's potential at each atom - the shift of that atom's occupied
  states from the host's (the states file's far atoms, version 4) - minus the point charge's own model potential
  there; its spread over those atoms is reported (more than 0.15 V: a warning, no plateau). Neutral states need no
  correction. A 2D layer gets no correction (a warning): its charged images need a 2D model.
- `formation_energies(charges, host, mu, epsilon=)`: per charge state E_f at the valence top and at the conduction
  bottom with its terms, the lowest line over the gap (`segments`) and the thermodynamic transition levels (q/q')
  where it changes charge (a state that is never the lowest - negative U - is skipped), and every pair's crossing.

Run in the server's Formation energy tab (a defect run, D-3): the project's charge-state runs of the same defect and
supercell (one per charge), its host reference, an element reference per element (default: the newest), the rich
limit or delta mu, and eps; `GET /api/dft/runs/{job}/formation_setup`, `POST /api/dft/defects/formation`; the charge
states and element references from the Defects tab (`POST /api/dft/defects/charge`, `/defects/element`).

## Surfaces and adsorbates (`prayoga_dft.qe_surfaces`, D-4)

- **Terminations.** `surface_options(bulk, [h, k, l], layers)`: the Miller index is of the standard conventional
  cell (as in the literature: fcc (111), (100), (110)); the slab is cut from the standard primitive cell (pymatgen's
  SlabGenerator, the index converted to that cell), so the in-plane cell is the smallest (fcc (111) 1 x 1: one atom
  per layer; the in-plane basis Lagrange-reduced: fcc (110) 2.86 x 4.05 Angstrom, 90 degrees). Each termination says
  what is on top and at the bottom, whether the two faces are alike (`symmetric`), `stoichiometric` (the faces made
  alike with `symmetric=True` may not be) and `polar` (a dipole across the slab per area larger than 0.05 e /
  Angstrom from guessed oxidation states; None for an element). `layers` counts atomic layers (heights within 0.3
  Angstrom are one layer); it is rounded up to whole oriented bulk cells (Si (100): 2 layers per cell).
- **The slab.** `make_slab(bulk, miller, layers=6, vacuum=20, termination=0, symmetric=False, supercell=[n1, n2] or
  2 x 2, fix="bottom" | "middle" | "none", fixed_layers=None (half), relax=True | {...} | None, dipole=None)`: the
  normal along z and the third vector along it (k-mesh 1 there; the in-plane mesh from the bulk's k-point spacing -
  its kspacing, or the spacing of its k-mesh), the atoms ordered by layer from the bottom, the bulk's
  pseudopotentials, cutoffs, Hubbard U, spins and smearing (a "fixed" bulk gets mv 0.01 Ry: surface states may be
  metallic), a 2D band path (G-M-K-G, G-X-M-G or G-X-S-Y-G; about 40 points). The fixed layers are `relax.fixed`.
  **Dipole correction** (pw.x `tefield`, `dipfield`, `edir = 3`, `eamp = 0`; by default when the faces differ or
  only the top face relaxes): the sawtooth (`eopreg`: 1.5 Angstrom) at the top of the cell, the slab moved 1.25
  Angstrom down to leave room for it in the vacuum above, so that it does not wrap around the cell's boundary.
- **References.** `make_bulk_reference(slab)`: the oriented bulk cell (the slab's in-plane cell and one bulk repeat
  along the normal, from `surface.bulk_cell`) with the slab's in-plane k-mesh and a k-mesh along the normal from the
  same spacing: the k-sampling errors of slab and bulk cancel in the surface energy. `clean_reference_for(adsorbate
  recipe)`: the clean slab with the adsorbate run's cutoffs (a new element may raise them), k-mesh, dipole correction
  and fixed layers. `molecule_reference(species, like=)`: CO, NO, OH, CN, NH3, CH3, H2O in a 12 Angstrom box (Gamma,
  relaxed; radicals spin-polarised with their total moment fixed); a single element is D-3's `element_reference`
  (1/2 O2 for O).
- **Adsorbates.** `adsorption_sites(slab)`: the top face's on-top, bridge and hollow places (pymatgen's
  AdsorbateSiteFinder, symmetry-reduced); a three-fold hollow is `hcp` when an atom of the second layer is below it
  and `fcc` when one of the third is; each with a height from the covalent radii (the binding atom at the sum of the
  radii from its nearest surface atoms). `make_adsorbate(slab, [{species, site | position: [x, y], height}])`: the
  binding atom first and down (CO: C down), the dipole correction on, the slab's fixed layers kept, the coverage
  (adsorbates per top-layer atom, in monolayers).
- **Work function.** A slab (or a slab with adsorbates) adds the step `potential` after the SCF: pp.x with `plot_num =
  11` (the bare plus Hartree potential, Ry) as a cube file; `potential_profile` averages it over each plane, and
  `work_function` reads the vacuum levels on both sides (the plateaus from 3 Angstrom beyond the outermost atoms to 1
  Angstrom before the sawtooth; a spread over 0.05 eV is a warning: more vacuum) and gives work function = vacuum
  level - Fermi energy (the SCF's), for the top and the bottom face. The run keeps `qe_potential.json` (the profile
  and the numbers; the cube is removed) and `summary["surface"]`. A failing pp.x is a warning, not a failed run.
- **Energies.** `surface_energy(slab, bulk)`: gamma = (E_slab - n E_bulk) / 2A for a stoichiometric slab (n bulk
  cells), of the unrelaxed faces (E_slab minus the relaxation's energy change) and relaxed: with the bottom layers
  held fixed only the top face relaxes (gamma_relaxed = gamma_unrelaxed + dE_relax / A), with both faces alike and
  relaxed (fix middle or none) gamma = (E_slab - n E_bulk) / 2A; eV / Angstrom^2 and J / m^2. A slab that is not
  stoichiometric needs chemical potentials (not done here). `adsorption_energy(system, clean, adsorbates, refs)`:
  [E(slab + adsorbates) - E(clean) - sum of the references] / n (negative: bound).

On the server: the Surfaces tab of the calculation (`POST /api/dft/surfaces/options`, `/surfaces/build`,
`/surfaces/sites`, `/surfaces/adsorbate`, `/surfaces/reference` with kind bulk, clean or molecule), and the run's tabs
Work function (`GET /api/dft/runs/{job}/work_function`), Surface energy (`POST /api/dft/surfaces/energy`; the
project's newest oriented bulk reference of the same slab by default) and Adsorption energy (`POST
/api/dft/surfaces/adsorption`; the clean reference, a molecule's run or an element's reference per species; the work
function's change); `GET /api/dft/runs/{job}/surface_setup` lists the project's runs they can use.

## From a structure database (server: `prayoga_server/structure_db.py`)

The DFT module's "Database" source searches a structure database on the server and takes one entry as a structure
file, which is then read as above (the recipe's description says where it came from, e.g. "From COD 9009008: ...").

| Database | What | Search by | The entry as |
| --- | --- | --- | --- |
| COD (Crystallography Open Database) | experimental structures, as published | formula (CeO2), elements (only these / at least these), name (mineral or compound), id (7 digits) | its CIF |
| OPTIMADE providers | computed structures (default: Alexandria PBE and PBEsol, Materials Cloud MC3D and MC2D, OQMD, JARVIS-DFT) | formula, elements (symbols or names: S, sulphur), id | a POSCAR made from the entry |
| Materials Project | computed structures with stability (energy above the hull) and band gap; most stable first | formula, elements (chemical system), id (mp-149) | a POSCAR made from the entry |

- Entries with partial occupancies or vacancies are shown but cannot be taken (OPTIMADE: `disorder` or a species with
  more than one element; a COD CIF with disorder is refused when it is read).
- At most 50 rows of a search; narrow it (a formula, "only these elements") for others.
- When a provider's own server fails, the message says so with its reason (e.g. Alexandria PBE in October 2026: "500:
  current transaction is aborted ..."): try again later or another provider (Alexandria PBEsol has the same kind of
  data).
- The Materials Project needs an API key: the site's (Admin → Structure databases) or a user's own for one DFT project
  (stored encrypted, used only for that project's searches, never sent back to the browser). Without either, the
  Materials Project is not offered (its OPTIMADE service is left out of the default providers for the same reason).

## Pseudopotential library (`prayoga_dft.qe_library`)

The UPF files of one or more folders. Each file is read once (`read_upf_info`: element, NC/US/PAW,
scalar or fully relativistic, functional, valence charge, suggested cutoffs, atomic wavefunctions). Source
tables in `<folder>/sources/*.json` (the SSSP JSON format, or `{"name", "description", "elements": {...}}`)
name a file per element with the cutoffs recommended for it. Per element the library offers every file as
an option, the recommended one first (suits the spin set-up, has atomic wavefunctions, named by a source,
PAW before ultrasoft before norm-conserving); `cutoffs_for(files)` gives the cutoffs of a choice. This is
the table the web page shows, prefilled and editable like SKFitter's starting values.

**Fully relativistic files without spin-orbit.** pw.x 7.x accepts a fully relativistic file only with `spin: soc`
or `spin: noncollinear` (where it averages the two j channels); with `spin: none` or `collinear` it stops in
average_pp ("Fully relativistic PPs, need spin-orbit calc."). The check makes that an error
(`pseudo.relativistic_without_soc`) naming the scalar-relativistic file of the same name when the library has it
(`Mn.dojo04-pbe-fr.upf` -> `Mn.dojo04-pbe-sr.upf`); for non-collinear runs it stays a note. The options never
recommend a fully relativistic file for such a run, and a fully relativistic library chosen for it gives the files
of its scalar companion (PseudoDojo FR -> SR).

**Libraries and protocols.** Every source table is also a *library* a user can choose (`libraries()`); our tables
may describe it (`"library": {family, functional, relativistic, accuracy, url, licence, citation}`) and give
per-element cutoff `hints` for `low` / `normal` / `high` (PseudoDojo). `apply_protocol(recipe, lib, protocol,
library)` sets, for `fast` / `balanced` / `precise` (`prayoga_dft.qe.PROTOCOLS`):

| | fast | balanced | precise |
| --- | --- | --- | --- |
| library (when none is chosen) | SSSP efficiency | SSSP efficiency | SSSP precision |
| cutoffs | the library's `low` hint, else its cutoffs | `normal` / its cutoffs | `high` hint, else its cutoffs x 1.2 |
| SCF k-spacing (1/Angstrom, 1 along vacuum) | 0.3 | 0.2 | 0.15 |
| smearing width (Ry) / conv_thr | 0.02 / 1e-8 | 0.01 / 1e-9 | 0.01 / 1e-10 |

The pseudopotential of each element comes from the chosen library; with spin-orbit (`spin: soc`) from a fully
relativistic one first (the library's companion of the same family: PseudoDojo SR -> FR; else any FR library); an
element the library does not have takes another library's file, and the notes say so ("Ce: not in PseudoDojo 0.4
PBE SR standard; ... is used"). The structure, spin, path and expert settings stay as they are. A structure file or
database entry is read with a protocol too (balanced and the default library unless chosen).

`lib.extended(paths)` is a copy of the library with a user's own UPF files (a DFT project's uploads): each is
checked (`user_file_problem`: a usable name, at most 10 MB, a header with element and valence) and a name the
library already has is refused (rename the file); they are offered as "your file".

`tools/qe_pseudo/install_libraries.py` installs SSSP PBE efficiency / precision (Materials Cloud Archive, the
newest 1.x) and PseudoDojo 0.4 PBE standard SR / FR (pseudo-dojo.org) into a library folder, with these tables
(docs/QE_SERVER.md, "Pseudopotential libraries").

```bash
python -m prayoga_dft.qe_library ~/qe/pseudo ~/qe_2d/pseudo            # table of choices + warnings
python -m prayoga_dft.qe_library ~/qe/pseudo --elements Ce O --spin soc
```

## Running a recipe (`prayoga_dft.qe_run`)

`run_recipe(recipe, workdir, library, nprocs=..., timeout_s=..., progress=..., cancelled=...)` checks the
recipe against the library, writes the inputs, copies the job's pseudopotentials into `workdir/qe_pseudo`,
and runs `pw.x` (SCF) -> `pw.x` (bands) -> `projwfc.x` with progress from the programs' output (SCF accuracy,
k-point of the bands run). Cancel and time limit: a `<prefix>.EXIT` file first (pw.x stops cleanly), then
the process group is stopped. Errors come back as `QERunError(step, reason, hint, tail)` with pw.x's own
error message and advice for the common cases (SCF not converging, diagonalisation failing, out of memory,
MPI). Afterwards the files are checked against the recipe and each other (k-points, bands, projections,
Fermi energy) and `summary` gives the Fermi energy, the gap along the path and the time per step; the
scratch data is removed. With a `dos` field two more steps follow the projections, `dos` (pw.x nscf) and
`dos_projwfc`. A slab made by the surface builder (D-4) adds `potential` (pp.x after the SCF: the work function; see
"Surfaces and adsorbates"). With `dos`, projwfc.x's files are read (`prayoga_dft.qe_results.read_pdos`: the total, and per element and angular
momentum summed over atoms, m and j; spin up / down for collinear runs) into `qe_dos.json` with the SCF Fermi
energy, and `summary["dos"]` says its points, range and projections. Without `dos`, the projwfc.x files kept with
`keep_pdos` are projections **along the k-path**, not a density of states.

`prayoga_dft.qe_results` also reads pw.x's band structure from its XML with the path's labels (`read_bands_xml`), gives
the settings of a run that matter when comparing runs (`digest`, `compare_rows`) and the provenance record of a run
(`provenance`: the normalised recipe, the pseudopotential files with md5 and the libraries' citations, the program's
version, processes and steps, who and when, the results, what to cite). `verify_with_skfitter(workdir)` loads the result exactly as SKFitter's DFT step.

### Trying it in WSL

```bash
conda activate qe                                     # the environment with pw.x / projwfc.x
conda install -c conda-forge numpy pyyaml             # if not there yet
cd "/mnt/c/Users/<you>/.../prayoga"
export PYTHONPATH="$PWD/skfitter"

python -m prayoga_dft.qe_library ~/qe/pseudo ~/qe_2d/pseudo
python -m prayoga_dft.qe_run graphene_quick --library ~/qe/pseudo ~/qe_2d/pseudo --out ~/qe_runs/graphene_quick --np 4 --zip
python -m prayoga_dft.qe_run hbn --library ~/qe/pseudo ~/qe_2d/pseudo --out ~/qe_runs/hbn --np 4 --zip
```

`--check-only` only checks the recipe and writes the inputs; `--qe-bin DIR` uses pw.x / projwfc.x from a
folder; `--skfitter` also loads the result as SKFitter does (needs the full science stack). The work folder
must be new or one of an earlier run (a folder with other files is refused).

Tests: `tests/test_qe_library.py`, `tests/test_qe_run.py` (stand-in programs, `tests/fake_qe.py`); with
Quantum ESPRESSO installed, `PRAYOGA_QE_PSEUDO=<folder with C.pbe-n-kjpaw_psl.1.0.0.UPF>` also runs the quick
recipe for real. GitHub workflow `.github/workflows/qe.yml` does that with Quantum ESPRESSO from conda-forge.

On the server: [QE_SERVER.md](QE_SERVER.md) (the DFT module: the `dft.qe` job, its queue and limits, setting up the QE worker).

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
