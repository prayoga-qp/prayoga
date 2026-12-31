# NEGF Transport (`prayoga_negf`)

Quantum transport with non-equilibrium Green's functions on Slater-Koster models fitted with SKFitter.
Kwant is the solver; this package turns a saved fit into Kwant systems and computes transport.
Design: the "PRAYOGA: Self-consistent NEGF transport (SK + Kwant)" design doc; status below.

## Status: Phase 0 (core)

| Piece | File | State |
| --- | --- | --- |
| Model from a saved fit (`<seed>_model.json`) | `prayoga_tb/sk.py` (re-exported by `model.py`), `sources.py` | done |
| Real-space blocks with SKFitter's own code (s, s*, p, d, f; SOC; exchange; η; overlaps) | `prayoga_tb/sk.py` | done |
| Supercells (choose ribbon edges, slabs) | `SKModel.supercell` | done |
| Kwant lattice, bulk system, two-lead devices, potential parameter `V` | `system.py` | done |
| Non-orthogonal fits: H − E·S through the `E_S` parameter | `system.py`, `observables.py` | done |
| T(E), open channels, conductance | `observables.py` | done |
| Acceptance tests (all 11 illustrative projects, bulk bands to 1e-8 eV; ribbons) | `tests/test_negf_core.py` | passing |

## Status: Phase 1 (transport core) and the web platform

| Piece | File | State |
| --- | --- | --- |
| Lead self-energies computed once, reused (with lead bias shifts) | `leads.py` | done |
| T(E) through cached leads (Green's function) | `observables.transmission_cached` | done |
| Spin-resolved T for collinear magnets (spin conservation law) | `system.device`, `observables.transmission(spin=True)` | done |
| LDOS per site (kwant.ldos; non-orthogonal fits: Mulliken LDOS from rgf.py) | `observables.ldos` | done |
| Landauer I–V: rigid band, or linear potential drop (not self-consistent) | `observables.iv_curve` | done |
| Jobs layer: spec validation, device size for plan limits, results folder | `jobs.py`, `python -m prayoga_negf` | done |
| Tests (`tests/test_negf_phase1.py`, 12) | | passing |
| Web platform: NEGF Transport projects (model from a fit, device builder with live view, T(E) / I–V / LDOS jobs) | `server/prayoga_server/products/negf.py`, `api/negf.py`, `web/src/pages/negf/` | done (`server/tests/test_negf_web.py`) |
| Kwant + MUMPS in the server image | `server/Dockerfile` stage `kwant`, `packaging/negf_wheels/build_kwant_debian.sh` | done |
| Phase 2: self-consistent NEGF–Poisson (RGF density on a complex contour + bias window, finite-difference Poisson with gates and dielectrics, Anderson mixing; `scf` and `scf_iv` jobs; web step "Gates") | `rgf.py`, `density.py`, `poisson.py`, `scf.py`, `scf_jobs.py` | done (`tests/test_negf_phase2.py`, 10) |
| Non-orthogonal fits everywhere (patch P1 in the wrapper): overlap S in the RGF (z S − H, potentials as (uS + Su)/2), Mulliken densities and LDOS incl. the overlap with the leads, linear-drop I–V, self-consistency, Hubbard U | `rgf.py`, `density.py`, `observables.py`, `hubbard.py` | done (`tests/test_negf_overlap.py`, 7) |
| Wannier90 models: `_hr.dat` (+ spin down) with `.wout` or `.win` + `_centres.xyz`, optional `_wsvec.dat`; no spin / collinear / spinor (order detected); functions grouped on their nearest atoms; E_F shift, hopping cutoff and range; supercells; lead length checked against the longest hopping; warning when a centre is far from every atom (more than half the shortest atom–atom distance) | `wannier.py` (`from_wannier`; the model is `prayoga_tb.TBModel`, each function keeps its own centre) | done (`tests/test_negf_wannier.py`, 7, synthetic; `tests/test_negf_wannier_real.py`, 6, real Wannier90 output for Si and Bi with SOC from the TBmodels samples in `tests/data/wannier90`) |
| Phase 2c: mean-field Hubbard U (collinear; per-element U; leads solved first as the periodic ribbon with k-points; staggered / ferro / random start; spin-resolved T(E) and I–V) | `hubbard.py`, `scf.py` | done (`tests/test_negf_hubbard.py`, 7) |
| Fields (M2b): magnetic field as Peierls phases between orbital centres in the device **and** the leads (gauge depending only on the coordinates across the transport direction, so leads stay periodic; overlaps take the same phases), spin and orbital Zeeman terms (prayoga_tb modifiers), uniform electric field across the device; spec `field` {B (T), E (V/Å), peierls, zeeman, orbital_zeeman, g} for every calculation; `field_sweep` (T(B, E) map, one system per field) and `lead_bands` (ribbon bands in the field) | `system.py` (`Field`), `jobs.py`, `observables.lead_bands` | done (`tests/test_negf_fields.py`, 11: Landau levels at √(2n eħ v_F² B), quantum Hall plateaus 1, 3, 5, flux quantum per hexagon invisible, gauge-origin invariance, lead modes in any field direction, non-orthogonal, electric-field on-site energies, Zeeman spin-resolved T, jobs) |
| Fields and model tools on the web (M2c): calculation step "Fields" block (B, E, Peierls / Zeeman switches, g) for every calculation, T(B, E) map (heat map + T(E) at one field) and lead-band calculations; model step "Band edges" (edges and valley edges at a field, band zoom with and without the field, gap vs \|B\| out of plane / in plane with g factors, gap vs field angle; CSV download) and "Modify model" (Zeeman, sublattice mass, on-site shift, scissor; applied to the model as built, Reset); jobs `negf.field_sweep`, `negf.lead_bands`, `negf.modify`, `negf.band_edges`; plan limit `negf.max_field_points` | `server/prayoga_server/products/negf.py`, `prayoga_tb/analysis.py`, `web/src/lib/fields.ts`, `web/src/pages/negf/{FieldsBlock,ModelTools}.tsx` | done (`server/tests/test_negf_model_tools.py`, 8; `tests/test_tb_analysis.py`, 3; `web/src/lib/fields.test.ts`, 9; NegfSteps tests) |

Energies exactly on a flat band (a zigzag edge band, or a flat Landau level such as E = 0 of graphene in a field)
are evaluated slightly above (up to 0.1 meV) when Kwant cannot find the lead modes there; at E = 0 exactly Kwant may
also count no open channel on a flat Landau level (T = 0 at that one energy) - an energy grid that steps over 0
(an even number of points on a symmetric range) avoids it.

Example specs: `negf/examples/specs/*.json` (fields: `quantum_hall_field_sweep.json`, `ribbon_landau_bands.json`), e.g. `python -m prayoga_negf negf/examples/specs/zigzag_transmission.json`, or the self-consistent `gated_ribbon_scf.json` (a finger gate under a zigzag ribbon) and `gated_ribbon_scf_iv.json`.

## Try it

```
pip install ".[negf]"                  # Kwant 1.5 (see the note below)
python negf/examples/graphene_ribbon_transmission.py
python negf/examples/graphene_ribbon_transmission.py --project <SKFitter project folder> --seed <seed>
python -m pytest tests/test_negf_core.py
```

```python
from prayoga_negf import SKModel
from prayoga_negf.sources import model_from_project
from prayoga_negf.system import device
from prayoga_negf.observables import transmission

model = model_from_project("my_skfitter_project", "graphene")   # writes graphene_model.json once
ribbon = model.supercell([[1, 2, 0], [1, 0, 0], [0, 0, 1]])     # graphene: armchair edges (rows = new cell)
fsyst = device(ribbon, transport_axis=0, length=6, cells={1: 8, 2: 1})[0].finalized()
T, channels = transmission(fsyst, ribbon, [-0.5, 0.0, 0.5])
```

Units: eV relative to E_F of the DFT run, Å. Orbitals on a site: SKFitter's order; with spin, all spin-up first.

## Installing Kwant 1.5.0

PyPI has only the source of Kwant 1.5.0 and tinyarray (a compiler is needed, and Kwant's shipped C code does not
compile against NumPy 2). Use the wheels from the **Build NEGF wheels (Kwant + MUMPS)** workflow instead
(`.github/workflows/negf-wheels.yml`: a run's downloads, or the GitHub release it publishes - docs/RELEASING.md,
"NEGF wheels"). They include MUMPS and need no compiler:

```
pip install --no-index --find-links <unzipped artifact folder> kwant tinyarray
python packaging/negf_wheels/smoke_test.py --require-mumps
```

Building from source yourself: `packaging/negf_wheels/prepare_sources.py` (Kwant patched to run Cython 3, with a
`pyproject.toml`), then `pip wheel` on `build/negf-src/kwant-1.5.0` (needs a C compiler; MUMPS through
`packaging/negf_wheels/mumps_env.py`, otherwise Kwant falls back to SciPy's slower solver).
