# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The QE worker image compiles Quantum ESPRESSO with natx (Modules/parameters.f90: the most atoms with a HUBBARD card;
QE's own 50 stopped a 64-atom NiO U+V supercell in card_hubbard) raised to QE_NATX, records it in qe-limits.json for
the runner, and the compose files give the API's Check the same value. The Dockerfile's patch step runs here on a
copy of QE 7.5's parameters.f90 layout."""
import json
import os
import re
import shutil
import subprocess

import pytest

import _paths

import prayoga_dft.qe as Q

DOCKERFILE = os.path.join(_paths.ROOT, "server", "Dockerfile")
PARAMS = """MODULE parameters
  IMPLICIT NONE
  SAVE
  INTEGER, PARAMETER :: &
       ntypx  = 10,     &! max number of different types of atom
       npsx   = ntypx,  &! max number of different PPs (obsolete)
       npk    = 40000,  &! max number of k-points
       lmaxx  = 4,      &! max non local angular momentum (l=0 to lmaxx)
       lqmax= 2*lmaxx+1  ! max number of angular momenta of Q
  INTEGER, PARAMETER :: &
       natx   = 50,     &! max number of atoms for DFT+U+V calculations
       sc_size = 1       ! Defines the supercell in DFT+U+V
  ! natx = 50 in a comment stays
END MODULE parameters
"""


def dockerfile():
    with open(DOCKERFILE, encoding="utf-8") as fh:
        return fh.read()


def test_the_default_is_the_libraries():
    s = dockerfile()
    m = re.search(r"^ARG QE_NATX=(\d+)$", s, re.M)
    assert m and int(m.group(1)) == Q.QE_NATX == 256 and Q.QE_NATX_DEFAULT == 50
    for name in ("docker-compose.yml", "docker-compose.local.yml"):
        with open(os.path.join(_paths.ROOT, "deploy", name), encoding="utf-8") as fh:
            c = fh.read()
        assert 'QE_NATX: "${QE_NATX:-256}"' in c and "PRAYOGA_QE_NATX: ${QE_NATX:-256}" in c
    assert '{"natx": 50, "source": "conda-forge qe' in s           # QE_LIBXC=0: QE's own value recorded


@pytest.mark.skipif(os.name != "posix" or not shutil.which("bash") or not shutil.which("python3"),
                    reason="a POSIX shell with python3 (on Windows, bash may be WSL's, which cannot read the Windows "
                    "temp paths the step is given)")
def test_the_patch_step_changes_checks_and_records_natx(tmp_path):
    s = dockerfile()
    a = s.index("    # natx (QE_NATX, see above)")
    end = "int(sys.argv[1])' \"${QE_NATX}\"; \\"
    b = s.index(end) + len(end)
    step = s[a:b].replace("\\\n", "").rstrip(" ;\\")             # Docker's line continuations
    qe, doc = tmp_path / "q-e", tmp_path / "doc"
    (qe / "Modules").mkdir(parents=True)
    (qe / "PW" / "src").mkdir(parents=True)
    doc.mkdir()
    (qe / "Modules" / "parameters.f90").write_text(PARAMS)
    step = step.replace("/tmp/q-e", str(qe)).replace("/opt/qe/share/doc/prayoga", str(doc))
    script = tmp_path / "step.sh"
    script.write_text(f"set -eu\nQE_NATX=300\nQE_VERSION=7.5\n{step}\n")
    r = subprocess.run(["bash", str(script)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    text = (qe / "Modules" / "parameters.f90").read_text()
    assert "natx   = 300," in text and "! natx = 50 in a comment stays" in text
    lim = json.loads((doc / "qe-limits.json").read_text())
    assert lim["natx"] == 300 and lim["ntypx"] == 10 and lim["npk"] == 40000 and lim["sc_size"] == 1
    (qe / "Modules" / "parameters.f90").write_text(PARAMS.replace("natx   = 50", "nat_x  = 50"))
    assert subprocess.run(["bash", str(script)], capture_output=True).returncode != 0    # natx not found: stop
