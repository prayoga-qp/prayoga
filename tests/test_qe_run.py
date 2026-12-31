# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Running a Quantum ESPRESSO recipe (prayoga_dft.qe_run) with a stand-in pw.x / projwfc.x (tests/fake_qe.py, the hBN
illustrative project's files as results): the files SKFitter needs, progress, cancel, time limit, error messages,
checks of the results. With Quantum ESPRESSO installed and PRAYOGA_QE_PSEUDO set to a folder with
C.pbe-n-kjpaw_psl.1.0.0.UPF, RealQuantumEspresso runs the quick graphene recipe for real."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"]}


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class FakeRuns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.work = os.path.join(self.tmp.name, "job")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hbn(self, mode="", recipe=None, **kw):
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN)
        env.setdefault("FAKE_QE_DELAY", "0.01")
        env.update(kw.pop("env", {}))
        return R.run_recipe(recipe or Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env,
                            launcher=[], poll_s=0.05, prefix="hbn", **kw)

    def test_files_and_summary(self):
        steps = []
        res = self.run_hbn(progress=lambda f, m: steps.append((f, m)))
        self.assertEqual(set(res.files), set(Q.SKFITTER_FILES))
        for p in res.files.values():
            self.assertGreater(os.path.getsize(p), 0)
        s = res.summary
        self.assertEqual((s["kpoints_path"], s["bands"], s["electrons"]), (129, 12, 8.0))
        self.assertEqual(s["problems"], [])
        self.assertEqual(s["qe_version"], "7.5")
        self.assertAlmostEqual(s["gap_eV"], 4.67, delta=0.05)            # the Gamma vacuum state (README)
        self.assertEqual(s["steps"]["scf"]["iterations"], 8)
        fr = [f for f, _ in steps]
        self.assertEqual(fr, sorted(fr))
        self.assertEqual(steps[-1], (1.0, "done"))
        self.assertTrue(any("bands: k-point" in m for _, m in steps))
        self.assertTrue(any("SCF iteration" in m for _, m in steps))
        left = sorted(os.listdir(self.work))                               # scratch and pseudo copies removed
        self.assertNotIn("qe_scratch", left)
        self.assertNotIn("qe_pseudo", left)
        self.assertFalse([f for f in left if f.startswith("qe_proj.")])
        self.assertIn("qe_run.json", left)
        with open(res.files["qe_bands.in"]) as fh:
            self.assertIn("pseudo_dir = './qe_pseudo'", fh.read())
        self.run_hbn()                                                     # the same folder again: fine

    def test_keep_pdos(self):
        """projwfc.x's density-of-states files: removed by default, kept in qe_pdos/ on request (the DFT module)."""
        self.run_hbn()
        self.assertFalse(os.path.exists(os.path.join(self.work, R.PDOS_DIR)))
        self.assertFalse([f for f in os.listdir(self.work) if ".pdos_" in f])
        shutil.rmtree(self.work)
        res = self.run_hbn(keep_pdos=True)
        kept = os.listdir(os.path.join(res.workdir, R.PDOS_DIR))
        self.assertTrue(kept and all(".pdos_" in f for f in kept), kept)
        self.assertFalse([f for f in os.listdir(self.work) if ".pdos_" in f])
        shutil.rmtree(self.work)
        self.run_hbn(keep_pdos=True)                    # a work folder of an earlier run: no stale qe_pdos left over

    def test_failed_dos_projections_keep_the_run(self):
        """projwfc.x on the DOS k-mesh stops ("d_matrix: D_S not orthogonal", the CrSb / MnTe runs of 23 Dec 2026) or
        writes no DOS: the SCF, bands and band projections are kept, the run succeeds with a warning and no DOS."""
        r = Q.load_template("hbn")
        r["dos"] = True
        for mode, said in (("dosfail", "d_matrix"), ("nodos", "wrote no density of states")):
            with self.subTest(mode=mode):
                shutil.rmtree(self.work, ignore_errors=True)
                res = self.run_hbn(mode, recipe=r)
                self.assertNotIn(R.DOS_FILE, res.files)
                self.assertTrue(set(Q.SKFITTER_FILES) <= set(res.files))
                w = [x for x in res.summary["warnings"] if x.startswith("density of states:")]
                self.assertEqual(len(w), 1, res.summary["warnings"])
                self.assertIn(said, w[0])
                self.assertIn("kept the SCF, the bands and the band projections", w[0])
                self.assertEqual("write it with its ibrav" in w[0], mode == "dosfail")
                self.assertNotIn("dos", res.summary)
        shutil.rmtree(self.work, ignore_errors=True)
        res = self.run_hbn(recipe=r)                                      # the DOS when projwfc.x writes it
        self.assertIn(R.DOS_FILE, res.files)

    def test_keep_scratch(self):
        self.run_hbn(keep_scratch=True)
        self.assertTrue(os.path.isdir(os.path.join(self.work, "qe_scratch", "hbn.save")))
        self.assertTrue(os.path.isfile(os.path.join(self.work, "qe_pseudo", "B.pbe-n-kjpaw_psl.1.0.0.UPF")))

    def test_refuses_a_folder_with_other_files(self):
        os.makedirs(os.path.join(self.work, "tmp"))
        open(os.path.join(self.work, "notes.txt"), "w").close()
        with self.assertRaises(ValueError):
            self.run_hbn()
        self.assertTrue(os.path.isdir(os.path.join(self.work, "tmp")))

    def test_failures_are_explained(self):
        cases = {"crash": ("cholesky", "diagonalization"), "oom": ("out of memory", "out of memory"),
                 "noconv": ("did not converge", "mixing_beta"), "noxml": ("no XML", ""),
                 "noproj": ("no projections", "atomic wavefunctions")}
        for mode, (reason, hint) in cases.items():
            with self.subTest(mode=mode):
                shutil.rmtree(self.work, ignore_errors=True)
                with self.assertRaises(R.QERunError) as ctx:
                    self.run_hbn(mode)
                e = ctx.exception
                self.assertIn(reason, e.reason + " " + e.hint)
                self.assertIn(hint, e.hint)
                self.assertTrue(e.to_dict()["step"])

    def _mpirun(self, broken: bool):
        """A stand-in mpirun: one that cannot start anything (as Open MPI does when it finds no slots or cannot start
        its daemons), or one that just runs the program."""
        path = os.path.join(self.tmp.name, "mpirun_broken.py" if broken else "mpirun_ok.py")
        with open(path, "w") as fh:
            if broken:
                fh.write("import sys\nsys.stderr.write('-----\\nThere are not enough slots available in the system '"
                         "'to satisfy the 2 slots\\n-----\\n')\nsys.exit(1)\n")
            else:
                # runs the program and waits for it (os.exec* would not wait on Windows: there it starts a new
                # process and returns at once, leaving the program writing into the work folder)
                fh.write("import subprocess, sys\nsys.exit(subprocess.call(sys.argv[1:]))\n")
        return [sys.executable, path]

    def test_mpi_that_cannot_start_falls_back_to_one_process(self):
        env = dict(os.environ, FAKE_QE="", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        logs = []
        res = R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, nprocs=2,
                           launcher=self._mpirun(broken=True), poll_s=0.05, prefix="hbn", log=logs.append)
        s = res.summary
        self.assertEqual((s["nprocs"], s["launcher"], s["problems"]), (1, [], []))
        self.assertIn("not enough slots", s["mpi_fallback"])
        self.assertTrue(any("MPI could not start 2 processes" in w for w in s["warnings"]))
        self.assertEqual(set(res.files), set(Q.SKFITTER_FILES))
        self.assertTrue(any("MPI could not start" in m for m in logs))

    def test_a_program_error_under_mpi_is_not_retried(self):
        env = dict(os.environ, FAKE_QE="crash", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        logs = []
        with self.assertRaises(R.QERunError) as cm:
            R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, nprocs=2,
                         launcher=self._mpirun(broken=False), poll_s=0.05, prefix="hbn", log=logs.append)
        self.assertEqual(cm.exception.step, "scf")
        self.assertFalse(any("MPI could not start" in m for m in logs))

    def test_an_aborted_bands_run_is_retried_with_cg(self):
        """Open MPI's report of one process calling MPI_Abort (a pw.x error whose box went to that process's CRASH
        file) is not an MPI start-up problem: the bands run is tried again with cg, and if that fails too the hint
        says what usually causes it."""
        env = dict(os.environ, FAKE_QE="abort", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        res = R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, poll_s=0.05,
                           prefix="hbn")
        self.assertTrue(any("one MPI process stopped with an error" in w and "'cg'" in w for w in res.summary["warnings"]))
        shutil.rmtree(self.work, ignore_errors=True)
        env["FAKE_QE"] = "abortcg"
        with self.assertRaises(R.QERunError) as cm:
            R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, poll_s=0.05,
                         prefix="hbn")
        e = cm.exception
        self.assertEqual(e.step, "bands")
        self.assertNotIn("MPI could not start", e.hint)
        self.assertIn("CRASH", e.hint)
        self.assertIn("ecutrho", e.hint)

    def test_the_crash_file_is_reported(self):
        """The failing process's CRASH file: its message is the reason, and the file goes with the output."""
        env = dict(os.environ, FAKE_QE="abortcrash", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        with self.assertRaises(R.QERunError) as cm:
            R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, poll_s=0.05,
                         prefix="hbn")
        e = cm.exception
        self.assertIn("S matrix not positive definite", e.reason)
        self.assertIn("--- CRASH ---", e.tail)

    def test_bands_diagonalization_is_for_the_bands_runs_only(self):
        r = Q.load_template("hbn")
        r["bands"]["diagonalization"] = "cg"
        r["dos"] = True
        ins = Q.render_inputs(r)
        self.assertNotIn("diagonalization", ins["scf.in"])
        self.assertIn("diagonalization = 'cg'", ins["qe_bands.in"])
        self.assertIn("diagonalization = 'cg'", ins["dos_nscf.in"])
        r["bands"]["diagonalization"] = "lanczos"
        self.assertTrue(any(i.code == "bands.diagonalization" for i in Q.errors(Q.normalize(r)[1])))
        r["bands"]["diagonalization"] = "cg"            # a bands run that already says cg is not retried
        env = dict(os.environ, FAKE_QE="abort", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        r.pop("dos")
        res = R.run_recipe(r, self.work, self.lib, programs=PROGRAMS, env=env, poll_s=0.05, prefix="hbn")
        self.assertFalse(any("'cg'" in w for w in res.summary["warnings"]))

    def test_bands_from_an_earlier_scf(self):
        """A run from an earlier run's charge density: no SCF, that run's prefix and SCF output, the bands on."""
        env = dict(os.environ, FAKE_QE="", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        first = R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, poll_s=0.05,
                             prefix="first", keep_density=True)
        dens = first.files[R.DENSITY_FILE]
        self.assertEqual(R.density_prefix(dens), "first")
        keep = os.path.join(self.tmp.name, "kept")
        os.makedirs(keep)
        shutil.copy(dens, keep)
        shutil.copy(os.path.join(self.work, "qe_scf.out"), keep)
        r = Q.load_template("hbn")
        r["bands"]["diagonalization"] = "cg"
        logs = []
        res = R.run_recipe(r, os.path.join(self.tmp.name, "second"), self.lib, programs=PROGRAMS, env=env,
                           poll_s=0.05, prefix="second", log=logs.append,
                           scf_from={"density_zip": os.path.join(keep, R.DENSITY_FILE),
                                     "scf_out": os.path.join(keep, "qe_scf.out"), "job_id": "j1"})
        self.assertNotIn("scf", res.summary["steps"])
        self.assertIn("bands", res.summary["steps"])
        self.assertEqual(res.summary["scf_from"], {"job_id": "j1", "mode": "reuse"})
        self.assertTrue(any("earlier run's charge density" in m for m in logs))
        with open(os.path.join(self.tmp.name, "second", "qe_bands.in")) as fh:
            self.assertIn("prefix = 'first'", fh.read())
        self.assertEqual(set(res.files) & set(Q.SKFITTER_FILES), set(Q.SKFITTER_FILES))
        r["relax"] = {}
        with self.assertRaises(ValueError):
            R.run_recipe(r, os.path.join(self.tmp.name, "third"), self.lib, programs=PROGRAMS, env=env,
                         poll_s=0.05, scf_from={"density_zip": os.path.join(keep, R.DENSITY_FILE),
                                                "scf_out": os.path.join(keep, "qe_scf.out")})

    def test_continue_an_earlier_scf(self):
        """scf_mode 'continue' (P2): the SCF runs again from the earlier run's charge density (startingpot 'file'),
        with its own conv_thr, k-mesh and bands; then bands, projections; the new density is kept."""
        env = dict(os.environ, FAKE_QE="", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        first = R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, poll_s=0.05,
                             prefix="first", keep_density=True)
        keep = os.path.join(self.tmp.name, "kept")
        os.makedirs(keep)
        shutil.copy(first.files[R.DENSITY_FILE], keep)
        r = Q.load_template("hbn")
        r.setdefault("electrons", {})["conv_thr"] = 1e-12
        r["scf"] = dict(r.get("scf") or {}, kmesh=[9, 9, 1])
        r.setdefault("extra", {}).setdefault("electrons", {})["startingpot"] = "atomic"    # replaced: the run continues
        logs = []
        second = os.path.join(self.tmp.name, "second")
        res = R.run_recipe(r, second, self.lib, programs=PROGRAMS, env=env, poll_s=0.05, prefix="second",
                           log=logs.append, keep_density=True, scf_mode="continue",
                           scf_from={"density_zip": os.path.join(keep, R.DENSITY_FILE), "job_id": "j1"})
        self.assertIn("scf", res.summary["steps"])
        self.assertIn("bands", res.summary["steps"])
        self.assertEqual(res.summary["scf_from"], {"job_id": "j1", "mode": "continue", "density_read": True,
                                                   "iterations": res.summary["steps"]["scf"]["iterations"]})
        self.assertTrue(any("continued from an earlier run's charge density" in m for m in logs))
        self.assertTrue(any("started from the earlier charge density: converged in" in m for m in logs))
        self.assertFalse(any("did not say it read" in w for w in res.summary["warnings"]))
        with open(os.path.join(second, "qe_scf.out")) as fh:
            self.assertIn(R.DENSITY_READ, fh.read())
        quiet = dict(env, FAKE_QE="nodensread")                       # pw.x does not say it read it: a warning
        res2 = R.run_recipe(r, os.path.join(self.tmp.name, "quiet"), self.lib, programs=PROGRAMS, env=quiet, poll_s=0.05,
                            scf_mode="continue", scf_from={"density_zip": os.path.join(keep, R.DENSITY_FILE)})
        self.assertFalse(res2.summary["scf_from"]["density_read"])
        self.assertTrue(any("did not say it read the earlier charge density" in w for w in res2.summary["warnings"]))
        with open(os.path.join(second, "scf.in")) as fh:
            scf = fh.read()
        self.assertEqual(scf.count("startingpot"), 1)
        self.assertIn("startingpot = 'file'", scf.split("&ELECTRONS")[1].split("/")[0])
        self.assertIn("prefix = 'first'", scf)
        self.assertIn("9 9 1", scf.split("K_POINTS")[1])
        self.assertIn(R.DENSITY_FILE, res.files)                       # its own density: a run can continue from it
        self.assertEqual(R.density_prefix(res.files[R.DENSITY_FILE]), "first")
        with self.assertRaises(ValueError):
            R.run_recipe(r, os.path.join(self.tmp.name, "third"), self.lib, programs=PROGRAMS, env=env, poll_s=0.05,
                         scf_mode="again", scf_from={"density_zip": os.path.join(keep, R.DENSITY_FILE)})

    def test_start_from_density(self):
        text = "&CONTROL\n  calculation = 'scf'\n/\n&ELECTRONS\n  conv_thr = 1d-10\n  startingpot = 'atomic'\n/\n"
        out = R.start_from_density(text)
        self.assertEqual(out.count("startingpot"), 1)
        self.assertTrue(out.split("&ELECTRONS\n")[1].startswith("  startingpot = 'file'\n"))
        self.assertIn("conv_thr = 1d-10", out)
        with self.assertRaises(ValueError):
            R.start_from_density("&CONTROL\n/\n")

    def test_mpi_settings_and_messages(self):
        self.assertTrue(R.program_started("     Program PWSCF v.7.5 starts on  1Oct2026"))
        self.assertFalse(R.program_started("prterun was unable to launch the specified application"))
        self.assertEqual(R.explain("Program aborted"), "")             # 'aborted' is not an MPI start-up problem
        self.assertIn("MPI could not start", R.explain("There are not enough slots available"))
        self.assertIn("MPI could not start", R.explain("prterun was unable to launch"))
        self.assertNotIn("MPI could not start", R.explain('prterun has exited due to process rank 6 with PID 0 on node '
                                                          'x calling "abort"'))
        self.assertEqual(R.mpi_message("-----\nmpirun was unable\nto launch\n-----\nmore\n", n=2),
                         "mpirun was unable to launch")
        self.assertEqual(R.MPI_ENV["PRTE_MCA_rmaps_default_mapping_policy"], ":oversubscribe")

    def test_cancel(self):
        flag = threading.Event()
        threading.Timer(0.4, flag.set).start()
        t0 = time.monotonic()
        with self.assertRaises(R.Cancelled):
            self.run_hbn("slow", cancelled=flag.is_set, env={"FAKE_QE_DELAY": "0.05"})
        self.assertLess(time.monotonic() - t0, 5)
        self.assertFalse(os.path.exists(os.path.join(self.work, "qe_scratch")))

    def test_time_limit_stops_a_program_that_ignores_exit(self):
        t0 = time.monotonic()
        with self.assertRaises(R.QERunError) as ctx:
            self.run_hbn("ignore_exit", timeout_s=0.3, stop_grace_s=0.3, env={"FAKE_QE_DELAY": "0.05"})
        self.assertIn("time limit", ctx.exception.reason)
        self.assertLess(time.monotonic() - t0, 10)

    def test_recipe_errors_stop_before_running(self):
        r = Q.load_template("hbn")
        r["extra"] = {"control": {"outdir": "/etc"}}
        with self.assertRaises(Q.RecipeError):
            self.run_hbn(recipe=r)
        self.assertFalse(os.path.exists(self.work))

    def test_results_must_fit_the_recipe(self):
        r = Q.load_template("hbn")
        r["bands"]["nbnd"] = 14                                            # the stand-in still gives 12
        with self.assertRaises(R.QERunError) as ctx:
            self.run_hbn(recipe=r)
        self.assertIn("asked for 14", ctx.exception.reason)

    def test_missing_program(self):
        with self.assertRaises(R.QERunError) as ctx:
            R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs={"pw.x": ["no-such-pw.x"]},
                         launcher=[])
        self.assertIn("not found", ctx.exception.reason)

    def test_error_box(self):
        text = (" %%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%\n"
                "     Error in routine read_upf (2):\n     file C.UPF not found\n"
                " %%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%\n")
        self.assertEqual(R.qe_error_message(text), "Error in routine read_upf (2): file C.UPF not found")
        self.assertIn("pseudopotential", R.explain(text))

    def test_command_line_check_only(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = R.main(["hbn", "--library", os.path.join(self.tmp.name, "pseudo"), "--out", self.work,
                         "--check-only"])
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(os.listdir(self.work)), sorted(Q.INPUT_FILES))
        self.assertIn("plane waves", buf.getvalue())
        bad = os.path.join(self.tmp.name, "bad.yaml")
        r = Q.load_template("hbn")
        r["cutoffs"]["ecutrho"] = 100
        with open(bad, "w") as fh:
            fh.write(Q.dump_recipe(r))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(R.main([bad, "--library", os.path.join(self.tmp.name, "pseudo"), "--check-only"]), 2)

    def test_command_line_run(self):
        import contextlib
        import io
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        if os.name != "posix":
            self.skipTest("stand-in programs as executables need a POSIX shell")
        for prog, arg in (("pw.x", "pw"), ("projwfc.x", "projwfc")):
            path = os.path.join(bindir, prog)
            with open(path, "w") as fh:
                fh.write(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" {arg} "$@"\n')
            os.chmod(path, 0o755)
        old = dict(os.environ)
        os.environ.update(FAKE_QE="", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.001")
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = R.main(["hbn", "--library", os.path.join(self.tmp.name, "pseudo"), "--out", self.work,
                             "--qe-bin", bindir, "--zip"])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("129 k-points x 12 bands", buf.getvalue())
        self.assertTrue(os.path.isfile(self.work + "_skfitter.zip"))

    @unittest.skipUnless(_paths.HAS_SCIENCE, "needs skfitter.py (pymatgen, WannierBerri)")
    def test_skfitter_reads_the_result(self):
        res = self.run_hbn()
        v = R.verify_with_skfitter(res.workdir)
        self.assertEqual((v["nk"], v["nbands"] >= 4, v["has_projection"]), (129, True, True))


def _real_qe():
    pseudo = os.environ.get("PRAYOGA_QE_PSEUDO")
    return bool(pseudo and shutil.which("pw.x") and shutil.which("projwfc.x")
                and os.path.isfile(os.path.join(pseudo, "C.pbe-n-kjpaw_psl.1.0.0.UPF")))


class ScfConvergenceHint(unittest.TestCase):
    """The advice for an SCF stopped at electron_maxstep follows where its estimated accuracy ended and its trend
    (a stand-in history: a toy cell stopped at 1.1e-9 Ry against conv_thr 1e-9, still converging)."""

    @staticmethod
    def history(acc, conv=1e-8):
        return "\n".join([f"     scf convergence threshold =      {conv:.1E}"]
                         + [f"     estimated scf accuracy    <       {a:.8E} Ry" for a in acc]
                         + [f"     convergence NOT achieved after {len(acc):3d} iterations: stopping", "   JOB DONE."])

    def test_nearly_converged_at_maxstep(self):
        path = os.path.join(_paths.ROOT, "tests", "data", "qe_scf_history", "toy_pbe_maxstep.out")
        text = open(path, encoding="utf-8").read()
        h = R.scf_convergence(text)
        self.assertEqual((h["conv_thr"], h["iterations"], h["trend"], len(h["accuracy"])), (1e-9, 100, "falling", 100))
        self.assertAlmostEqual(h["accuracy"][-1], 1.1e-9)
        hint = R.explain(text)
        self.assertTrue(hint.startswith("the SCF is nearly converged"), hint)
        self.assertIn("raise extra.electrons.electron_maxstep or restart from the saved density", hint)
        self.assertIn("1.1e-09 Ry against conv_thr 1e-09 Ry after 100 iterations", hint)
        self.assertNotIn("mixing_beta", hint)

    def test_slow_oscillating_stalled(self):
        slow = R.explain(self.history([10.0 ** (-2 - k / 4) for k in range(17)], conv=1e-9))   # 1e-6: 1000 x away
        self.assertIn("still converging, slowly", slow)
        self.assertIn("electron_maxstep", slow)
        osc = R.explain(self.history([1e-3, 1e-4, 1e-5] + [3e-6, 8e-6, 2e-6, 9e-6, 3e-6, 7e-6, 2e-6, 8e-6]))
        self.assertIn("oscillates", osc)
        self.assertIn("mixing_beta (e.g. 0.1)", osc)
        stalled = R.explain(self.history([1e-3, 1e-4] + [5e-7] * 10, conv=1e-9))
        self.assertIn("stalled", stalled)
        self.assertIn("mixing_beta", stalled)
        near_but_rising = R.explain(self.history([1e-6, 1e-7, 5e-8, 3e-8, 2e-8, 1.5e-8, 5e-8], conv=1e-8))
        self.assertNotIn("nearly converged", near_but_rising)
        # no history (or no threshold printed): the general advice
        self.assertIn("mixing_beta", R.explain("     convergence NOT achieved after 100 iterations: stopping"))


@unittest.skipUnless(_real_qe() or os.environ.get("PRAYOGA_QE_REQUIRED"),
                     "needs Quantum ESPRESSO (pw.x, projwfc.x) and PRAYOGA_QE_PSEUDO")
class RealQuantumEspresso(unittest.TestCase):
    def test_graphene_quick(self):
        lib = PseudoLibrary([os.environ["PRAYOGA_QE_PSEUDO"]])
        with tempfile.TemporaryDirectory() as d:
            nprocs = int(os.environ.get("PRAYOGA_QE_NP", "2"))
            try:
                res = R.run_recipe(Q.load_template("graphene_quick"), os.path.join(d, "job"), lib, nprocs=nprocs,
                                   prefix="graphene_quick", timeout_s=900, log=print)
            except R.QERunError as exc:                                    # show what the program printed
                self.fail(f"{exc}\n--- end of the output ---\n{exc.tail}")
            s = res.summary
            if s.get("mpi_fallback"):                                      # visible in the CI log
                print(f"WARNING: MPI could not start {nprocs} processes, ran on 1: {s['mpi_fallback']}")
            self.assertEqual((s["kpoints_path"], s["bands"], s["electrons"], s["problems"]), (57, 12, 8.0, []))
            self.assertLess(s["gap_eV"], 0.1)                              # the Dirac point at K
            print("summary:", s)
            if _paths.HAS_SCIENCE:
                v = R.verify_with_skfitter(res.workdir)
                self.assertEqual((v["nk"], v["has_projection"]), (57, True))
                print("SKFitter:", v)


if __name__ == "__main__":
    unittest.main()
