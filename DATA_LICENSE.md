# Licence of PRAYOGA's data

PRAYOGA's example and test data are licensed under the **Creative Commons Attribution 4.0 International licence
(CC BY 4.0)**, full text in [LICENSE-CC-BY-4.0.txt](LICENSE-CC-BY-4.0.txt) (https://creativecommons.org/licenses/by/4.0/).
SPDX: `CC-BY-4.0`. The program stays under the GNU Affero General Public License, version 3 or any later version
([LICENSE](LICENSE), README.md "License").

Copyright (C) 2026 Indian Institute of Technology Bombay

## What is data

The files that are not program code (code: `.py`, `.sh`, `.ts`, `.tsx`, `.js`, `.mjs`, `.cjs`, `.ps1`, which carry the
AGPL header wherever they are) in:

| Folder | What |
|---|---|
| `examples/` | the illustrative projects: DFT inputs and outputs (Quantum ESPRESSO, VASP), orbital projections, Wannier runs and models (among them `examples/wannier/wannier-iron-soc/`), tight-binding models, recipes (`properties_recipe.yaml`, `run.json`, `example.json`, `examples/dft/recipes/`), reference reports and the guides (`GUIDE.md`) |
| `tests/data/`, `tests/fixtures/`, `tests/baselines/`, `server/tests/data/`, `server/tests/fixtures/` | the test data and reference values |
| `tools/qe_fig2/`, `tools/qe_soc_metals/`, `tools/wannier_efield/results/` | the recipes and results of the paper figures and illustrative runs (among them `tools/qe_fig2/eumn2bi2.json`, EuMn2Bi2) |

Data files carry no licence header; this file and the folder notes say their licence. Program files in these folders
(for example `tests/data/defect_toy/make_fixture.py`) are program code: AGPL-3.0-or-later.

Not data in this sense: the Quantum ESPRESSO recipe templates and reference lists packaged with the program
(`dft/prayoga_dft/qe_recipes/`, `skfitter/skfitter_references/`, `wannier/prayoga_wannier/references/`) are part of
prayoga-core and AGPL-3.0-or-later like it.

## Exceptions: data of others

These files keep their own licence and copyright, given in the folder named:

| Files | From | Licence |
|---|---|---|
| `tests/data/wannier90/` | TBmodels' test samples | Apache-2.0 (`tests/data/wannier90/LICENSE-TBmodels.txt`) |
| `examples/negf/negf-silicon-wannier/silicon_w90_model.json.gz`, `examples/negf/negf-bismuth-soc-wannier/bismuth_w90_model.json.gz` | made from the same TBmodels samples | Apache-2.0 (`LICENSE-TBmodels.txt` in each of the two folders) |
| `tests/data/wannier90_examples/` | Wannier90 3.1.0's examples and test suite | GPL-2.0 (`tests/data/wannier90_examples/LICENSE-Wannier90.txt`) |

## Pseudopotential copies inside the examples' density zips

A Quantum ESPRESSO run keeps a copy of each pseudopotential it used in its `<prefix>.save/` folder, so the stored
densities of seven Wannier examples (`examples/wannier/*/dft/qe_density.zip`) hold eight UPF files that are not
PRAYOGA's. They keep their own licences and authors:

| Files (inside the zips) | From | Licence |
|---|---|---|
| `Fe.pbe-spn-kjpaw_psl.0.2.1.UPF` (wannier-iron-spd), `C.pbe-n-kjpaw_psl.1.0.0.UPF` (wannier-graphene-pz, wannier-bilayer-graphene), `Si.pbe-n-rrkjus_psl.1.0.0.UPF` (wannier-silicon-sp3), `As.pbe-n-rrkjus_psl.0.2.UPF`, `Ga.pbe-dn-kjpaw_psl.1.0.0.UPF` (wannier-gaas-sp), `Cu.paw.z_11.ld1.psl.v1.0.0-low.upf` (wannier-copper-ds) | pslibrary, A. Dal Corso (https://dalcorso.github.io/pslibrary/; A. Dal Corso, Comput. Mater. Sci. 95, 337 (2014)) | GNU GPL, version 2 or later, as Quantum ESPRESSO's atomic code that generates them (`deploy/notices/licenses/GPL-2.0.txt`) |
| `Fe.dojo04-pbe-fr.upf` (wannier-iron-soc) | PseudoDojo NC v0.4 (https://www.pseudo-dojo.org; M. J. van Setten et al., Comput. Phys. Commun. 226, 39 (2018)) | CC BY 4.0 (`LICENSE-CC-BY-4.0.txt`), by its authors |

## Files also published with SKFitter

The Quantum ESPRESSO files (`qe_bands.in`, `qe_bands.xml`, `qe_scf.out`, `qe_projwfc_up`, gzipped or not) of
`examples/skfitter/graphene-soc/`, `cerium-f/`, `ceria-f/`, `iron-soc-qe/` and `platinum-soc-qe/`, and
`examples/wannier/wannier-iron-soc/dft/qe_bands.in`, are the same files as in SKFitter's `examples/` (graphene,
cerium, ceria, iron, platinum), and `tests/data/skfitter_mnte/` (except its README.md and skfitter_recipe.yaml) is
SKFitter's `examples/mnte` (data, reference fit, skfitter.toml) - published there under CC BY 4.0 with
"Copyright (c) 2026 Sundeep Kapila, Bhaskaran Muralidharan and Satadeep Bhattacharjee". That notice applies to them
here too.

## Attribution

When you use the data, name PRAYOGA and its copyright holder, link this licence, and say what you changed, for
example: "Data from PRAYOGA (Copyright (C) 2026 Indian Institute of Technology Bombay), CC BY 4.0,
https://github.com/prayoga-qp/prayoga; modified." For the files above that come from others, use their notices.

---

*Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
