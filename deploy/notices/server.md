# Third-party notices: the PRAYOGA server image (api, worker, beat)

PRAYOGA - Platform for Research and Academia: Yoga of Gyana and Application.
Copyright (C) 2026 Indian Institute of Technology Bombay. Free software under the GNU Affero General Public License,
version 3 or (at your option) any later version: /usr/share/doc/prayoga/LICENSE. Source code of PRAYOGA:
https://github.com/prayoga-qp/prayoga (every user of a PRAYOGA server can get it there; AGPL section 13).

This image also contains third-party software, each under its own licence. The licence review is docs/LICENSES.md in
PRAYOGA's source.

| Component | Licence | Where its licence and source are |
|---|---|---|
| Debian (python:3.11-slim base) and the Debian packages added here (libgomp1, git; for Kwant: MUMPS, SCOTCH, BLAS / LAPACK, ...) | each package's own (GPL, LGPL, BSD, CeCILL-C, ...; MUMPS and SCOTCH: CeCILL-C, unmodified) | /usr/share/doc/<package>/copyright; sources: https://sources.debian.org |
| Python 3.11 | PSF License | https://www.python.org/download/releases/3.11/license/ |
| Python packages (pip) | each package's own | /usr/share/doc/prayoga/python-packages.md (generated at build time: name, version, licence, source); the licence texts in each package's *.dist-info folder in site-packages |
| SKFitter 1.1.5 | AGPL-3.0-or-later | https://pypi.org/project/skfitter/1.1.5/ (source: https://github.com/sundeep-kapila/skfitter, tag v1.1.5). PRAYOGA and SKFitter are both AGPL-3.0-or-later: so is the whole |
| prayoga-wb (PRAYOGA's WannierBerri program, the same version as PRAYOGA) | GPL-2.0-or-later | a separate program, not part of the PRAYOGA program: PRAYOGA starts it (`python -m prayoga_wb serve`) and exchanges only JSON messages and files with it (docs/LICENSES.md, "WannierBerri boundary"). Source: /src/wbdriver in this image and wbdriver/ in PRAYOGA's source; licence text: /usr/share/doc/prayoga/licenses/GPL-2.0.txt |
| WannierBerri 26.11, fortio 0.4 | GPL-2.0 | run only in prayoga-wb's process, without irrep (GPL-3.0) or ray, which are not in this image; marked "separate program (prayoga-wb)" in python-packages.md. https://github.com/wannier-berri/wannier-berri, https://github.com/syrte/fortio; licence texts in their *.dist-info folders and /usr/share/doc/prayoga/licenses/GPL-2.0.txt |
| Kwant 1.5.0, tinyarray 1.2.5 | BSD-2-Clause | built from their source releases (https://kwant-project.org) with PRAYOGA's patches (third_party/kwant-patches in PRAYOGA's source) |
| Illustrative projects (/srv/examples): DFT inputs and outputs, Wannier and tight-binding models, recipes, guides | CC-BY-4.0, Copyright (C) 2026 Indian Institute of Technology Bombay; a few files keep other notices (TBmodels' samples: Apache-2.0) | /srv/examples/LICENSE.md; licence texts: /usr/share/doc/prayoga/licenses/CC-BY-4.0.txt, LICENSE-TBmodels.txt in the two NEGF Wannier example folders |

The PRAYOGA wordmark in the logo is set in Cinzel (SIL Open Font License 1.1): THIRD_PARTY_NOTICES.md in PRAYOGA's
source.
