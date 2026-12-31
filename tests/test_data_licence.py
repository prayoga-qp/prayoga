# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""PRAYOGA's example and test data are CC BY 4.0, the program AGPL-3.0-or-later (decided 5 Dec 2026; DATA_LICENSE.md,
docs/LICENSES.md "Data: CC BY 4.0"): the licence text, the statements in README / DATA_LICENSE.md / examples/LICENSE.md
/ the server image's notices, the exceptions and their licence files, and no licence header in a data file."""
import hashlib
import os
import re

import _paths
import prayoga_branding as B

ROOT = _paths.ROOT
CC_BY_MD5 = "9b33bbd06fb58995fb0e299cd38d1838"     # the legal code's text (SPDX CC-BY-4.0, = SKFitter's copy)
DATA_DIRS = ("examples", "tests/data", "tests/fixtures", "tests/baselines", "server/tests/data", "server/tests/fixtures",
             "tools/qe_fig2", "tools/qe_soc_metals", "tools/wannier_efield/results")
CODE = (".py", ".sh", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".ps1")
SHARED_WITH_SKFITTER = [f"examples/skfitter/{d}/{f}" for d in ("graphene-soc", "cerium-f", "ceria-f")
                        for f in ("qe_bands.in", "qe_bands.xml", "qe_scf.out", "qe_projwfc_up")] + \
                       [f"examples/skfitter/{d}/{f}" for d in ("iron-soc-qe", "platinum-soc-qe")
                        for f in ("qe_bands.in", "qe_bands.xml.gz", "qe_scf.out", "qe_projwfc_up.gz")] + \
                       ["examples/wannier/wannier-iron-soc/dft/qe_bands.in"]


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def md5(rel):
    with open(os.path.join(ROOT, rel), "rb") as fh:
        return hashlib.md5(fh.read().replace(b"\r\n", b"\n")).hexdigest()


def test_cc_by_text_unchanged_in_both_places():
    assert md5("LICENSE-CC-BY-4.0.txt") == CC_BY_MD5
    assert md5("deploy/notices/licenses/CC-BY-4.0.txt") == CC_BY_MD5
    assert read("LICENSE-CC-BY-4.0.txt").startswith("Creative Commons Attribution 4.0 International")


def test_statements():
    holder = f"Copyright (C) 2026 {B.COPYRIGHT_HOLDER}"
    data = read("DATA_LICENSE.md")
    assert "CC BY 4.0" in data and "`CC-BY-4.0`" in data and holder in data and "LICENSE-CC-BY-4.0.txt" in data
    for d in DATA_DIRS:
        assert f"`{d}/" in data, d                                     # every data folder is named
    readme = read("README.md")
    assert "**Data: CC BY 4.0.**" in readme and "DATA_LICENSE.md" in readme and "LICENSE-CC-BY-4.0.txt" in readme
    ex = read("examples/LICENSE.md")
    assert "CC BY 4.0" in ex and holder in ex and "LICENSE-TBmodels.txt" in ex
    assert "/srv/examples/LICENSE.md" in read("deploy/notices/server.md")
    assert "## Data: CC BY 4.0" in read("docs/LICENSES.md")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in read("LICENSE")              # the program's licence is unchanged


def test_exceptions_have_their_licence_files():
    data = read("DATA_LICENSE.md")
    for rel in ("tests/data/wannier90/LICENSE-TBmodels.txt", "tests/data/wannier90_examples/LICENSE-Wannier90.txt"):
        assert os.path.isfile(os.path.join(ROOT, rel)) and f"`{rel}`" in data, rel
    for d in ("negf-silicon-wannier", "negf-bismuth-soc-wannier"):           # the two models made from TBmodels' data
        assert "TBmodels" in read(f"examples/negf/{d}/GUIDE.md") and f"`examples/negf/{d}/" in data
        assert md5(f"examples/negf/{d}/LICENSE-TBmodels.txt") == md5("tests/data/wannier90/LICENSE-TBmodels.txt")
    # every other licence file among the data is listed too
    found = [os.path.relpath(os.path.join(top, n), ROOT).replace(os.sep, "/")
             for d in DATA_DIRS for top, _, names in os.walk(os.path.join(ROOT, d)) for n in names
             if re.match(r"LICEN[CS]E", n, re.I) and n != "LICENSE.md"]
    listed = [rel for rel in found if f"`{rel}`" in data or (rel.startswith("examples/negf/")
                                                             and rel.endswith("/LICENSE-TBmodels.txt"))]
    assert listed == found, found


def test_files_shared_with_skfitter_are_named():
    data = read("DATA_LICENSE.md")
    assert "Sundeep Kapila, Bhaskaran Muralidharan and Satadeep Bhattacharjee" in data
    missing = [rel for rel in SHARED_WITH_SKFITTER if not os.path.isfile(os.path.join(ROOT, rel))]
    assert not missing and len(SHARED_WITH_SKFITTER) == 21, missing
    for d in ("graphene-soc", "cerium-f", "ceria-f", "iron-soc-qe", "platinum-soc-qe"):
        assert f"`{d}/`" in data or f"`examples/skfitter/{d}/`" in data, d


def test_no_licence_header_in_data_files():
    """Data files carry no SPDX header (the AGPL header is for program files only)."""
    labelled = []
    for d in DATA_DIRS:
        for top, dirs, names in os.walk(os.path.join(ROOT, d)):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            for n in names:
                if n.endswith(CODE) or n.endswith((".gz", ".npz", ".png", ".zip", ".h5", ".hdf5", ".chk", ".pdf")):
                    continue
                p = os.path.join(top, n)
                with open(p, "rb") as fh:
                    head = fh.read(400)
                if b"SPDX-License-Identifier" in head:
                    labelled.append(os.path.relpath(p, ROOT))
    assert not labelled, labelled
