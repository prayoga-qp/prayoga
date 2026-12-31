# prayoga-core: the PRAYOGA computing core

`prayoga-core` packages the science code of PRAYOGA (Platform for Research and Academia: Yoga of Gyana and Application):
the modules the web server's workers run, importable on their own from Python. PRAYOGA has no desktop programs: it is
the web app (`server/`, `web/`) and this package.

| Import | Folder | What it is |
| --- | --- | --- |
| `skfitter` | (dependency) | SKFitter 1.1.5, the Slater-Koster engine, installed from PyPI (`skfitter.workflow`, `skfitter.structure`, `skfitter.core`, `skfitter.params`) |
| `skfitter_references` | `skfitter/skfitter_references/` | SKFitter's references (.bib) for the web pages |
| `prayoga_core` | `core/prayoga_core/` | Small shared pieces: the bibtex reader (`prayoga_core.references`), the recipes' checks (`prayoga_core.checks`) |
| `prayoga_dft` | `dft/prayoga_dft/` | Quantum ESPRESSO: recipes (`qe`, ready-made ones in `qe_recipes/`, see [QE_RECIPES.md](QE_RECIPES.md)), the pseudopotential library (`qe_library`), the runner (`qe_run`), structures (`qe_structure`), a recipe's physics (`qe_edit`), results and defects |
| `prayoga_tb` | `tb/prayoga_tb/` | The common tight-binding model type of every module: `load_model` (any model file), `SKModel` (an SKFitter fit), `TBModel` (numbers only: Wannier90 models, SK models written out), `TightBindingModel` and `check_model` (see [COMMON_MODEL.md](COMMON_MODEL.md)) |
| `prayoga_sk` | `sk/prayoga_sk/` | Slater-Koster fits with SKFitter as PRAYOGA runs them: the set-up checks (`setup`) and the SKFitter recipe (`recipe`, `run`): `python -m prayoga_sk.recipe check\|run\|export\|from-toml` |
| `prayoga_wannier` | `wannier/prayoga_wannier/` | Wannier functions from Quantum ESPRESSO runs (Wannier90), imports of runs made elsewhere (see [WANNIER.md](WANNIER.md)) |
| `prayoga_properties` | `properties/prayoga_properties/` | Properties of a model: bands, DOS, Berry-phase quantities, Boltzmann transport, optics; recipes (see [PROPERTIES.md](PROPERTIES.md)) |
| `prayoga_negf` | `negf/prayoga_negf/` | NEGF Transport (needs Kwant: `pip install ".[negf]"`, see [negf/README.md](../negf/README.md)) |
| `prayoga_branding` | `branding/prayoga_branding/` | The name, its expansion, the licence and copyright constants |

Nothing here imports Qt. Quantum Transport (`qdtransport`, quantum-dot levels and master-equation transport) and QTetris
were part of PRAYOGA until 23 Nov 2026 and now live in their own repositories.

## Install

```bash
pip install .            # the core (numpy, scipy, matplotlib, pymatgen, SKFitter 1.1.5 from PyPI)
pip install ./wbdriver   # + prayoga-wb: WannierBerri for Properties, as a separate program (GPL-2.0-or-later;
                         #   docs/LICENSES.md, "WannierBerri boundary")
pip install ".[negf]"    # + Kwant, for NEGF Transport
pip install ".[test]"    # + pytest (and irrep, for one test of the magnetic-group description)
```

The files are not moved by packaging, so the tests and the server also work from a source checkout without
installing (`tests/_paths.py` and `server/tests/conftest.py` put the folders on the path).

## Use from Python

```python
from prayoga_tb import load_model
import skfitter_references

model = load_model("graphene_model.json")          # an SKFitter fit, a Wannier90 model, a textbook model ...
refs = skfitter_references.get_references()        # SKFitter's papers, numbered in this order on the web pages
```

Slater-Koster fits themselves run with SKFitter (`skfitter.workflow`, or its `skfitter` command line); the server's
glue around it is `server/prayoga_server/products/skfitter.py`.

On a server, set `MPLBACKEND=Agg`.

## Tests

```bash
python -m pytest                 # tests/ (the core); the web platform: python -m pytest server/tests
```

The GitHub workflow `.github/workflows/tests.yml` runs `tests/` on Linux, `server/tests` with PostgreSQL, and the web
front end's type check, tests and build on every push, each only when the paths changed can affect it
(`.github/scripts/ci_plan.py`); a newer push to the branch cancels the older run. The Python tests run in parallel
(`-n auto`, pytest-xdist; each worker gets its own PostgreSQL database, `server/tests/conftest.py`), and the server
tests marked `slow` (whole examples) are left to `slow.yml`, which also runs `tests/` on Windows and builds the server
and web images (pull requests to main, nightly, by hand); `qe-image.yml` the QE worker image. Locally:
`python -m pytest -n auto` (all of it, the slow tests included).
After a merge, main is tested again only if its code differs from what a branch's run tested; "Run workflow" in the
Actions tab runs them on any branch.

## License

Copyright (C) 2026 Indian Institute of Technology Bombay. PRAYOGA is free software under the GNU Affero General Public
License, version 3 or (at your option) any later version (`AGPL-3.0-or-later`; LICENSE in the source). SKFitter (from 1.1.4)
is AGPL-3.0-or-later too, so the installed program is AGPL-3.0-or-later. Source code: https://github.com/prayoga-qp/prayoga

---

*Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
