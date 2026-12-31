# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""A failed pw.x step run again with diagonalization = 'cg' keeps the first attempt's files (*.1) and says why in
the job's messages; it is not run again when its SCF had converged (the failure came after it - fd_nio_uv's force
step, 22 Dec) or when cg could not finish in the time left. k-point pools (-nk) reach pw.x's command line."""
import os
import sys

import pytest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"]}
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")),
                                reason="needs examples/skfitter/hbn-valley")


@pytest.fixture
def lib(tmp_path):
    return PseudoLibrary([make_library(str(tmp_path / "pseudo"))])


def run(tmp_path, lib, mode, logs, **kw):
    env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
    return R.run_recipe(Q.load_template("hbn"), str(tmp_path / "run"), lib, programs=PROGRAMS, env=env, poll_s=0.05,
                        prefix="hbn", log=logs.append, **kw)


def test_the_retry_keeps_the_first_attempt(tmp_path, lib):
    logs = []
    res = run(tmp_path, lib, "abort", logs)
    work = tmp_path / "run"
    assert (work / "bands.out.1").is_file() and (work / "bands.out.err.1").is_file()
    assert "MPI_ABORT" in (work / "bands.out.err.1").read_text()
    assert any(m.startswith("[bands] first attempt (") and "MPI_ABORT" in m for m in logs), logs
    assert any("'cg'" in w and "kept as bands.out.1, bands.out.err.1" in w for w in res.summary["warnings"])


def test_no_cg_retry_after_a_converged_scf(tmp_path, lib):
    logs = []
    with pytest.raises(R.QERunError) as e:
        run(tmp_path, lib, "scfstall", logs, stall_s=1.0)
    assert e.value.step == "scf" and "stopped making progress" in e.value.reason
    assert any("not run again with diagonalization = 'cg': its SCF had converged" in m for m in logs), logs
    assert not (tmp_path / "run" / "qe_scf.out.1").exists()
    assert "convergence has been achieved" in (tmp_path / "run" / "qe_scf.out").read_text()


def test_cg_only_when_it_can_finish():
    assert R.cg_retry_refused("iteration #  3", 3600, None) == ""
    assert R.cg_retry_refused("iteration #  3", 600, 7200) == ""             # 40 min of cg, 2 h left
    why = R.cg_retry_refused("iteration #  3", 30000, 36000)                # 8 h 20 min, then 10 h left
    assert why.startswith("cg would take about 33.3 h (4 x the first attempt's 8.3 h) and the job has 10.0 h left")
    assert "converged" in R.cg_retry_refused("convergence has been achieved in 27 iterations", 60, None)
    assert R.attempt_excerpt("", "a\nb\n\nNOTE: invoking MPI_ABORT\n") == "a | b | NOTE: invoking MPI_ABORT"


def test_pools_reach_pw_x(tmp_path, lib):
    logs = []
    wrapper = tmp_path / "mpirun.py"                              # a launcher that runs the program as it is
    wrapper.write_text("import subprocess, sys\nsys.exit(subprocess.call(sys.argv[3:]))\n")
    run(tmp_path, lib, "", logs, nprocs=8, pools=2, launcher=[sys.executable, str(wrapper), "-np", "8"])
    scf = next(m for m in logs if m.startswith("[scf] "))
    assert " -nk 2 -in " in scf, scf
    bands = next(m for m in logs if m.startswith("[bands] "))
    assert " -nk 2 " in bands                                     # every pw.x step of the run
