# Licences: PRAYOGA and what it uses

PRAYOGA is licensed under the GNU Affero General Public License, version 3 or (at your option) any later version
(`AGPL-3.0-or-later`); Copyright (C) 2026 Indian Institute of Technology Bombay (decided 22 Nov 2026; the holder's
name as in the copyright application, without a comma, since 23 Dec 2026 - one constant,
`prayoga_branding.COPYRIGHT_HOLDER`). Copyright application filed with the Copyright Office, Government of India,
30 Dec 2026, Diary No. SW-62720/2026-CO. Open-source publication approved by IIT Bombay (IP Cell, Office of the Dean
R&D) on 31 Dec 2026, on the condition that all third-party material is acknowledged and its licence conditions
complied with - this page and `THIRD_PARTY_NOTICES.md` are where that is recorded. This page is the compatibility review of the third-party components (22 Nov 2026), how to repeat it, and what is still open. It
is not legal advice: the institute's IP office confirms the open points.

## How it is checked

- Python packages: `python tools/licensing/inventory.py` in the environment of an image (the server and QE-worker
  images run it at build time and keep the table as `/usr/share/doc/prayoga/python-packages.md`);
  `--problems` lists only what is not plainly combinable with AGPL-3.0. `tests/test_license_inventory.py` fails when
  a package is not - a GPL-2.0-only package counts only when prayoga-wb alone needs it ("separate program
  (prayoga-wb)", below), and its message says what to install or reinstall otherwise. The licence of a package is read from its metadata in this
  order: `License-Expression` (PEP 639), a short `License` field, the licence classifiers, then the licence texts
  its `License-File` entries list (recognised: AGPL / GPL / LGPL, Apache-2.0, MPL-2.0, MIT, BSD-2 / 3-Clause, ISC).
  The last step matters for wheels with older metadata: llvmlite 0.50.0's Python 3.11 wheels (Metadata 2.1) carry
  only `License-File`, and come out as "BSD-2-Clause AND Apache-2.0 (its licence files)" - the same licences its
  newer wheels declare as `BSD-2-Clause AND Apache-2.0 WITH LLVM-exception`.
- npm packages: `node tools/licensing/npm_inventory.mjs web/package-lock.json` (the production dependencies, the ones
  bundled into the web app; the web image keeps the table as `/usr/share/doc/prayoga/npm-packages.md`).
- Notices per image: `deploy/notices/` (copied into each image under `/usr/share/doc/prayoga/`).
- Quantum Transport and QTetris (and with them PySide6, pygame and pygbag) left PRAYOGA on 23 Nov 2026 for their own
  repositories; PRAYOGA has no desktop apps.

## Results (22 Nov 2026)

**Combinable with AGPL-3.0** (in one program):

| Component | Licence | Where |
|---|---|---|
| SKFitter 1.1.5 | AGPL-3.0-or-later | dependency (Python); with PRAYOGA's own code (also "or later") the whole is AGPL-3.0-or-later |
| irrep 3.2.0 | GPL-3.0 | only in development installs (the `test` extra, for the test of the magnetic-group description; symmetrisation is off); in no image, and never loaded by prayoga-wb (below) |
| ase 3.29 | LGPL-2.1-or-later | via pymatgen |
| psycopg 3.3 (+ binary, with libpq) | LGPL-3.0-only (libpq: PostgreSQL licence) | server |
| Kwant 1.5 | BSD-2-Clause | server image (built from source, `third_party/kwant-patches/`) |
| MUMPS (+ SCOTCH, METIS) | CeCILL-C (SCOTCH CeCILL-C, METIS Apache-2.0) | Kwant's solver: the server image (Debian packages) and the NEGF wheels (conda-forge's mumps-seq, bundled); see below |
| pymatgen | MIT | dependency |
| spglib 2.8 | BSD-3-Clause | dependency (the magnetic point group of the WannierBerri symmetry check; also via pymatgen) |
| h5py 3 (with the HDF5 library in its wheels) | BSD-3-Clause (HDF5: BSD-3-Clause) | dependency (QE charge densities stored as HDF5 converted to and from .dat, `prayoga_dft.qe_density`) |
| phonopy 4.13, phonors 0.9.1, symfc 1.9 | BSD-3-Clause | dependency (phonons by finite displacements, `prayoga_dft.qe_phonopy`: the displacements, force constants, dispersion and DOS) |
| numpy, scipy, matplotlib, celery, fastapi, ... | BSD / MIT / Apache-2.0 / PSF | the other 110 packages of the server image |
| npm (112 packages bundled into the web app) | MIT 97, Apache-2.0 6, BSD-3-Clause 3, ISC 3, 0BSD 1, MIT OR CC0-1.0 1, webgl-constants MIT (by its LICENSE file) | web image |
| Caddy | Apache-2.0 | web image (base) |
| Cinzel (logo wordmark) | SIL OFL 1.1 | THIRD_PARTY_NOTICES.md |

**Separate programs** (run as processes in the QE-worker image; aggregation, not combination): Quantum ESPRESSO 7.5
(GPL-2.0-only on conda-forge; built here from its git tag `qe-7.5` with its sub-modules), Wannier90 3.1.0
(GPL-2.0-only; built here from its v3.1.0 release with `server/docker/wannier90-3.1.0-mpi.patch`), libxc 6.2.2
(MPL-2.0; built here), and conda-forge's libraries in `/opt/qe` (Open MPI BSD-3-Clause, FFTW GPL-2.0-or-later,
OpenBLAS BSD-3-Clause, the GCC runtime GPL-3.0 with the runtime exception, ...; the image lists them with their
licences). GPL-2.0 section 3 needs their source with the binaries: the QE-worker image carries a written offer and the
source locations (`deploy/notices/qe-worker.md`).

**Other services** (separate programs, own images, not modified): PostgreSQL (PostgreSQL licence), Keycloak
(Apache-2.0), Valkey 8 (BSD-3-Clause; replaces Redis, whose 7.4 and later are RSALv2 / SSPLv1 / AGPL-3.0 instead of
BSD).

## Data: CC BY 4.0 (decided 5 Dec 2026)

PRAYOGA's example and test data are licensed under CC BY 4.0 (`CC-BY-4.0`; `LICENSE-CC-BY-4.0.txt`), Copyright (C)
2026 Indian Institute of Technology Bombay - as SKFitter's example and test data are; the program stays
AGPL-3.0-or-later. Data are the files that are not program code in `examples/` (the illustrative projects, among them
wannier-iron-soc and the EuMn2Bi2 project), the test data folders (`tests/data/`, `tests/fixtures/`,
`tests/baselines/`, `server/tests/data/`, `server/tests/fixtures/`) and the recipes and results of the paper figures
(`tools/qe_fig2/`, `tools/qe_soc_metals/`, `tools/wannier_efield/results/`); `DATA_LICENSE.md` is the full statement.

- Data files carry no licence header (`tools/licensing/headers.py` labels program files only); program files in
  these folders are AGPL-3.0-or-later with the usual header.
- Exceptions keep their own notices: TBmodels' test samples (`tests/data/wannier90/`) and the two NEGF Wannier models
  made from them (Apache-2.0; a `LICENSE-TBmodels.txt` in each of the two folders travels with them into the server image),
  Wannier90's tutorial and test-suite files (`tests/data/wannier90_examples/`, GPL-2.0; tests only, in no image).
- Twenty Quantum ESPRESSO files of the Tight Binding illustrative projects (graphene-soc, cerium-f, ceria-f,
  iron-soc-qe, platinum-soc-qe) and wannier-iron-soc's `qe_bands.in` are byte-identical to files of SKFitter's
  `examples/`, published there under CC BY 4.0 with Copyright (c) 2026 Sundeep Kapila, Bhaskaran Muralidharan and
  Satadeep Bhattacharjee; that notice is kept for them (DATA_LICENSE.md).
- The Quantum ESPRESSO recipe templates and reference lists packaged in prayoga-core (`dft/prayoga_dft/qe_recipes/`,
  `skfitter/skfitter_references/`, `wannier/prayoga_wannier/references/`) are part of the program (AGPL-3.0-or-later),
  so each distribution and image keeps one licence for its program files.
- The server image carries the examples at `/srv/examples` with `examples/LICENSE.md`, the CC BY 4.0 text at
  `/usr/share/doc/prayoga/licenses/CC-BY-4.0.txt` (`deploy/notices/licenses/`), and the row in its notices.
- `tests/test_data_licence.py` checks the texts, the statements and the exceptions.

## SKFitter: AGPL-3.0-or-later from 1.1.4 - the whole is AGPL-3.0-or-later

SKFitter 1.1.3 was AGPL-3.0-only, so the combined program was distributed under AGPL-3.0. SKFitter 1.1.4 (tag v1.1.4,
commit 1543d63, 29 Nov 2026; the relicensing approved by IIT Bombay on 28 Nov 2026) is AGPL-3.0-or-later, "Copyright
(C) 2026 Indian Institute of Technology Bombay", like PRAYOGA's own code. PRAYOGA pins 1.1.5 (tag v1.1.5, commit d30c57f, 10 Dec 2026; the same licence), so **the whole is
AGPL-3.0-or-later**. The PRAYOGA files that came from SKFitter (for example
wbdriver/prayoga_wb/compat.py, formerly PRAYOGA's engines/wb_compat.py and SKFitter's skfitter_wb.py) keep their "or later" headers
on that basis.

## WannierBerri boundary

WannierBerri (1.8.0 and 26.11) ships the GPL version 2 text; its README says "distributed under the terms of GNU
GENERAL PUBLIC LICENSE Version 2", its classifier is "GPLv2" (not "or later") and its file headers name no version.
fortio 0.4, which reads Wannier90's Fortran files for it, is GPLv2 the same way. Taken as **GPL-2.0-only**, neither
can be combined with AGPL-3.0 code in one program. Of the three ways out reviewed on 22 Nov 2026 - the authors
stating GPL-2.0-or-later, WannierBerri as a separate program, or leaving it out of what PRAYOGA distributes - no
answer came from the authors by the end of SKFitter-web Phases C and E, and on **24 Nov 2026 the separate program
was decided, without symmetrisation**:

- **What runs where.** WannierBerri runs only in `prayoga-wb` (folder `wbdriver/`, GPL-2.0-or-later, its own
  distribution with its own `pyproject.toml`, LICENSE and headers). PRAYOGA (`prayoga-core`, AGPL-3.0-or-later)
  does not depend on WannierBerri, fortio, irrep or ray and imports none of them (`tests/test_wb_boundary.py`); it
  starts `python -m prayoga_wb serve` as a child process (`prayoga_properties/engines/wbclient.py`) and keeps it
  between jobs. Nothing of PRAYOGA's runs in that process and prayoga-wb imports no PRAYOGA module.
- **The protocol.** One JSON object per line on the child's standard input and output (requests, replies,
  cancel), and files in folders both can read: PRAYOGA writes the model as Wannier90 `_tb.dat` / `_centres.xyz`
  files (or names the postw90 files of a Wannier run), prayoga-wb writes results as `.npy` arrays. No Python
  objects, pickles or shared memory cross; either side can be replaced by another program that speaks the same
  messages (protocol version 1, checked at start). This is the communication between separate programs that the
  GPL calls aggregation, as with Quantum ESPRESSO and Wannier90 below.
- **WannierBerri 26.x, without irrep or ray.** WannierBerri 1.x imports irrep (GPL-3.0) whenever it is imported
  (checked for 1.5.0-1.8.0), so even with symmetrisation off a 1.x process would combine GPL-3.0 with GPL-2.0-only
  code. 26.x (from 26.3.1) imports irrep only for its symmetrisation and ray only for parallel runs; prayoga-wb
  requires `wannierberri==26.11` (pinned, as in the image) with numba and fortio, not WannierBerri's `symmetry` or `default` extras, and
  the server image (26.11) refuses to build if irrep or ray is installed. As 26.11 still imports irrep's logging
  when irrep happens to be installed (a development install with PRAYOGA's `test` extra), the driver program refuses
  to import irrep and ray at all (`prayoga_wb.server.refuse_forbidden`), and its status reports any of them loaded
  (`forbidden_loaded`; tested after real calculations). So no GPL-3.0 code runs in prayoga-wb's process; fortio
  (GPL-2.0) is there to read the .chk / .spn / .mmn files.
- **Symmetrisation** needs irrep, so it is switched off on both sides (`prayoga_properties/engines/wb_symmetry.py` and
  `prayoga_wb.SYMMETRISATION`): `wb_symmetrize: auto` runs unsymmetrised with the reason in the result, `on` is
  refused with it. If the authors later agree to GPL-2.0-or-later, the switches come back on with no other change
  (the driver then lets irrep in).
- **Which image carries what.** The server image (api, worker, beat) and the QE worker built from it carry
  prayoga-wb with WannierBerri 26.11, numba and fortio, prayoga-wb's source (`/src/wbdriver`), the GPL-2.0 text
  (`/usr/share/doc/prayoga/licenses/`) and the notices (`deploy/notices/server.md`); `python-packages.md` marks
  WannierBerri and fortio "separate program (prayoga-wb)". The web image has no Python. A `pip install .` of
  prayoga-core installs no WannierBerri; `pip install ./wbdriver` adds the program.
- **No in-process engine.** Step 6 of the plan (`claude/wannierberri-separate-process-plan.md` in the project, 28 Nov
  2026) removed PRAYOGA's old in-process WannierBerri engine: no file outside `wbdriver/` imports WannierBerri or
  fortio - PRAYOGA's code, tools and tests alike (`tests/test_wb_boundary.py`); `PRAYOGA_WB_BACKEND=inprocess` is
  refused with the reason. The numbers the two engines gave when they were compared are kept as regression data
  (`tests/fixtures/wb_regression/`, `tests/test_wb_regression.py`).

PRAYOGA has no desktop apps (decided 23 Nov 2026): the boundary concerns the server images and installs of
`prayoga-core`.

## MUMPS (CeCILL-C) in Kwant

Kwant (BSD-2-Clause) solves with MUMPS, which is distributed under CeCILL-C (SCOTCH, an ordering library MUMPS uses,
too). PRAYOGA ships MUMPS in two ways: the server image installs Debian's MUMPS packages next to the Kwant built
there (`server/Dockerfile`, stage `kwant`), and the NEGF wheels (`.github/workflows/negf-wheels.yml`, for
`pip install ".[negf]"` on Windows and macOS) bundle conda-forge's `mumps-seq` libraries inside the Kwant wheel.

CeCILL-C is a weak (file-level) copyleft licence in the manner of the LGPL: software that only links to or bundles
the unmodified library may carry its own licence, provided MUMPS keeps CeCILL-C, its licence text and authorship
notices go with it, and its source code is available to whoever receives it. PRAYOGA does not modify MUMPS. So this
is acceptable, on two conditions:

1. the CeCILL-C text and the MUMPS / SCOTCH notices go with what is distributed - the server image has them under
   `/usr/share/doc/` (Debian's copyright files; `deploy/notices/server.md` points there); the NEGF wheels' release
   text names CeCILL-C, and the licence files should be added to the release assets before the wheels are published;
2. the source is available: Debian's source packages for the image, conda-forge's `mumps-seq` feedstock (and the
   MUMPS release it builds) for the wheels - named in the release text.

This is our reading, not legal advice; the institute's IP office confirms it with the other open points. Kwant
from conda-forge (`conda install -c conda-forge kwant`, which brings MUMPS the same way) is an alternative for local
installs; the server image keeps building Kwant against Debian's MUMPS.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
