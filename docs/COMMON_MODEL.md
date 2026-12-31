# The common model type (`prayoga_tb`)

Every PRAYOGA module that makes or uses a tight-binding model works with the same interface, so a model from
any source works in any module. Today: SKFitter fits and Wannier90 models in NEGF Transport. Next: field and
gap modifiers (phase M2), the Properties module (M3) and the Wannier module (W1–W4); see the Wannier and
Properties module design notes.

```python
from prayoga_tb import load_model, check_model

model = load_model("graphene_model.json")    # any model file (also .json.gz)
model.kind                                    # "sk", "wannier", "upload", "tb"
model.bloch(k_cart)                           # H(k); bloch(k, overlap=True) gives S(k)
model.onsite(i), model.hopping(i, j, d_vec)   # real-space blocks; model.bonds lists every (i, j, R, d_vec)
model.orbital_labels(i), model.orbital_info(i), model.orbital_centres(i)
model.supercell([2, 1, 1])
numbers = model.to_tb_model()                 # an SK model written out as numbers (kind "sk")
check_model(model)                            # [] when the model is consistent
```

## Two classes, one interface

| Class | File format | What it holds |
| --- | --- | --- |
| `SKModel` (`prayoga_tb/sk.py`) | `prayoga-sk-model` v1 | An SKFitter fit with its parameters; blocks come from SKFitter's own code. Stays parameterised so NEGF can change hoppings with bond length (strain). Needs the `skfitter` module. |
| `TBModel` (`prayoga_tb/model.py`) | `prayoga-tb-model` v2 | Numbers only: on-site and hopping blocks, optional overlap blocks, a centre per orbital. Wannier90 models, SK models written out, uploads. numpy only. |

The interface (`prayoga_tb.protocol.TightBindingModel`): `kind`, `lattice`, `species`, `frac_coords`,
`site_orbitals`, `n_sites`, `cart_coords`, `norbs(i)`, `orbital_labels(i)`, `orbital_info(i)` (label, angular
momentum `l`, spin), `orbital_centres(i)`, `onsite(i)`, `hopping(i, j, d_vec, overlap=False)`, `bonds`, `reach`,
`bloch(k, overlap=False)`, `supercell(matrix)`, `spinful`, `soc`, `is_magnetic`, `non_orthogonal`, `efermi`,
`source`, `provenance`, `n_neighbors`, `to_tb_model()`, `to_dict()`, `save(path)`.

## Conventions

* Energies in eV with E_F = 0 (`efermi` is the DFT Fermi energy that was subtracted); lengths in Å.
* A spinful site lists all spin-up orbitals, then all spin-down orbitals.
* Hopping (i, j, R) = ⟨i, cell 0 | H | j, cell R⟩; bond vector d = r_j + R·lattice − r_i; `bloch` uses the
  phases exp(i k·d) (site positions).
* Orbital centres: SK orbitals sit on their atom; a Wannier function keeps its own Wannier centre (an offset from
  the site it is assigned to). The centres will set the Peierls phases (M2) and the Bloch convention of the
  Berry-phase properties (M3).
* Non-orthogonal models: the on-site overlap is the identity; overlap hopping blocks share the bonds of H.

## `prayoga-tb-model` version 2

Version 2 keeps every field of version 1 (both are read) and adds:

* `kind` (always written); `orbitals`: per site `labels`, `l` (null when unknown) and centre `offsets` (Å);
* `overlap.hoppings` for non-orthogonal models (`settings.non_orthogonal` true);
* `provenance`: the steps that made the model, oldest first (e.g. `wannier90` → `model from Wannier90 files`;
  `skfitter fit` → `written out as numbers`; `supercell`);
* `quality`: a summary of the model's quality report (filled by the Wannier module later);
* `matrices`: reserved for the spin and position operators (Wannier phase W4); written empty, refused if filled.
* `modifiers`: written empty. A modified model is saved in its own format, `prayoga-modified-model` (the base
  model's file plus the list of modifiers), so a program that does not know modifiers refuses it instead of
  silently dropping them.

A model's hash in NEGF results (`model_summary`) is taken over `to_dict()`, so a version 1 Wannier model file
loaded now gets a different hash than before; the hash is informational only.

## Modifiers: fields and gap changes (phase M2a)

A modifier changes a model without touching the base model; the modified model offers the same interface, so
NEGF Transport (and later Properties) use it as any model.

```python
from prayoga_tb import apply, sublattice_mass
m = apply(model, [{"kind": "zeeman", "B": [0, 0, 10]}])                  # tesla
m = apply(model, sublattice_mass(0.2, [0], [1]))                         # +0.1 / -0.1 eV on two sublattices
m = apply(model, [{"kind": "onsite_shift", "shift": 0.05, "element": "Mo", "orbitals": ["dz2"]}])
m = apply(model, [{"kind": "scissor", "delta": 0.5}])                    # conduction bands up by 0.5 eV
m.save("mos2_B10_model.json")    # prayoga-modified-model v1: base model + modifiers, applied again on load
```

| Kind | What it does |
| --- | --- |
| `spinful` | Doubles the basis for spin (added automatically before a spin Zeeman term). |
| `onsite_shift` | Adds `shift` (eV) to the selected orbitals: `element`, `sites`, `orbitals` (labels), `l`, `spin`. |
| `zeeman` | `B` = [Bx, By, Bz] in tesla: spin (g μ_B/2) B·σ (`g` default 2.0023) and orbit μ_B L·B for atomic orbitals (SKFitter's L matrices, the same as its λ L·S). Wannier functions have no L (warning); spinor Wannier functions count as pure spin up/down for the spin term (exact matrices need `.spn`, phase W4). The orbital motion in B (Peierls phases, Landau levels) is a device-level field of NEGF Transport (spec `field`, see negf/README.md). |
| `scissor` | Conduction states (above mid-gap) shifted by `delta`: H + δ S P_c S on a uniform `mesh` (default 8 per direction, 18 for a 2D material), back to real space with minimal-image hoppings. Exact on the mesh; the error between mesh points is recorded (`max_error_meV`, warning above 5 meV). Needs a gap; the result is numbers only. |

Spin along z stays a good quantum number (`conserves_sz`, used by NEGF for spin-resolved transmission) only when
no term turns spins away from z.

## Band edges and field sweeps (`prayoga_tb.bands`)

```python
from prayoga_tb import bands as B
B.band_edges(m)            # VBM, CBM, gap (direct / indirect), smallest direct gap, their k and spins
B.valley_edges(m, {"K": [2/3, 1/3, 0], "K'": [1/3, 2/3, 0]})       # edges and spin-split levels per valley
B.bands(m, path, window=(-0.5, 0.5))                                 # bands along a path, zoomed on the edges
s = B.field_sweep(m, [0, 2, 4, 6, 8, 10], direction="out-of-plane", valleys=...)   # or "in-plane", [x, y, z]
r = B.direction_sweep(m, 10.0, angles=range(0, 91, 15))             # theta from the normal: 0 out, 90 in plane
s["slopes"]                # dE/dB (meV/T) and g = slope / mu_B for every edge and gap
B.write_csv(s["rows"], "gap_vs_B.csv")
```

For a 2D material (no hoppings along one lattice direction) k is searched in the plane and "out-of-plane" is the
layer normal; for a 3D crystal it is z. The valence count comes from the model without the field and stays fixed
through a sweep. The same from the command line (the web pages of phase M2c draw them: NEGF Transport, step 1,
"Band edges"):

```bash
python -m prayoga_tb field textbook:mos2 --B 0,2,4,6,8,10 --csv gap_vs_B.csv     # valleys K, K' by default
python -m prayoga_tb field my_model.json --B 0,5,10 --direction in-plane --valley "K=2/3,1/3,0"
python -m prayoga_tb angle my_model.json --B 10 --angles 0,15,30,45,60,75,90
python -m prayoga_tb edges my_model.json --modify mods.json
```

For a hexagonal 2D lattice `suggest_valleys(model)` gives K and K' (60° and 120° cells) and the default band path is
Γ-M-K-Γ-K'.

### One request, one JSON answer (`prayoga_tb.analysis`, phase M2c)

The web job `negf.band_edges` (and scripts) send one request and get plain lists back:

```python
from prayoga_tb.analysis import analyse
analyse(model, {"analysis": "field", "sweep": {"B_min": 0, "B_max": 10, "n": 6, "direction": "in-plane"}})
analyse(model, {"analysis": "angle", "B": 10, "angles": {"min": 0, "max": 90, "n": 7, "phi": 0}})
analyse(model, {"analysis": "edges", "B": [0, 0, 10], "valleys": "auto"})
analyse(model, {"analysis": "bands", "B": [0, 0, 50], "window": 0.3})   # bands zoomed on the edges, with / without B
```

Valleys: `"auto"` (K, K' of a hexagonal lattice), `{}` or `{name: k_frac}`; a point that is not a valley of the
model is left out with a warning. The web job `negf.modify` applies a list of modifiers to an uploaded or built model
and saves the `prayoga-modified-model` file (the web page applies them to the model as built, so a new set replaces
the old one).

SKFitter's set-up has its own `scissor` (eV): the DFT conduction bands are moved before fitting (the fit then
reproduces the corrected gap); an SK model made from such a fit records it as `source.dft_scissor_eV`.

`prayoga_tb.textbook` holds small models for teaching and tests: monolayer MoS2 in the three-band model of Liu
et al. (2013) - out of plane its valence-band top moves with g = ±3 in the two valleys and the conduction band
splits with g = ±1, so the gap changes with g = −4 / +2 per valley; in plane the valence band stays put (spins
locked out of plane) - and a single atom with λ L·S (Landé factors).

## Where things moved (October 2026)

* `prayoga_negf.model.SKModel` → `prayoga_tb.sk.SKModel` (re-exported by `prayoga_negf.model` and `prayoga_negf`).
* `prayoga_negf.wannier.TBModel` → `prayoga_tb.model.TBModel` (re-exported by `prayoga_negf.wannier`);
  `from_wannier` stays in `prayoga_negf.wannier` until the Wannier module (W1).
* NEGF Transport, its jobs and the web server read model files with `prayoga_tb.load_model`.

Tests: `tests/test_tb_model.py` (the common model), `tests/test_tb_modifiers.py` (modifiers, band edges),
`tests/test_tb_analysis.py` (requests), `tests/test_skfitter_scissor.py`, `server/tests/test_negf_model_tools.py`.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
