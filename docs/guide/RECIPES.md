# Recipe formats

A **recipe** is a small YAML or JSON file that says what to calculate and how. PRAYOGA has four, one per step of
the workflow, and together they make a project reproducible:

| Recipe | Format marker | Says | Becomes |
| --- | --- | --- | --- |
| Quantum ESPRESSO recipe | `prayoga-qe-recipe`, version 1 | the crystal, pseudopotentials, cutoffs, k-points, spin, the band path | a DFT run: pw.x SCF, bands, projections (and optionally relaxation, DOS, spin texture) |
| Wannier recipe | `prayoga-wannier-recipe`, version 1 | the mesh, projections, energy windows, iterations | a Wannier90 run from a DFT run: a tight-binding model |
| SKFitter recipe | `prayoga-skfitter-recipe`, version 1 | the DFT files, the Slater-Koster model and fit set-up (skfitter.toml's names), where the fit starts, checks | a Slater-Koster fit from a DFT run: a tight-binding model and passed / failed checks |
| Properties recipe | `prayoga-properties-recipe`, version 1 | the model and a list of property calculations, with checks | Properties jobs: results and passed / failed checks |

So a model comes from DFT by either route as recipes: QE → Wannier → Properties, or QE → SKFitter → Properties. The
web form's names for a Slater-Koster set-up (kept with the project) are at the end of this page.

Rules shared by all recipes:

- **No file or folder names of the server, no commands.** The only names are pseudopotential files (looked up in the
  server's library) and, run from the command line, the model file (Properties) or the DFT files (SKFitter) next to
  the recipe.
- **YAML or JSON**, the same fields either way. Numbers may be written `1e-10`, `1.0e-10` or (QE recipes) Fortran's
  `1.0d-10`.
- **Checked before anything runs.** Each recipe has a check that lists errors (the run would fail), warnings (it runs,
  look again) and notes, each with the field it is about. Unknown fields are errors in QE, Wannier, SKFitter and
  Properties recipes.
- **Format markers.** Since v1.0 every recipe and result file is written with the `prayoga-...` marker. Files from
  before v1.0, and the illustrative projects' files, carry the old spelling (issue 38: `prayog-...`); both are read
  the same way.

The field tables below are checked against the code by `tests/test_guide_recipes.py` and
`server/tests/test_guide_skfitter_setup.py`: a field the code accepts and this page does not list (or the other way
round) fails the tests. Technical references: [QE_RECIPES.md](../QE_RECIPES.md), [WANNIER.md](../WANNIER.md),
[SKFITTER_WEB.md](../SKFITTER_WEB.md), [PROPERTIES_RECIPES.md](../PROPERTIES_RECIPES.md).

## One project from three recipes: iron with spin-orbit coupling

The illustrative project **wannier-iron-soc** (bcc iron, moment along z, spin-orbit coupling) is made from three
recipes in PRAYOGA's repository, `examples/wannier/wannier-iron-soc/`:

1. `dft/recipe.json` - the Quantum ESPRESSO recipe: one Fe atom, PseudoDojo fully relativistic, 100 / 400 Ry,
   16 × 16 × 16 k-points, `spin: soc`, starting magnetisation along z, the bcc band path G-H-N-G-P-H.
2. `recipe.json` - the Wannier recipe: 8 × 8 × 8 mesh, Fe s, p, d spinors (18 functions), semicore bands 1-8
   excluded, outer window −10 … 32 eV, frozen up to E_F + 6 eV. Its source is the DFT run (the server adds
   `source: {dft_run: ...}` when it runs from a DFT run in the project).
3. `properties_recipe.yaml` - the Properties recipe: the anomalous Hall conductivity σ_xy of the Wannier model,
   native engine on 60³ with three levels of adaptive refinement at kT = 0.01 eV: −749.8 S/cm at E_F, checked
   against −750 ± 10 S/cm (the converged value; Wannier90's tutorial 18 gives 757 in size, Wang et al. 2006 about
   750), and an engine check with WannierBerri (−629.35 S/cm on 40³ at kT = 0, the native engine's number).

On the web, each module loads its recipe in a box of its own:

| Module | Where | Then |
| --- | --- | --- |
| DFT | *1. The recipe* → **Recipe file** → *Open a recipe file…* | check, Run |
| Tight Binding → Wannier functions | the **Wannier recipe** box above the steps (on every step until the project has a run, also when it opens at the mesh from a DFT run) → *Open a recipe file…* (it keeps the chosen DFT run unless the file names another; choose one first if neither) | the steps are set from it and the page goes to step 5 (Run): the recipe's text, Check, Run |
| Tight Binding → SKFitter | step 2 (Set-up), **SKFitter recipe: load, check, run** → *Open a recipe or skfitter.toml…* | Check, then *Fill the set-up form* or *Run the recipe* |
| Properties | the **Properties recipe** box below the calculations → *Open a recipe…* | Check, Queue selected |

Here: DFT → Run; Wannier → choose that DFT run → recipe → Run; Properties → Model = that Wannier run → recipe →
Check → Queue selected. From a terminal:

```
python -m prayoga_dft.qe_run dft/recipe.json --library <pseudopotential folder> --np 4 --out fe_dft --keep-scratch
python -m prayoga_wannier run recipe.json --library <pseudopotential folder> --np 4 --out fe_wannier
python -m prayoga_properties.recipe run properties_recipe.yaml --model fe_wannier/fe_soc_model.json --out results/
```

Each step writes its recipe back with its results (*Download recipe* on the DFT page, `<seed>_wannier_recipe.yaml`
on the Wannier page, *Download the project's recipe* in Properties), with every default written out, so a project
can be rebuilt from the three files.

## Quantum ESPRESSO recipe (`prayoga-qe-recipe`, version 1)

```yaml
format: prayoga-qe-recipe
version: 1
name: Monolayer hBN
structure:
  lattice: {ibrav: 4, a: 2.504, c: 20.0}          # Angstrom
  positions: crystal
  atoms:
    - [B, 0.333333333333, 0.666666666667, 0.0]
    - [N, 0.666666666667, 0.333333333333, 0.0]
species:
  B: {pseudo: B.pbe-n-kjpaw_psl.1.0.0.UPF}
  N: {pseudo: N.pbe-n-kjpaw_psl.1.0.0.UPF}
spin: none
cutoffs: {ecutwfc: 60, ecutrho: 480}              # Ry
occupations: {kind: fixed}
scf: {kmesh: [24, 24, 1]}
bands:
  nbnd: 12
  path:
    units: crystal_b
    points:
      - [0.0, 0.0, 0.0, 40, G]
      - [0.333333333333, 0.333333333333, 0.0, 24, K]
      - [0.5, 0.0, 0.0, 24, M]
      - [0.0, 0.0, 0.0, 1, G]
```

<!-- fields: qe -->
| Field | Meaning | Default |
| --- | --- | --- |
| `format`, `version` | `prayoga-qe-recipe`, `1` | required |
| `name`, `description` | shown in the web app and the run's summary | "Untitled material" |
| `protocol` | how the recipe was made from an accuracy preset: `{name: fast, balanced or precise, library}` (informative) | none |
| `structure` | the crystal (below) | required |
| `species` | pseudopotential and magnetism per species (below) | required |
| `spin` | `none`, `collinear` (nspin 2), `noncollinear`, `soc` (non-collinear with spin-orbit coupling) | `none` |
| `hubbard` | DFT+U (below) | none |
| `cutoffs` | `ecutwfc`, `ecutrho` in Ry | ecutrho 4 × ecutwfc |
| `occupations` | smearing or fixed (below) | smearing, mv, 0.01 Ry |
| `electrons` | SCF convergence for every pw.x run (below) | |
| `scf` | the SCF run's k-mesh and bands (below) | mesh from a k-spacing of 0.2 Å⁻¹ |
| `bands` | the bands run along the path (below) | |
| `projwfc` | the orbital projections (below) | |
| `dos` | a density of states after the bands (below), or `true` for the defaults | none |
| `relax` | relax the atoms (and the cell) first (below), or `true` | none |
| `spin_texture` | the spin texture of the bands (`spin: soc` or `noncollinear`; below), or `true` | none |
| `phonons` | phonons after the SCF - by DFPT (ph.x, q2r.x, matdyn.x) or by finite displacements (phonopy; below) -, or `true` for the defaults | none |
| `starting_charge` | `auto`: a species whose pseudopotential file's atomic density holds more or less charge than its valence (by more than 1e-3) starts from its own valence (pw.x's `starting_charge`, set per species); `off` leaves it to pw.x, which scales the total (in a cell that mixes materials that puts electrons on the wrong side) | `auto` |
| `convergence` | the SCF convergence ladder: accept a looser level when the SCF reaches a noise floor (below) | none (the SCF must reach conv_thr) |
| `defect` | what the defect builder made (informative; not read by pw.x) | none |
| `surface` | what the surface builder made (informative; a slab also gets the work function from pp.x) | none |
| `extra` | expert pw.x keywords from an allowed list (below) | none |

<!-- fields: qe.structure -->
| `structure.` | Meaning |
| --- | --- |
| `lattice` | the cell (below) |
| `positions` | units of the atom coordinates: `crystal`, `alat`, `angstrom` or `bohr` (default `crystal`) |
| `atoms` | `[species, x, y, z]` per atom |

<!-- fields: qe.structure.lattice -->
| `structure.lattice.` | Meaning |
| --- | --- |
| `ibrav` | Quantum ESPRESSO's Bravais-lattice index; `0` with `vectors` |
| `a`, `b`, `c` | lattice parameters in Å (with `ibrav` ≠ 0) |
| `cosab`, `cosac`, `cosbc` | cosines of the angles, as pw.x |
| `celldm` | instead of `a` … `cosbc`: `{1: a in bohr, 2: b/a, 3: c/a, 4-6: cosines}` |
| `vectors` | three rows in Å (with `ibrav: 0`). Vectors that are nearly - not exactly - a cubic, hexagonal, tetragonal or orthorhombic lattice (lengths within 0.1 %, angles within 0.05°; rounded or hand-written vectors) give a warning naming the ibrav to use: pw.x then misses symmetries or finds near-symmetries that can stop projwfc.x ("d_matrix: D_S not orthogonal"). Write such a cell with its ibrav and a, c |

<!-- fields: qe.species -->
| `species.<label>.` | Meaning |
| --- | --- |
| `pseudo` | a file name in the server's pseudopotential library |
| `mass` | atomic mass (default: the periodic table's) |
| `element` | the element, when the label does not start with it |
| `label` | the species label (when species are given as a list; the key otherwise). A label is an element symbol plus an optional one-character tag: `Fe1`, `Mn_` |
| `starting_magnetization` | −1 … 1, as pw.x (spin `collinear`, `noncollinear`, `soc`) |
| `angle1`, `angle2` | direction of the starting moment in degrees (non-collinear), as pw.x |
| `starting_charge` | this species' pw.x `starting_charge`: a number overrides the automatic one, `off` leaves it out, `auto` (the default) as the recipe's `starting_charge` |

<!-- fields: qe.hubbard -->
| `hubbard.` | Meaning |
| --- | --- |
| `projector` | `atomic`, `ortho-atomic` or `norm-atomic` |
| `u` | U in eV per manifold `<species>-<n><l>`, e.g. `{Ce-4f: 4.5}` (pw.x 7.1+ HUBBARD card) |
| `v` | DFT+U+V: inter-site V as rules, never atom indices - a list of `{pair: [Ni1-3d, O-2p], shell: 1, value: 3.15}` (`shell` 1 = the nearest atoms of the second species around each atom of the first) or with `cutoff: 2.2` (Angstrom) instead of `shell`. PRAYOGA writes pw.x's `V` lines from the structure (both directions), so a species split, a supercell or a defect cell gets its own indices; a pair beyond QE's 3x3x3 supercell is refused, and the run's summary compares pw.x's neighbour table with the pairs written. The second manifold needs no U |
| `source` | where the U and V values come from (a paper, an hp.x run), kept with the recipe |

<!-- fields: qe.occupations -->
| `occupations.` | Meaning |
| --- | --- |
| `kind` | `smearing` or `fixed` (insulators; with collinear spins give `tot_magnetization` in `extra`) |
| `smearing` | `mv` (cold), `gaussian`, `mp`, `fd` and their pw.x synonyms |
| `degauss` | width in Ry |

<!-- fields: qe.electrons -->
| `electrons.` | Meaning | Default |
| --- | --- | --- |
| `conv_thr` | SCF accuracy in Ry | 1e-9 |
| `mixing_beta` | density mixing | 0.3 |
| `diago_full_acc` | converge empty states as tightly as filled ones | false |

<!-- fields: qe.scf -->
| `scf.` | Meaning | Default |
| --- | --- | --- |
| `kmesh` | `[n1, n2, n3]` Monkhorst-Pack mesh | from `kspacing` |
| `kshift` | `[0 or 1] × 3` | `[0, 0, 0]` |
| `kspacing` | Å⁻¹ (2π included) when `kmesh` is left out; 1 along a vacuum direction | 0.2 |
| `nbnd` | bands of the SCF run | pw.x's |
| `conv_thr`, `diago_full_acc` | override `electrons` for the SCF only | |

**The convergence ladder** (`convergence`): for SCFs that fall quickly and then sit on a noise floor above conv_thr -
spin-orbit runs of magnetic metals, for instance (such runs went below 1e-6 Ry by iteration ~20, then stayed between
1e-8 and 1e-6 Ry for 280 iterations, 4-10 h each). pw.x runs with `electron_maxstep =
max_iterations` and `scf_must_converge = .false.`; when the best accuracy of the last `stall.iterations` iterations
is not `stall.factor` times better than the best before them, the run stops pw.x (its soft exit) and accepts the
tightest `accept` level that the median estimated accuracy over the stalled window (`stall.iterations` iterations)
meets - when pw.x reaches max_iterations instead, over the last 50. The run then succeeds with a warning naming the reached and target levels, and the bands,
projections and DOS run from that density; with no level met it fails as before, and keeps its density (`Continue`
from it). Not for relaxations or phonons. The run card shows the energy as **mean ± std over the tail** (the stalled
window, or the last 50 iterations) and its **spread** over the last 20 iterations - the run's energy uncertainty,
which in such runs is far larger than the estimated accuracy suggests (0.1-0.3 meV against ~1 µeV): compare it with
the energy differences you need (two runs' tail means gave a magnetic anisotropy energy, ~0.7 meV). For an SCF that converges
by itself, the run keeps the mean, std and spread only over the iterations below the loosest accept level, and only
when there are at least 10 of them (else it leaves them out): its first iterations are not a noise floor.

<!-- fields: qe.convergence -->
| `convergence.` | Meaning | Default |
| --- | --- | --- |
| `max_iterations` | pw.x's electron_maxstep (10-2000) | 300 |
| `accept` | levels in Ry, looser than conv_thr and at most 1e-4 (a warning above 1e-6), e.g. `[1e-8, 1e-7, 1e-6]` | required |
| `stall` | `{iterations, factor}`: stop when the best of the last `iterations` accuracies is not `factor` times better than the best before them | `{iterations: 40, factor: 10}` |

<!-- fields: qe.bands -->
| `bands.` | Meaning | Default |
| --- | --- | --- |
| `nbnd` | bands along the path, or `auto` | the atomic-orbital bands + 4, at least 20 % empty |
| `path` | `{units: crystal_b or tpiba_b, points: [[kx, ky, kz, n, label], ...]}`; n = points to the next node | required (except with a spin map) |
| `conv_thr`, `diago_full_acc` | override `electrons` for the bands run | |
| `diagonalization` | `david`, `cg`, `ppcg`, `paro`, `rmm-davidson` for the bands and DOS runs (a bands run that fails with Davidson is tried once more with `cg`) | Davidson |

<!-- fields: qe.projwfc -->
| `projwfc.` | Meaning | Default |
| --- | --- | --- |
| `deltae` | energy step of projwfc.x in eV | 0.05 |
| `lsym` | symmetrise the projections | false |

<!-- fields: qe.dos -->
| `dos.` | Meaning | Default |
| --- | --- | --- |
| `kspacing` | uniform mesh for the nscf run, Å⁻¹ | 0.1 |
| `kmesh` | or the mesh itself | |
| `degauss` | Gaussian broadening, Ry | 0.01 |
| `deltae` | energy step, eV | 0.02 |

<!-- fields: qe.spin_texture -->
| `spin_texture.` | Meaning | Default |
| --- | --- | --- |
| `pair_tol_meV` | states closer than this whose spins cancel are reported as a pair (no spin of their own) | 5 |
| `map` | a constant-energy spin map instead of the path (below) | none |

<!-- fields: qe.spin_texture.map -->
| `spin_texture.map.` | Meaning | Default |
| --- | --- | --- |
| `plane` | `kxky`: the Cartesian kx-ky plane (the only one) | `kxky` |
| `centre` (or `center`) | the map's centre in crystal coordinates of the reciprocal vectors | `[0, 0, 0]` |
| `extent` | side of the square, Å⁻¹ (2π included), at most 3 | 0.4 |
| `n` | points per side, odd, 5-101 | 41 |

<!-- fields: qe.relax -->
| `relax.` | Meaning | Default |
| --- | --- | --- |
| `forc_conv_thr` | force threshold, Ry/bohr | 1e-3 |
| `etot_conv_thr` | energy threshold, Ry | 1e-4 |
| `nstep` | BFGS steps (at most 300) | 50 |
| `fixed` | atoms held fixed (numbers from 1) | none |
| `free_radius` | Å: only atoms within this distance of `center` move | all move |
| `center` | `[x, y, z]` crystal coordinates (default: the defect's) | |
| `cell` | relax the cell too (pw.x `vc-relax`): `true` or the block below | none |

<!-- fields: qe.relax.cell -->
| `relax.cell.` | Meaning | Default |
| --- | --- | --- |
| `cell_dofree` | which cell parameters move: `all`, `ibrav`, `shape`, `volume`, `x` … `xyz`, `2Dxy`, `2Dshape`, `epitaxial_ab` … (pw.x's list); use `2Dxy` for layers and slabs | `all` |
| `press` | target pressure, kbar | 0 |
| `press_conv_thr` | kbar | 0.5 |
| `cell_factor` | pw.x's cell_factor | 2 |

<!-- fields: qe.phonons -->
| `phonons.` | Meaning | Default |
| --- | --- | --- |
| `method` | `dfpt` (ph.x) or `finite_displacement` (phonopy: displaced supercells, an SCF with forces each) | `dfpt` |
| `qmesh` | the q-mesh `[n1, n2, n3]` (1-32 each) | from `qspacing` |
| `qspacing` | q-point spacing in 1/Å (with 2π), as `kspacing`; the resulting mesh is shown in the checks | 0.5 |
| `tr2_ph` | ph.x's threshold (1e-16 for polar crystals and soft modes) | 1e-14 |
| `asr` | the acoustic sum rule of q2r.x / matdyn.x: `no`, `simple`, `crystal`, `one-dim`, `zero-dim` | `crystal` |
| `dielectric` | ε∞ and Born charges: `auto` (with fixed occupations), `true`, `false` | `auto` |
| `path` | the dispersion's path: `bands` (the recipe's band path) or its own points `[k1, k2, k3, n, label]` (crystal) | `bands` |
| `dos` | the phonon density of states: `{mesh: [n1, n2, n3] or auto, deltaE: cm⁻¹}`, `true` or `false` (none) | on: mesh 20 per periodic axis (1 along vacuum), 1 cm⁻¹ |
| `alpha_mix` | ph.x's mixing | ph.x's |
| `supercell` | finite displacements: the supercell, `[n1, n2, n3]` or a 3 × 3 matrix of whole numbers (rows: its vectors in the cell's) | from `supercell_min_length` |
| `supercell_min_length` | finite displacements: Å - the smallest supercell (the cell or its conventional cell repeated) whose atoms are at least this far from their periodic images, or one up to 25 % larger with more of the band path's labelled points on its q-grid (computed there, not interpolated: Si takes 2 × 2 × 2 of the cubic cell for X and L); 1 along vacuum | 10 |
| `displacement` | finite displacements: how far each atom is moved, Å (0.002-0.05) | 0.01 |
| `nac` | finite displacements: the LO-TO term - `auto` (ε∞ and Born charges from a DFPT run at Γ for an insulator ph.x can do; none for a metal), `off`, or `{epsilon: 3 × 3, born: [one 3 × 3 per atom]}` | `auto` |

`qmesh`, `qspacing`, `tr2_ph`, `asr`, `dielectric` and `alpha_mix` are for `dfpt` only; `supercell`,
`supercell_min_length`, `displacement` and `nac` for `finite_displacement` only. With finite displacements phonopy
chooses the displaced supercells (by symmetry, the magnetic moments included); each is an SCF with forces on the
supercell - the SCF k-mesh reduced to keep the same k-points per reciprocal length, conv_thr scaled with the atoms -
and the checks show the supercell, its atoms, the distance to the nearest image, which labelled points of the path
are on its q-grid and which are interpolated, and the number of displaced supercells. It covers what ph.x refuses (DFT+U+V, U with other projectors, hybrids, meta-GGA, TS-vdW, DFT-D3,
non-collinear magnets with PAW); a relaxation in the same recipe and a supercell along vacuum are refused.

The checks refuse, with the reason, what Quantum ESPRESSO 7.5's ph.x cannot do: hybrid and meta-GGA functionals,
Tkatchenko-Scheffler, DFT+U with a projector other than `atomic` or with V, DFT+U or PAW with non-collinear magnetism,
ε∞ / Born charges for metals or non-collinear magnets, `tqr`, a fixed total magnetization with smearing, external
fields and non-periodic boundary conditions (other than `assume_isolated: 2D`); DFT-D3 until it is checked on the QE
worker. They warn when conv_thr is looser than 1e-12 Ry (or 100 × tr2_ph) or the relaxation's forces than 1e-4 Ry/bohr.

A run with `phonons` runs ph.x on the q-mesh right after the SCF (before the bands run, which replaces the SCF's
wavefunctions), then q2r.x (the force constants) and matdyn.x (the dispersion along the path; the DOS with `dos`). Its
results: `qe_phonons.json` (the dispersion in cm⁻¹ with the path's labels, the DOS, the frequencies at Γ with the
acoustic sum rule - ph.x's own, without it, as `raw_frequencies_cm1` -, ε∞ and the
Born charges when computed - with the charge-neutrality sum rule, ph.x's own as `born_raw` -, and a warning for modes below −10 cm⁻¹ away from Γ) and `qe_ph_dyn.zip` (ph.x's
dynamical matrices and the force constants, for your own q2r.x / matdyn.x). A q-mesh too long for one job is split
into parts of whole q-points, each part a job of its own, the last one gathering the earlier parts' matrices.

<!-- fields: qe.extra -->
| `extra.` | Keywords allowed (pw.x's meaning) |
| --- | --- |
| `control` | `dipfield`, `disk_io`, `gate`, `tefield`, `tprnfor`, `tstress` |
| `system` | `assume_isolated`, `block`, `block_1`, `block_2`, `block_height`, `eamp`, `edir`, `emaxpos`, `eopreg`, `force_symmorphic`, `gate`, `input_dft`, `london_rcut`, `london_s6`, `noinv`, `nosym`, `nosym_evc`, `nr1`, `nr1s`, `nr2`, `nr2s`, `nr3`, `nr3s`, `tot_charge`, `tot_magnetization`, `use_all_frac`, `vdw_corr`, `zgate` |
| `electrons` | `diago_david_ndim`, `diago_thr_init`, `diagonalization`, `electron_maxstep`, `mixing_mode`, `mixing_ndim`, `startingpot`, `startingwfc`, `tqr` (real-space augmentation for large PAW / ultrasoft cells: [QE_SERVER.md, "Memory"](../QE_SERVER.md#memory-28-nov-2026)) |

The check refuses (errors): unknown fields; pseudopotential files not in the library, of another element, or
scalar-relativistic with `spin: soc`; missing lattice parameters; atoms on top of each other; ecutrho below
4 × ecutwfc; a path with fewer than two points; hybrid functionals; the plan's limits (atoms, species, cutoffs,
k-points, bands). It warns about coarse meshes, k-points along vacuum, cutoffs below a file's suggestion, few empty
bands, collinear spins without a starting moment, and (on a server) a run likely to need more memory than the QE
worker has (see [QE_SERVER.md, "Memory"](../QE_SERVER.md#memory-28-nov-2026)). The DFT form's **Relaxation** tab
writes `relax` (and `extra.control.tstress` / `tprnfor`) from its fields and presets ([DFT.md](DFT.md)). The builders that write `relax`,
`defect` and `surface` (defects, surfaces, adsorbates) are described in [QE_RECIPES.md](../QE_RECIPES.md).

## Wannier recipe (`prayoga-wannier-recipe`, version 1)

```yaml
format: prayoga-wannier-recipe
version: 1
seed: fe_soc
mesh: [8, 8, 8]
spin: spinor
projections: {Fe: [s, p, d]}
exclude_bands: 1-8
num_bands: 32
windows: {outer: [-10.0, 32.0], frozen: [-10.0, 6.0]}     # eV from E_F
iterations: {disentangle: 6000, localise: 3000}
extra: {dis_conv_tol: 1.0e-9}
```

<!-- fields: wannier -->
| Field | Meaning | Default |
| --- | --- | --- |
| `format`, `version` | `prayoga-wannier-recipe`, `1` | |
| `seed` | Wannier90's seed name: letters, digits, `_`, `-` (at most 40) | `wannier` |
| `source` | where the DFT data come from (below); on the web the step you start from sets it | required |
| `mesh` | Wannier90's `mp_grid`; the nscf runs on the full mesh | required |
| `spin` | `none`, `collinear` (one model, both spins) or `spinor` (from a non-collinear or spin-orbit run) | `none` |
| `projections` | orbitals per element: `s`, `p`, `d`, `f`, single orbitals (`pz`, `dxy`, ...), hybrids (`sp`, `sp2`, `sp3`, `sp3d`, `sp3d2`); `expert: [Wannier90 projection lines]` | required unless `scdm` |
| `num_wann` | number of Wannier functions, or `auto` (from the projections and atoms; × 2 with spinors) | `auto` |
| `num_bands` | bands Wannier90 uses | `num_wann` |
| `exclude_bands` | bands left out, from 1: `[1, 2]` or `"1-8"` (semicore) | none |
| `windows` | energy windows for entangled bands (below); leave out for isolated bands | none |
| `scdm` | SCDM projections instead of `projections` (below) | none |
| `iterations` | `disentangle`, `localise` | 500, 200 |
| `options` | `use_ws_distance`, `guiding_centres` (true / false) | true, false |
| `extra` | Wannier90 keywords from an allowed list (below) | none |
| `postw90` | keep the files postw90.x and WannierBerri need (below) | none |

<!-- fields: wannier.source -->
| `source.` (exactly one) | Meaning |
| --- | --- |
| `qe_recipe` | a Quantum ESPRESSO recipe, run first (route A) |
| `dft_run` | a finished DFT run with its charge density (route A from that run; the server) |
| `upload` | the user's own `.win`, `.amn`, `.mmn`, `.eig` (route B) |

<!-- fields: wannier.windows -->
| `windows.` | Meaning |
| --- | --- |
| `outer` | `[lowest, highest]` eV from E_F: the states Wannier90 may mix |
| `frozen` | `[lowest, highest]` eV from E_F, inside `outer`: reproduced exactly |
| `projectability` | `{min, max}` (0-1): choose states by their projection on the orbitals instead of (or with) energy windows; route A |

<!-- fields: wannier.scdm -->
| `scdm.` | Meaning |
| --- | --- |
| `entanglement` | `isolated`, `erfc` or `gaussian` |
| `mu`, `sigma` | eV (mu from E_F) for `erfc` / `gaussian`; give `num_wann` as a number |

<!-- fields: wannier.postw90 -->
| `postw90.` | Meaning |
| --- | --- |
| `keep_files` | keep `.chk`, `.mmn`, `.eig` for postw90.x / WannierBerri (route w90 in Properties) |
| `spin` | also the `.spn` (spin matrices: spin Hall, spin Berry curvature) |
| `shc_ryoo` | also the files for Ryoo's spin current |
| `uhu` | also the `.uHu` |

<!-- fields: wannier.extra -->
| `extra.` | Keywords allowed (Wannier90's meaning) |
| --- | --- |
| (any of) | `auto_projections`, `bands_num_points`, `conv_tol`, `conv_window`, `dis_conv_tol`, `dis_conv_window`, `dis_mix_ratio`, `dis_spheres_first_wann`, `dis_spheres_num`, `dist_cutoff`, `dist_cutoff_mode`, `fixed_step`, `hr_cutoff`, `iprint`, `kmesh_tol`, `length_unit`, `num_dump_cycles`, `num_guide_cycles`, `num_no_guide_iter`, `num_print_cycles`, `num_shells`, `precond`, `search_shells`, `skip_b1_tests`, `slwf_centres`, `slwf_constrain`, `slwf_lambda`, `slwf_num`, `spin_decomp`, `trial_step`, `write_bvec`, `write_proj`, `write_r2mn`, `write_rmn`, `write_u_matrices`, `ws_distance_tol`, `ws_search_size` |

Keywords the recipe writes itself (`num_wann`, windows, `mp_grid`, `spinors`, ...) are refused in `extra`. With the
DFT bands the check also requires, at every k-point, at least `num_wann` bands in the outer window and at most
`num_wann` in the frozen window. An unknown top-level field (a misspelt `windos:`) is an error, as in the QE and
Properties recipes; recipes kept from before (files, exports, a server's jobs) can be checked for it with
`tools/wb_audit/wannier_recipe_fields.py`.

## Properties recipe (`prayoga-properties-recipe`, version 1)

```yaml
format: prayoga-properties-recipe
version: 1
name: 'Fe bcc + SOC (wannier-iron-soc): anomalous Hall conductivity'
source:
  model: wannier/fe_soc_model.json.gz
  model_sha256: 9e9029ab77ed44f23069f4c05fb828f78a850f5b46448a89b0b155050bdf0b32
calculations:
- calculator: geometric.ahc
  engine: native
  inputs: {mesh: [60, 60, 60], component: z, energies: {min: -0.2, max: 0.2, n: 41}, smearing: 0.01,
           refine: true, refine_threshold: 1.0, refine_levels: 3}
  check:
  - {quantity: sigma, at: {efermi: 0.0}, value: -750.0, abs: 10.0, kind: validation, source: 'issue 37, 30 Nov'}
```

<!-- fields: properties -->
| Field | Meaning |
| --- | --- |
| `format`, `version` | `prayoga-properties-recipe`, `1` |
| `name` | a title |
| `source` | the model (below) |
| `calculations` | the calculations, in order (below) |

<!-- fields: properties.source -->
| `source.` | Meaning |
| --- | --- |
| `model` | a model file, relative to the recipe (command line; on the server the model chosen in the Model step is used, with a warning) |
| `textbook` | `{name, params}`: a textbook model (Haldane, Kane-Mele, ...) |
| `wannier_run` | a Wannier run's job id (server) |
| `model_job` | a model job's id (server) |
| `project` | `current`: the project's model (server) |
| `modifiers` | model modifiers applied first (fields, strain, ...; on the server use *Modify model*) |
| `model_sha256` | SHA-256 of the model the recipe was made with; a JSON model is hashed by content: the parsed JSON written with sorted keys, no spaces and non-ASCII characters as they are, in UTF-8 (Python: `json.dumps(model, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")` - Γ, not `\u0393`); another model gives a warning |

Exactly one of `model`, `textbook`, `wannier_run`, `model_job`, `project`.

<!-- fields: properties.calculation -->
| `calculations[].` | Meaning |
| --- | --- |
| `calculator` | the calculator's id (table below) |
| `engine` | `native`, `wannierberri` or `postw90`: one of the calculator's |
| `inputs` | the calculator's inputs; missing ones take the defaults, inputs the engine does not use give a warning |
| `note` | free text, kept with the result |
| `check` | one check or a list (below) |

<!-- fields: properties.check -->
| `check.` | Meaning |
| --- | --- |
| `quantity` | a path into the result's data: `sigma`, `edges.gap`, `masses.0`, `symmetry_check.forbidden_max` |
| `at` | optional `{axis: value}`, e.g. `{efermi: 0}`: the nearest grid point, which must lie on the grid |
| `value` | the expected number |
| `rel`, `abs` | exactly one: the tolerance |
| `kind` | `regression` (this code's own number), `validation` (another code, engine, experiment or paper) or `symmetry` (a symmetry-forbidden component must stay below `abs`) |
| `source` | where the value comes from (required for `validation`) |

A failed check does not fail the run: the result is kept with the check marked failed, and the next calculation runs.

**Validation or regression.** Both kinds give a value and a tolerance (± `abs` or `rel`) and pass the same way; the
`kind` says where the value comes from, and so what a failure means:

- `regression`: a number this code produced before (a PRAYOGA version, an engine version). A failure means the
  result changed - a bug, or an intended change whose reference must be updated.
- `validation`: a number from outside - another code, an engine's own report, an experiment or a paper - so
  `source` is required. A failure means the result no longer agrees with that outside number. Example: the SKFitter
  recipe test on SKFitter's MnTe example checks the fit's errors against SKFitter's published report
  (`errors_meV.rmse` 71.64 ± 1 meV, source `SKFitter 1.1.4, examples/mnte/reference/mnte_report.json`), and the
  model's band gap, which only this code computes, as `regression` (1.4316 ± 0.05 eV).

The SKFitter recipe also allows a one-sided bound for a `validation` check, `max: <number>` in place of `value` and
the tolerance: the result passes at or below it, so a better fit never fails a published bound.

<!-- fields: properties.calculators -->
| Calculator | Family | Engines |
| --- | --- | --- |
| `electronic.bands` | electronic | native, postw90 |
| `electronic.dos` | electronic | native, postw90 |
| `electronic.fermi_lines` | electronic | native, postw90 |
| `electronic.edges` | electronic | native |
| `electronic.masses` | electronic | native |
| `electronic.compare` | electronic | native |
| `geometric.berry_curvature` | geometric | native, wannierberri, postw90 |
| `geometric.spin_berry` | geometric | native, wannierberri, postw90 |
| `geometric.ahc` | geometric | native, wannierberri, postw90 |
| `geometric.shc` | geometric | native, wannierberri, postw90 |
| `geometric.wilson` | geometric | native |
| `geometric.chern` | geometric | native |
| `boltzmann.transport` | boltzmann | native, postw90 |
| `boltzmann.hopping` | boltzmann | native |
| `optical.kubo` | optical | postw90 |

The inputs of each calculator, their defaults and when to use which engine are in the Properties guide and in
[PROPERTIES.md](../PROPERTIES.md). A recipe exported by PRAYOGA is *normalised*: the engine and every input it uses
are written out, so a later change of a default cannot change what it means. Running chosen calculations only
(`--only`, *Queue selected*), completing a recipe over several runs and the server's endpoints:
[PROPERTIES_RECIPES.md](../PROPERTIES_RECIPES.md).

## SKFitter recipe (`prayoga-skfitter-recipe`, version 1)

One Slater-Koster fit: the DFT data it reads, the model and fit set-up with **skfitter.toml's names** (SKFitter's
own configuration file, so a `skfitter.toml` converts key by key), where the fit starts and checks of its result.
Every Slater-Koster illustrative project has one (`examples/skfitter/<id>/skfitter_recipe.yaml`); this is
Graphene-on-hBN's, shortened:

```yaml
format: prayoga-skfitter-recipe
version: 1
name: Graphene-on-hBN
seed: graphene_hbn
source:
  code: espresso
  files: {xml: qe_bands.xml, bands_in: qe_bands.in, scf: qe_scf.out, projwfc: qe_projwfc_up}
model:
  orbitals: {B: [pz], N: [pz], C: [pz]}
  bands_below: 2
  bands_above: 2
  neighbours: 3
  overlap: true
  model_states_only: true
fit:
  method: ls
  starts: 8
  fermi_weight: 10.0
  fermi_window: 1.0
  symmetry_weight: 10.0
start:
  set: harrison
checks:
- {quantity: errors_meV.rmse, value: 74.11, abs: 11.12, kind: regression, source: reference fit}
- {quantity: edges_eV.tb.gap, value: 0.033, abs: 0.05, kind: regression, source: reference fit}
```

<!-- fields: skfitter -->
| Field | Meaning |
| --- | --- |
| `format`, `version` | `prayoga-skfitter-recipe`, 1 |
| `name`, `description` | shown with the fit |
| `seed` | the fit's file names (`<seed>_fit.json`, `<seed>_model.json`); default: from the name |
| `source` | the DFT data (below) |
| `model` | the model, skfitter.toml's `[model]` keys (below); the ones left out take SKFitter's defaults |
| `fit` | the optimiser, skfitter.toml's `[fit]` keys (below) |
| `start` | where the fit starts (below); default: the parameter set `harrison` |
| `checks` | a list of checks of the fit's numbers (below) |
| `model_sha256` | the fitted model this recipe made (written by an export): what a Properties recipe's `source.model_sha256` names - the content hash above, which for a fitted model is also the plain SHA-256 of its file (`sha256sum`, `Get-FileHash`); a run that makes another model gets a note |

<!-- fields: skfitter.source -->
| `source.` | Meaning |
| --- | --- |
| `code` | `espresso` or `vasp` |
| `files` | the DFT files by skfitter.toml's `[dft]` keys, relative to the recipe: `xml` (required), `bands_in`, `scf`, `projwfc` for Quantum ESPRESSO; `vasprun`, `kpoints` for VASP; gzipped files are read too |
| `project` | `true`: this project's DFT run (the web app; a recipe naming files is converted to it, with a note) - exactly one of `files` and `project` |
| `sha256` | optional, per file: the SHA-256 of the file's content (gzipped files unpacked, line ends read as LF, so a Windows copy with CRLF is the same file); another file gives a warning |
| `extra` | band data off the k-path (skfitter.toml's `[dft.extra]`): `xml`, `bands_in`, `projwfc`, `spin`, `weight`, `holdout`, `seed` |
| `spin` | the DFT spin texture (`[dft] spin`): the bands.x spin file, or `true` (VASP, and with `project`) |

<!-- fields: skfitter.model -->
| `model.` | Set-up name | Meaning |
| --- | --- | --- |
| `orbitals` | `orbital_config` | orbitals per element (and extra site) |
| `magnetic_orbitals` | `magnetic_orbitals` | families with an exchange splitting |
| `bands_below`, `bands_above` | `n_bands_below`, `n_bands_above` | DFT bands fitted below / above E_F (defaults 4, 4) |
| `neighbours`, `neighbors` | `n_neighbors` | neighbour shells (default 3) |
| `hopping` | `hopping_mode` | `decay` (default) or `shell` |
| `soc` | `include_soc` | spin-orbit coupling |
| `overlap` | `non_orthogonal` | fit overlap integrals |
| `electrons` | `tb_nelect` | electrons of the model (default: from the DFT run) |
| `fit_eta`, `eta` | `fit_eta`, `fixed_eta` | fit the distance exponent η, or keep it at `eta` (2.5) |
| `symprec` | `symprec` | symmetry tolerance |
| `model_states_only` | `model_states_only` | fit only DFT states of the model's orbitals |
| `scissor` | `scissor` | shift of the DFT conduction bands, eV |
| `onsite_mixing` | `onsite_mixing` | elements with symmetry-allowed on-site mixing |
| `soc_orbitals` | `soc_orbitals` | which families carry λ |
| `extra_sites` | `extra_sites` | basis sites that are not atoms |
| `site_classes` | `site_classes` | `structure` or `magnetic` |
| `exchange` | `exchange` | `global`, `class` or `stoner` |
| `moment_tol` | `moment_tol` | μB: moments closer than this are one class |
| `site_moments` | `site_moments` | moments per atom (μB) |
| `stoner_orbitals` | `stoner_orbitals` | families that follow the Stoner rule |

<!-- fields: skfitter.fit -->
| `fit.` | Set-up name | Meaning |
| --- | --- | --- |
| `method` | `method` | `ls` (default) or `de` |
| `starts` | `n_starts` | least-squares starts (default 8) |
| `seed` | `seed` | random seed (default 0) |
| `maxiter`, `popsize` | `maxiter`, `popsize` | differential evolution |
| `refine`, `refine_max_nfev` | `refine`, `refine_max_nfev` | the least-squares polish and its evaluations (default 300) |
| `k_stride` | `k_stride` | every n-th k-point |
| `fermi_weight`, `fermi_window` | `fermi_weight`, `fermi_window` | weight the bands near E_F (on when the weight is above 1, as in skfitter.toml) |
| `symmetry_weight`, `symmetry_width` | `symmetry_weight`, `symmetry_width` | weight the high-symmetry points (on above 1) |
| `gap_weight`, `gap_scale`, `gap_min`, `gap_max`, `gap_window` | the same | weight the gaps near E_F |
| `spin_weight`, `spin_window`, `spin_scale` | the same | weight the spin texture |
| `tolerance`, `overlap_floor` | the same | convergence tolerance; the smallest eigenvalue S(k) may reach |
| `workers` | `workers` | processes, command line only |

<!-- fields: skfitter.start -->
| `start.` | Meaning |
| --- | --- |
| `set` | a parameter set: `harrison`, `nist`, `dftb-...`, or `default` (the model's defaults and DFT band centres) |
| `parameters` | a previous fit (a `<seed>_fit.json`) embedded: the fit starts from its values (an export embeds the fit's own) |
| `from` | the same from a file, relative to the recipe - exactly one of `parameters` and `from` |
| `sha256` | of those parameters; others give a warning |
| `initial`, `bounds`, `fix` | per parameter: a start, `[lower, upper]`, a fixed value (skfitter.toml's `[fit.initial]` / `[fit.bounds]` / `[fit.fix]`) |

<!-- fields: skfitter.quantities -->
| A check's `quantity` | The fit's number |
| --- | --- |
| `errors_meV.rmse` | RMSE of all fitted bands, meV |
| `errors_meV.symmetry_points` | at the high-symmetry points |
| `errors_meV.near_fermi` | within the fit's Fermi window |
| `errors_meV.near_fermi_1eV` | within ±1 eV of E_F |
| `edges_eV.dft.vbm`, `edges_eV.dft.cbm`, `edges_eV.dft.gap` | DFT's highest level at or below E_F, lowest above it, and the gap, on the path |
| `edges_eV.tb.vbm`, `edges_eV.tb.cbm`, `edges_eV.tb.gap` | the same for the model |
| `gaps_near_fermi_rms_meV` | RMS error of the gaps near E_F |
| `n_params` | number of fitted parameters |
| `at_bounds` | parameters that ended at a bound |

A check is the Properties recipe's (value ± `abs` or `rel`, `kind`, `source`), plus a one-sided `max` for
`validation` checks: `{quantity: errors_meV.rmse, max: 150, kind: validation, source: ...}` passes at or below 150.

### Example: MnTe-Altermagnet (VASP files, a magnetic model)

The illustrative project **MnTe-Altermagnet** as a recipe (`examples/skfitter/MnTe-altermagnet/skfitter_recipe.yaml`,
shortened): VASP files named with their SHA-256, Mn d with an exchange splitting (the two Mn get opposite signs from
the run's moments), Mn s started high with its own bounds, and checks from the reference fit.

```yaml
format: prayoga-skfitter-recipe
version: 1
name: MnTe-Altermagnet
seed: mnte
source:
  code: vasp
  files: {vasprun: vasprun.xml.gz, kpoints: KPOINTS}
  sha256: {vasprun: 63d03a7f05a1..., kpoints: f4a39b932bc8...}
model:
  orbitals: {Mn: [s, d], Te: [p]}
  magnetic_orbitals: {Mn: [d]}
  bands_below: 22
  bands_above: 8
  neighbours: 3
  fit_eta: false
  eta: 2.5
fit: {method: ls, starts: 8}
start:
  set: harrison
  initial: {e_orbit0_Mn_s: 6.0, delta_spin_Mn_d: 4.0}
  bounds: {e_orbit0_Mn_s: [3.0, 12.0], delta_spin_Mn_d: [0.0, 8.0]}
checks:
- {quantity: errors_meV.rmse, value: 137.57, abs: 20.64, kind: regression, source: reference fit}
- {quantity: edges_eV.dft.gap, value: 1.2443, abs: 0.001, kind: regression, source: the DFT data}
```

### The rules: `source`, `checks`, `model_sha256`

- **`source`**: exactly one of `files` (from a terminal: the DFT files next to the recipe) and `project: true` (the web
  app: this project's DFT run; a recipe naming files is converted to it, with a note). `sha256` per file is optional;
  a file with another content gives a warning, not an error - the fit runs.
- **`checks`**: each compares one of the fit's numbers (the table above) with `value` ± `abs` (or `rel`), or with a
  one-sided `max`; `kind` says what it is - `regression` (the same as a reference fit, within the tolerance) or
  `validation` (good enough for its purpose) - and `source` where the expected number comes from. A failed check is
  reported beside the fit; it does not stop it.
- **`model_sha256`**: written by an export (*Download the recipe*, `python -m prayoga_sk.recipe export`): the SHA-256
  of the model file the fit made. A Properties recipe names that model by `source.model_sha256`. A run that makes a
  model with another SHA-256 (another machine, another SKFitter release) gets a note, and a Properties recipe naming
  the old one warns and still runs.

On the web: **Tight Binding** → step 2 → *SKFitter recipe: load, check, run* → open the file (or a `skfitter.toml`)
→ Check → *Fill the set-up form* or *Run the recipe*; the result step shows the checks and *Download the recipe*.
From a terminal:

```
python -m prayoga_sk.recipe check skfitter_recipe.yaml
python -m prayoga_sk.recipe run skfitter_recipe.yaml --out out/
python -m prayoga_sk.recipe from-toml skfitter.toml > skfitter_recipe.yaml
python -m prayoga_sk.recipe export out/ --checks > skfitter_recipe_fitted.yaml
```

A recipe downloaded from the web names the project's DFT run (`source: {project: true}`): put the file names in
`source.files` to run it from a terminal.

### The chain QE → SKFitter → Properties: Graphene-on-hBN

1. The Quantum ESPRESSO recipe `graphene_hbn` (ready-made in the DFT module) made the DFT files of the illustrative
   project **Graphene-on-hBN**;
2. its SKFitter recipe (`examples/skfitter/graphene-on-hbn/skfitter_recipe.yaml`) names those files by SHA-256 and
   records the model it made (`model_sha256`);
3. the Properties recipe of **props-graphene-on-hbn** names that model (`source.model_sha256`) and checks its Chern
   numbers (C = 0, valley Chern −0.72).

A rerun of the fit on another machine or with another SKFitter release makes a model with another SHA-256: the
Properties recipe then warns and runs, and its checks still pass (`tests/test_recipe_chain.py`).

## Tight-binding fit set-up (SKFitter)

A Slater-Koster fit is set up in the web app's four steps (see [SKFITTER_WEB.md](../SKFITTER_WEB.md)); the set-up is
stored with the project and in each fit's results, and the illustrative projects keep it in `example.json` (`cfg` and
`opts`) - SKFitter's workflow names, which the SKFitter recipe's tables above map to skfitter.toml's. Unknown keys are
refused by name.

<!-- fields: skfitter.setup -->
| Set-up (`cfg`) | Meaning |
| --- | --- |
| `orbital_config` | orbitals per element (and per extra site): `{B: [pz], N: [pz]}`, families `s`, `p`, `d`, `f` or subshells (`d_t2g`, `d_eg`, ...) |
| `magnetic_orbitals` | per element, the families that carry an exchange splitting |
| `n_bands_below`, `n_bands_above` | DFT bands fitted below and above E_F |
| `n_neighbors` | neighbour shells with hoppings (1-16) |
| `symprec` | symmetry tolerance (Å) |
| `fit_eta`, `fixed_eta` | fit the distance exponent η of the hoppings, or keep it at `fixed_eta` |
| `hopping_mode` | `decay` (one integral per bond type, scaled by distance) or `shell` (one per neighbour shell) |
| `include_soc` | spin-orbit coupling (λ per family) |
| `soc_orbitals` | which families or subshells carry λ |
| `non_orthogonal` | fit overlap integrals too |
| `model_states_only` | fit only DFT states the model's orbitals project on |
| `tb_nelect` | electrons of the model (default: from the DFT run) |
| `scissor` | shift of the DFT conduction bands, eV |
| `onsite_mixing` | elements whose on-site terms may mix orbitals their site symmetry allows |
| `extra_sites` | basis sites that are not atoms (a vacancy orbital): `{X: [[f1, f2, f3]]}` |
| `site_classes` | `structure` (classes from the crystal) or `magnetic` (the moments too) |
| `exchange` | `global` (one Δ per family), `class` (one per site class) or `stoner` (Δ = I × \|m\| per class) |
| `moment_tol` | μB: moments closer than this are one class |
| `site_moments` | moments per atom (μB) when the DFT run does not give them |
| `stoner_orbitals` | the families that follow the Stoner rule |
| `extra_kpoints` | off-path k-points from a second bands run: `{weight, holdout, seed}`; `null`: read and checked, not fitted |
| `spin_texture` | fit the DFT spin texture too (needs its files and spin-orbit coupling) |

<!-- fields: skfitter.options -->
| Fit options (`opts`) | Meaning |
| --- | --- |
| `method` | `ls` (least squares from several starts) or `de` (differential evolution) |
| `n_starts` | least-squares starts |
| `maxiter`, `popsize` | differential evolution: generations, population |
| `refine`, `refine_max_nfev` | polish the best result with least squares, and its evaluations |
| `k_stride` | use every n-th k-point |
| `seed` | random seed |
| `add_weight_at_symmetry_points`, `symmetry_weight`, `symmetry_width` | weight the high-symmetry k-points |
| `add_weight_at_fermi_bands`, `fermi_weight`, `fermi_window` | weight the bands near E_F |
| `gap_weight`, `gap_scale`, `gap_min`, `gap_max`, `gap_window` | weight the gaps near E_F |
| `spin_weight`, `spin_window`, `spin_scale` | weight the spin texture |
| `tolerance` | convergence tolerance |
| `overlap_floor` | non-orthogonal fits: the smallest eigenvalue S(k) may reach |

The plan's limits (starts, evaluations, model size, differential evolution) apply on the server.

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
