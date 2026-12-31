# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum ESPRESSO and memory (roadmap item 7): the 11.64 deg twisted bilayer (292 atoms, PAW, rev-vdW-DF2, nbnd 620,
45 / 360 Ry, 24 MPI processes, Davidson; 22 Nov 2026) was killed three times at the first SCF iteration, and the job
said so badly - its error text was the vdW-DF citation box and the hint "MPI could not start the processes".

- the error text skips Quantum ESPRESSO's citation / information boxes; a process killed by signal 9 is reported as
  out of memory with the processes, the diagonaliser, pw.x's own estimate and what was available, and advice (tqr for
  PAW augmentation, ppcg / paro, fewer processes, QE_MEMORY - not WORKER_MEMORY);
- the runner reads pw.x's start-up estimate and stops a run that cannot fit before it is killed (memory guard);
- the recipe's size estimate gives the memory of the SCF on N processes (memory_need), and the server's check warns
  the 292-atom cell before it starts.
tests/fixtures/qe_oom_tbg: the recipe and a shortened qe_scf.out (start, pseudopotential and memory report, end) and
qe_scf.out.err of one of the three runs."""
import os
import shutil
import sys
import tempfile
import unittest

import yaml

import _paths

import prayoga_dft.qe as Q
import prayoga_dft.qe_run as R

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "qe_oom_tbg")
GB = 1024.0

# a stand-in PAW file for carbon with pslibrary's projectors (two s, two p: 8 projector functions per atom)
C_PAW = """<UPF version="2.0.1">
<PP_HEADER generated="test" element="C" pseudo_type="PAW" relativistic="scalar" has_so="F"
 functional="PBE" z_valence="4.0" wfc_cutoff="40.0" rho_cutoff="320.0" number_of_wfc="2" number_of_proj="4"/>
<PP_NONLOCAL>
<PP_BETA.1 type="real" size="10" angular_momentum="0"> </PP_BETA.1>
<PP_BETA.2 type="real" size="10" angular_momentum="0"> </PP_BETA.2>
<PP_BETA.3 type="real" size="10" angular_momentum="1"> </PP_BETA.3>
<PP_BETA.4 type="real" size="10" angular_momentum="1"> </PP_BETA.4>
</PP_NONLOCAL>
<PP_PSWFC>
<PP_CHI.1 label="2S" l="0"> </PP_CHI.1>
<PP_CHI.2 label="2P" l="1"> </PP_CHI.2>
</PP_PSWFC>
</UPF>
"""


def _text():
    return "".join(open(os.path.join(FIX, n), encoding="utf-8").read() + "\n" for n in ("qe_scf.out", "qe_scf.out.err"))


def _tbg_recipe():
    with open(os.path.join(FIX, "recipe.yaml"), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _pseudos():
    info = Q.read_upf_info(C_PAW)
    info["file"] = "C.pbe-n-kjpaw_psl.1.0.0.UPF"
    return {"C.pbe-n-kjpaw_psl.1.0.0.UPF": info}


class ErrorText(unittest.TestCase):
    def test_citation_boxes_are_not_the_error(self):
        text = _text()
        self.assertIn("Please cite", text)                    # the vdW-DF boxes are there
        self.assertEqual(R.qe_error_message(text), "")
        box = (" " + "%" * 70 + "\n     Error in routine read_upf (2):\n     file C.UPF not found\n "
               + "%" * 70 + "\n")
        self.assertEqual(R.qe_error_message(text + box), "Error in routine read_upf (2): file C.UPF not found")

    def test_a_killed_process_is_memory_not_mpi(self):
        hint = R.explain(_text())
        self.assertNotIn("MPI could not start", hint)
        self.assertIn("out of memory", hint)
        self.assertIn("tqr", hint)                            # PAW augmentation is most of the per-process peak here
        self.assertIn("ppcg", hint)
        self.assertIn("fewer MPI processes than 24", hint)
        self.assertIn("QE_MEMORY", hint)

    def test_the_memory_report(self):
        rep = R.qe_memory_report(_text())
        self.assertEqual(rep["nprocs"], 24)
        self.assertAlmostEqual(rep["estimate_total_mb"] / GB, 44.65, places=2)
        self.assertAlmostEqual(rep["estimate_max_per_process_mb"] / GB, 1.86, places=2)
        self.assertEqual(rep["available_start_mb"], 48441)
        self.assertEqual(rep["available_last_mb"], 26088)
        self.assertEqual(rep["diagonalization"], "david")
        self.assertTrue(rep["augmentation"] and rep["killed"])
        self.assertAlmostEqual(rep["augmentation_mb"], 1268.5)
        self.assertEqual(rep["iteration"], 1)
        story = R.memory_story(rep, 36 * GB)
        self.assertIn("24 MPI processes", story)
        self.assertIn("Davidson", story)
        self.assertIn("44.6 GB", story)
        self.assertIn("limit: 36.0 GB", story)

    def test_the_guard_would_have_stopped_all_three_runs(self):
        rep = R.qe_memory_report(_text())
        for limit, avail in ((36 * GB, 42308), (50 * GB, 48441), (50 * GB, 53502), (None, 42308)):
            v = R.memory_check({**rep, "available_start_mb": avail}, limit)
            self.assertTrue(v["stop"], (limit, avail, v))
        small = {**rep, "estimate_total_mb": 2000.0, "nprocs": 4}  # a small run on the same machine: no stop
        v = R.memory_check(small, 36 * GB)
        self.assertFalse(v["stop"] or v["warn"])
        near = {**rep, "estimate_total_mb": 30 * GB}               # 30 GB + 24 x 0.25 fits 36 GB, + 24 x 0.75 does not
        v = R.memory_check(near, 36 * GB)
        self.assertTrue(v["warn"] and not v["stop"])


# graphene_quick in the QE worker image on a GitHub runner (ci-speed, 21 Dec 2026): pw.x's own numbers on 2 processes
SMALL = {"nprocs": 2, "estimate_total_mb": 86.82, "estimate_max_per_process_mb": 43.41, "augmentation_mb": 21.0,
         "available_start_mb": 410.0, "diagonalization": "david", "augmentation": True}


class SmallCells(unittest.TestCase):
    """The per-process allowance scales with the arrays, and the machine's memory is read by the runner itself
    (MemAvailable, the cgroup) rather than taken from pw.x's figure alone."""

    def test_the_allowance_scales(self):
        self.assertAlmostEqual(Q.process_overhead_mb(43.41), 150 + 1.05 * 43.41)
        self.assertEqual(Q.process_overhead_mb(576.03), 750.0)         # the 292-atom cell: the measured value
        self.assertEqual(Q.process_overhead_mb(None), 750.0)
        self.assertLess(R.process_overhead(SMALL), 200)

    def test_a_tiny_cell_with_2_gb_free_passes(self):
        v = R.memory_check(SMALL, None, {"available_mb": 2048.0})
        self.assertFalse(v["stop"] or v["warn"], v)
        self.assertLess(v["need_mb"], 500)
        v = R.memory_check(SMALL, 4 * GB, {"available_mb": 14000.0})  # pw.x's 0.4 GB is not the machine's figure
        self.assertFalse(v["stop"] or v["warn"], v)
        v = R.memory_check(SMALL, None)                                 # only pw.x's figure: a warning, no stop
        self.assertTrue(v["warn"] and not v["stop"], v)
        self.assertIn("when pw.x started (0.4 GB)", v["message"])

    def test_the_container_limit_still_stops_it(self):
        m = {"available_mb": 14000.0, "cgroup_max_mb": 1024.0, "cgroup_used_mb": 900.0, "cgroup_free_mb": 124.0}
        v = R.memory_check(SMALL, None, m)
        self.assertTrue(v["stop"], v)
        self.assertIn("what is left of the container's memory limit (0.1 GB)", v["message"])

    def test_the_machine_figures(self):
        m = R.machine_memory()
        self.assertEqual(set(m), {"available_mb", "cgroup_max_mb", "cgroup_used_mb", "cgroup_free_mb"})
        if sys.platform.startswith("linux"):
            self.assertGreater(m["available_mb"], 0)
        line = R.memory_figures({"available_mb": 14000.0, "cgroup_max_mb": None, "cgroup_used_mb": 300.0}, SMALL)
        self.assertEqual(line, "memory: MemAvailable 13.7 GB (/proc/meminfo), container limit none (cgroup), "
                               "container use 0.3 GB; pw.x reported 0.4 GB available when it started")

    def test_the_big_cell_is_still_stopped(self):
        rep = R.qe_memory_report(_text())
        v = R.memory_check(rep, 36 * GB, {"available_mb": 60000.0})
        self.assertTrue(v["stop"] and v["overhead_mb"] == 750.0, v)


HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class Runner(unittest.TestCase):
    """The memory guard and the killed-process message through run_recipe with the stand-in pw.x."""

    def setUp(self):
        from _qe_fixtures import make_library
        from prayoga_dft.qe_library import PseudoLibrary
        self.tmp = tempfile.TemporaryDirectory()
        self.work = os.path.join(self.tmp.name, "job")
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, mode, **kw):
        fq = os.path.join(HERE, "fake_qe.py")
        progs = {"pw.x": [sys.executable, fq, "pw"], "projwfc.x": [sys.executable, fq, "projwfc"]}
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.002")
        return R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=progs, launcher=[], poll_s=0.05,
                            prefix="hbn", env=env, **kw)

    def test_the_guard_stops_a_run_that_cannot_fit(self):
        with self.assertRaises(R.QERunError) as cm:
            self._run("bigmem", memory_limit_mb=36 * GB)
        e = cm.exception
        self.assertIn("stopped before running out of memory", e.reason)
        self.assertIn("44.6 GB on 24 processes", e.reason)
        self.assertIn("QE_MEMORY", e.reason + e.hint)
        self.assertIn("tqr", e.hint)

    def test_a_tiny_run_goes_on_and_logs_the_figures(self):
        lines = []
        res = self._run("smallmem", log=lines.append)
        self.assertEqual(list(res.summary["steps"])[:1], ["scf"])
        mem = [x for x in lines if "MemAvailable" in x]
        self.assertTrue(mem and "pw.x reported 0.4 GB available" in mem[0], lines[:10])
        self.assertFalse(res.summary["memory_checks"]["scf"]["stop"])
        self.assertIn("available_mb", res.summary["memory_machine"])

    def test_the_guard_can_be_switched_off(self):
        old = os.environ.get("PRAYOGA_QE_MEMORY_GUARD")
        os.environ["PRAYOGA_QE_MEMORY_GUARD"] = "0"
        try:
            with self.assertRaises(R.QERunError) as cm:
                self._run("bigmemkill", memory_limit_mb=36 * GB)
        finally:
            if old is None:
                os.environ.pop("PRAYOGA_QE_MEMORY_GUARD", None)
            else:
                os.environ["PRAYOGA_QE_MEMORY_GUARD"] = old
        e = cm.exception
        self.assertIn("killed by the system (signal 9): out of memory", e.reason)
        self.assertIn("24 MPI processes", e.reason)
        self.assertNotIn("MPI could not start", e.hint)


class Estimate(unittest.TestCase):
    def test_projectors_are_read(self):
        self.assertEqual(Q.read_upf_info(C_PAW)["beta_l"], [0, 0, 1, 1])
        v1 = ("<PP_HEADER>\n   0   Version Number\n  C   Element\n   US   Ultrasoft\n</PP_HEADER>\n<PP_BETA>\n"
              "    1    0   Beta  L\n</PP_BETA>\n<PP_BETA>\n    2    1   Beta  L\n</PP_BETA>\n")
        self.assertEqual(Q.read_upf_info(v1)["beta_l"], [0, 1])

    def test_the_twisted_bilayer_needs_more_than_the_worker_has(self):
        """The model against pw.x's own report of this cell: arrays ~46 GB (pw.x: 44.6 GB), the augmentation charges
        the largest work array (pw.x: addusdens 1.27 GB of 1.86 GB per process); with 24 processes' own memory ~63 GB.
        tqr and fewer processes bring it under 40 GB."""
        est = Q.estimate_size(_tbg_recipe(), _pseudos())
        need = Q.memory_need(est, 24)
        self.assertTrue(43 * GB < need["arrays_mb"] < 50 * GB, need)
        self.assertTrue(need["largest_work"].startswith("augmentation"))
        self.assertGreater(need["total_mb"], 60 * GB)
        r = _tbg_recipe()
        r.setdefault("extra", {}).setdefault("electrons", {})["tqr"] = True
        self.assertEqual([i for i in Q.check_recipe(r, pseudos=_pseudos()) if i.level == "error"], [])
        lean = Q.memory_need(Q.estimate_size(r, _pseudos()), 12)
        self.assertLess(lean["total_mb"], 40 * GB)
        self.assertTrue(lean["largest_work"].startswith("diagonaliser"))
        self.assertIn("tqr = true", Q.render_inputs(r, pseudos=_pseudos())["scf.in"].replace(".true.", "true"))
        advice = Q.memory_need_advice(need)
        self.assertIn("tqr", advice)
        self.assertIn("ppcg", advice)


if __name__ == "__main__":
    unittest.main()
