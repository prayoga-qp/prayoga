# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""k-point pools (pw.x / ph.x -nk, 1.0.1; prayoga_dft.qe.kpoint_pools, step_pools and run_recipe's pools="auto"): the
largest divisor of the processes that is at most the step's k-points, within the worker's memory; each pw.x step by
its own k-points; none without MPI; a number still sets every pw.x step (displaced supercells)."""
import os
import sys
import tempfile
import unittest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"]}


class Rule(unittest.TestCase):
    def test_largest_divisor_within_the_kpoints(self):
        self.assertEqual(Q.kpoint_pools(100, 4), 4)
        self.assertEqual(Q.kpoint_pools(3, 4), 2)          # 4 does not fit 3 k-points; 2 divides 4
        self.assertEqual(Q.kpoint_pools(3, 6), 3)
        self.assertEqual(Q.kpoint_pools(1, 8), 1)          # one k-point (a large supercell at Gamma)
        self.assertEqual(Q.kpoint_pools(None, 8), 1)
        self.assertEqual(Q.kpoint_pools(50, 1), 1)
        self.assertEqual(Q.kpoint_pools(50, 7), 7)
        self.assertEqual(Q.kpoint_pools(50, 16, min_procs=4), 4)   # the displaced supercells keep 4 processes a pool

    def test_memory_limits_the_pools(self):
        lib = PseudoLibrary([make_library(tempfile.mkdtemp())])
        est = Q.estimate_size(Q.load_template("hbn"), lib)
        one, four = (Q.memory_with_pools(est, 4, k) for k in (1, 4))
        self.assertGreater(four["total_mb"], one["total_mb"])
        self.assertEqual(four["pools"], 4)
        two = Q.memory_with_pools(est, 4, 2)["total_mb"]
        cap = two * Q.POOL_MEMORY_MARGIN + 0.5              # two pools fit, four do not
        self.assertEqual(Q.kpoint_pools(100, 4, est, cap), 2)
        self.assertEqual(Q.kpoint_pools(100, 4, est, one["total_mb"] * 1.1), 1)
        self.assertEqual(Q.kpoint_pools(100, 4, est, None), 4)        # no limit known: the k-points decide

    def test_each_step_by_its_own_kpoints(self):
        est = {"kpoints_scf_irr": 3, "kpoints_bands": 121, "kpoints_dos_irr": 40}
        self.assertEqual(Q.step_pools(est, 4), {"relax": 2, "scf": 2, "phonons": 2, "bands": 4, "dos": 4})
        self.assertEqual(Q.step_pools({"kpoints_scf": 12}, 4)["scf"], 4)    # no irreducible count: the full mesh


    def test_the_wannier_nscf_on_its_full_mesh(self):
        from unittest import mock
        from prayoga_wannier.runner import nscf_pools
        lib = PseudoLibrary([make_library(tempfile.mkdtemp())])
        qrec = Q.load_template("hbn")
        with mock.patch.object(R, "container_memory_limit_mb", return_value=None):
            self.assertEqual(nscf_pools(qrec, [6, 6, 1], 8, 4, lib), 4)       # 36 k-points on 4 processes
            self.assertEqual(nscf_pools(qrec, [1, 1, 1], 8, 4, lib), 1)       # Gamma only
            self.assertEqual(nscf_pools(qrec, [6, 6, 1], 8, 1, lib), 1)       # one process
            self.assertEqual(nscf_pools(None, [6, 6, 1], 8, 4, lib), 1)
        with mock.patch.object(R, "container_memory_limit_mb", return_value=1.0):
            self.assertEqual(nscf_pools(qrec, [6, 6, 1], 8, 4, lib), 1)       # no room for more than one


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class Runs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.mpirun = os.path.join(self.tmp.name, "mpirun_ok.py")
        with open(self.mpirun, "w") as fh:
            fh.write("import subprocess, sys\nsys.exit(subprocess.call(sys.argv[1:]))\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hbn(self, name, **kw):
        logs = []
        env = dict(os.environ, FAKE_QE="", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        res = R.run_recipe(Q.load_template("hbn"), os.path.join(self.tmp.name, name), self.lib, programs=PROGRAMS,
                           env=env, poll_s=0.05, prefix="hbn", log=logs.append, memory_limit_mb=1e6, **kw)
        cmds = {ln.split("]", 1)[0][1:]: ln for ln in logs if ln.startswith("[") and "-in " in ln}
        return res, cmds, logs

    def test_auto_pools_under_mpi(self):
        est = Q.estimate_size(Q.load_template("hbn"), self.lib)
        want = Q.step_pools(est, 4, 1e6)
        res, cmds, logs = self.run_hbn("auto", nprocs=4, launcher=[sys.executable, self.mpirun])
        self.assertEqual(res.summary["pools"], {k: v for k, v in want.items() if k in ("scf", "bands") and v > 1})
        self.assertIn(f"-nk {want['scf']}", cmds["scf"])
        self.assertIn(f"-nk {want['bands']}", cmds["bands"])
        self.assertNotIn("-nk", cmds["projwfc"])                       # projwfc.x: no pools
        self.assertTrue(any(ln.startswith("[pools]") for ln in logs))

    def test_no_pools_without_mpi_and_a_number_for_every_pw_step(self):
        res, cmds, _ = self.run_hbn("serial", launcher=[])
        self.assertEqual(res.summary["pools"], {})
        self.assertNotIn("-nk", cmds["scf"])
        res, cmds, _ = self.run_hbn("fixed", nprocs=4, launcher=[sys.executable, self.mpirun], pools=2)
        self.assertEqual(res.summary["pools"], {"scf": 2, "bands": 2})
        self.assertIn("-nk 2", cmds["scf"])
        self.assertIn("-nk 2", cmds["bands"])
        res, cmds, _ = self.run_hbn("one", nprocs=4, launcher=[sys.executable, self.mpirun], pools=1)
        self.assertNotIn("-nk", cmds["scf"])
