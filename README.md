# PRAYOGA

PRAYOGA (Platform for Research and Academia: Yoga of Gyana and Application) brings together tools for research and
teaching in quantum materials and devices: density-functional calculations (Quantum ESPRESSO), Wannier functions, Slater-Koster
tight-binding fits (SKFitter), materials properties (Berry curvature, Hall conductivities, Boltzmann transport, ...)
and quantum transport in devices (NEGF), as a web platform and a Python package. *Made in India, Made for the World.*

<img src="web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="48"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*

- Use it in the browser: the hosted server <https://prayoga-qp.in>; questions: support@prayoga-qp.in
- Installing PRAYOGA - on your own computer with Docker, or as Python packages: [docs/guide/INSTALL.md](docs/guide/INSTALL.md)
- The web platform (server, workers, web app) and installing it: [docs/WEB_PLATFORM.md](docs/WEB_PLATFORM.md); on your own
  computer with Docker: [docs/LOCAL_TESTING.md](docs/LOCAL_TESTING.md)
- What changes from one version to the next, and what an upgrade does: [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md)
- The Tight Binding module (SKFitter in the browser), step by step: [docs/SKFITTER_WEB.md](docs/SKFITTER_WEB.md)
- The computing core as a Python package: `pip install prayoga-core` (on PyPI from v1.0.0; from a source checkout:
  `pip install . ./wbdriver`, where `wbdriver/` is prayoga-wb, the separate program WannierBerri runs in; NEGF
  Transport: `pip install ".[negf]"`): [docs/CORE_PACKAGE.md](docs/CORE_PACKAGE.md)

PRAYOGA has no desktop programs. Quantum Transport (quantum-dot qubits) and QTetris, part of PRAYOGA until 23 Nov 2026,
continue in their own repositories.

## Acknowledgements

PRAYOGA is funded by the Quantum Materials and Devices Hub (QMD Hub) of the National Quantum Mission (NQM), Department
of Science and Technology, Government of India. It is developed at the Indian Institute of Technology Bombay.

## Contributing, security and citing

Contributions are welcome under a Contributor Licence Agreement: [CONTRIBUTING.md](CONTRIBUTING.md). Security problems:
privately to support@prayoga-qp.in ([SECURITY.md](SECURITY.md)).

**Citing PRAYOGA.** Please cite the PRAYOGA paper and the version of the software you used (its Zenodo DOI, in
[CITATION.cff](CITATION.cff)), and also the codes PRAYOGA runs for you (Quantum ESPRESSO, Wannier90, SKFitter, Kwant,
WannierBerri; the web app's References page lists them):

- S. Kapila and B. Muralidharan, *PRAYOGA: an open, reproducible web platform from density functional theory and
  phonons to Berry-phase and transport properties*, [arXiv:2612.51106](https://arxiv.org/abs/2612.51106) (2026).
- S. Kapila and B. Muralidharan, *Magnetic-order control of spin and anomalous Hall transport in the layered
  antiferromagnet EuMn₂Bi₂*, [arXiv:2612.51151](https://arxiv.org/abs/2612.51151) (2026) - the first application of
  PRAYOGA's Wannier and Berry-phase workflow.

```bibtex
@misc{Kapila2026PRAYOGA,
  author        = {Kapila, Sundeep and Muralidharan, Bhaskaran},
  title         = {{PRAYOGA}: an open, reproducible web platform from density functional theory and phonons to
                   {Berry}-phase and transport properties},
  year          = {2026},
  eprint        = {2612.51106},
  archivePrefix = {arXiv},
  primaryClass  = {cond-mat.mtrl-sci},
  doi           = {10.48550/arXiv.2612.51106}
}
```

## License

Copyright (C) 2026 Indian Institute of Technology Bombay

PRAYOGA is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
version (SPDX: `AGPL-3.0-or-later`). It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See [LICENSE](LICENSE).

**Network use (AGPL section 13).** Everyone who uses PRAYOGA over a network - the web platform on a server - is
entitled to its complete source code. The web app links to it ("Source code" in the About text and on the about page):
<https://github.com/prayoga-qp/prayoga>. If you run a modified PRAYOGA for other people, you must offer them the source
code of your version in the same way: set `SOURCE_URL` in `branding/prayoga_branding/__init__.py` and
`web/src/lib/branding.ts` to where your version's source is, then run `python tools/branding/make_branding_json.py`.

Every source file carries `SPDX-License-Identifier: AGPL-3.0-or-later` and the copyright line
(`tools/licensing/headers.py`; `tests/test_spdx_headers.py` checks it). SKFitter, a dependency, is AGPL-3.0-or-later too
(from 1.1.4), so the whole is AGPL-3.0-or-later. Third-party components keep their own licences:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and the notices of each container image (`deploy/notices/`).

**Data: CC BY 4.0.** The example and test data - the illustrative projects in `examples/` (DFT inputs and outputs,
Wannier and tight-binding models, recipes, guides), the test data and the recipes and results of the paper figures -
are licensed under the Creative Commons Attribution 4.0 International licence (`CC-BY-4.0`;
[LICENSE-CC-BY-4.0.txt](LICENSE-CC-BY-4.0.txt)), Copyright (C) 2026 Indian Institute of Technology Bombay. Data files
carry no licence header. [DATA_LICENSE.md](DATA_LICENSE.md) says which files are data, and lists the few that keep
another notice (TBmodels' and Wannier90's test files; Quantum ESPRESSO files also published with SKFitter).
