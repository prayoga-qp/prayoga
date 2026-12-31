# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The QE-5 pilot tools: tools/qe_pilot/report.py (runs against the illustrative projects, rough-time fit) and
tools/qe_pilot/check_server.py (is a server ready to run Quantum ESPRESSO)."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q

TOOLS = os.path.join(_paths.ROOT, "tools", "qe_pilot")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")


def _load(name):
    spec = importlib.util.spec_from_file_location(f"qe_pilot_{name}", os.path.join(TOOLS, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


report = _load("report")


def _zip(path, recipe, seconds=77.0, nprocs=4, xml=True, fallback=None):
    summary = {"recipe": recipe["name"], "nprocs": nprocs, "qe_version": "7.5", "seconds": seconds,
               "steps": {"scf": {"seconds": 40, "iterations": 9}, "bands": {"seconds": 33}, "projwfc": {"seconds": 4}},
               "warnings": []}
    if fallback:
        summary["mpi_fallback"] = fallback
    with zipfile.ZipFile(path, "w") as z:
        z.write(os.path.join(HBN, "qe_scf.out"), "qe_scf.out")
        if xml:
            z.write(os.path.join(HBN, "qe_bands.xml"), "qe_bands.xml")
        z.writestr("recipe.yaml", Q.dump_recipe(recipe))
        z.writestr("qe_run.json", json.dumps(summary))
    return path


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class Report(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def run_report(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = report.main(list(args))
        return code, buf.getvalue()

    def test_same_bands_as_the_project(self):
        z = _zip(os.path.join(self.d, "hbn_qe_run.zip"), Q.load_template("hbn"))
        out = os.path.join(self.d, "out")
        code, text = self.run_report(z, "--out", out)
        self.assertEqual(code, 0, text)
        self.assertIn("OK: max 0.0000 eV", text)
        with open(os.path.join(out, "report.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        r = data["runs"][0]
        self.assertEqual((r["template"], r["template_unchanged"], r["nprocs"], r["kpoints"]), ("hbn", True, 4, 129))
        self.assertEqual(r["reference"]["project"], "hbn-valley")
        self.assertAlmostEqual(r["reference"]["max_diff_eV"], 0.0)
        self.assertGreater(r["estimate"]["work"], 0)
        fit = data["rough_time_fit"]
        self.assertAlmostEqual(fit["factor"], r["actual_over_rough"], places=2)        # one run: its own ratio
        self.assertAlmostEqual(r["rough_s"], Q.rough_seconds(Q.estimate_size(Q.load_template("hbn")), 4), delta=0.1)
        self.assertEqual(fit["speedup"], [])

    def test_parallel_speedup_from_runs_on_different_process_counts(self):
        for n, secs in ((1, 205.0), (2, 105.0), (4, 55.0)):
            _zip(os.path.join(self.d, f"hbn{n}_qe_run.zip"), Q.load_template("hbn"), seconds=secs, nprocs=n)
        out = os.path.join(self.d, "out")
        code, text = self.run_report(self.d, "--out", out)
        self.assertEqual(code, 0, text)
        with open(os.path.join(out, "report.json"), encoding="utf-8") as fh:
            fit = json.load(fh)["rough_time_fit"]
        self.assertEqual(fit["speedup"][0]["seconds"], {"1": 200.0, "2": 100.0, "4": 50.0})
        self.assertAlmostEqual(fit["parallel_exp"], 1.0, places=2)
        self.assertIn("time ~ 1 / nprocs^1.0", text)
        self.assertTrue(os.path.isfile(os.path.join(out, "report.md")))

    def test_changed_recipe_and_mpi_fallback_are_reported(self):
        r = Q.load_template("hbn")
        r["cutoffs"] = {"ecutwfc": 50, "ecutrho": 400}
        _zip(os.path.join(self.d, "a_qe_run.zip"), r, fallback="There are not enough slots")
        code, text = self.run_report(self.d)                       # a folder holding the zips
        self.assertEqual(code, 0)
        self.assertIn("differs from the ready-made 'hbn'", text)
        self.assertIn("MPI fell back to 1", text)
        self.assertIn("No run with both a time", text)              # fallback runs are not used for the fit

    def test_shifted_bands_fail(self):
        with open(os.path.join(HBN, "qe_bands.xml"), encoding="utf-8") as fh:
            tree = fh.read()
        import re
        first = re.search(r"<eigenvalues[^>]*>\s*([-\d.eE+]+)", tree)
        bad = tree[:first.start(1)] + repr(float(first.group(1)) + 0.01) + tree[first.end(1):]   # 0.27 eV, one value
        z = os.path.join(self.d, "hbn_qe_run.zip")
        _zip(z, Q.load_template("hbn"), xml=False)
        with zipfile.ZipFile(z, "a") as zz:
            zz.writestr("qe_bands.xml", bad)
        code, text = self.run_report(z, "--window", "50")
        self.assertEqual(code, 1)
        self.assertIn("DIFFERENT", text)

    def test_bands_from_pw_output(self):
        text = ("     End of band structure calculation\n\n"
                "          k = 0.0000 0.0000 0.0000 (  3241 PWs)   bands (ev):\n\n"
                "   -18.9877  -6.0789  -2.4567  -1.0000\n\n"
                "          k =-0.3333 0.5774 0.0000 (  3240 PWs)   bands (ev):\n\n"
                "   -17.0000-10.1234  -9.8765  -1.5000\n\n"
                "     Writing all to output data dir ./tmp/hbn.save/\n")
        eig = report.bands_from_out(text)
        self.assertEqual(eig.shape, (2, 4))
        self.assertEqual(list(eig[1]), [-17.0, -10.1234, -9.8765, -1.5])
        self.assertIsNone(report.bands_from_out("     ------ SPIN UP ------"))


class CheckServer(unittest.TestCase):
    def run_check(self, folder):
        p = subprocess.run([sys.executable, os.path.join(TOOLS, "check_server.py"), "--library", folder],
                           capture_output=True, text=True, cwd=_paths.ROOT, timeout=120,
                           env=dict(os.environ, PATH=os.pathsep.join(
                               p for p in os.environ.get("PATH", "").split(os.pathsep)
                               if not os.path.isfile(os.path.join(p, "pw.x")))))
        return p.returncode, p.stdout + p.stderr

    def test_empty_library_is_not_ready(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = self.run_check(d)
        self.assertEqual(code, 1, out)
        self.assertIn("pseudopotential library is empty", out)
        self.assertIn("NOT READY", out)

    def test_a_filled_library_is_ready(self):
        with tempfile.TemporaryDirectory() as d:
            make_library(d)
            code, out = self.run_check(d)
        self.assertIn("graphene_quick  READY", out)
        self.assertIn("pw.x not in this container", out)
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
