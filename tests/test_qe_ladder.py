# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The SCF convergence ladder (a QE recipe's `convergence`; prayoga_dft.qe_ladder, the runner in qe_run): the
recipe field, its checks and pw.x lines; the stall rule, the accepted level and the energy statistics on made-up
sequences and on synthetic traces of stalled SCFs (tests/data/scf_ladder, made by its make_traces.py); runs with the stand-in pw.x (tests/fake_qe.py:
converging, stalling - with and without a complete save at the soft exit -, reaching max_iterations, failing and then
continued from its kept density, and a pw.x that ignores the soft exit)."""
import csv
import os
import shutil
import sys
import tempfile
import unittest

import pytest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_ladder as L
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

DATA = os.path.join(_paths.ROOT, "tests", "data", "scf_ladder")
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"]}
LADDER = {"accept": [1e-8, 1e-7, 1e-6]}


def trace(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        rows = list(csv.DictReader(ln for ln in fh if not ln.startswith("#")))
    return [{"iteration": int(r["iteration"]), "energy_Ry": float(r["total_energy_Ry"]),
             "accuracy_Ry": float(r["estimated_accuracy_Ry"])} for r in rows]


def replay(hist, lad):
    """Where the runner would stop a trace (the stall rule after each iteration) and the verdict there."""
    for n in range(1, len(hist) + 1):
        if L.stalled([h["accuracy_Ry"] for h in hist[:n]], lad["stall"]["iterations"], lad["stall"]["factor"]):
            return n, L.decide(hist[:n], lad, 1e-9, "stall")
    return len(hist), L.decide(hist, lad, 1e-9, "max_iterations")


def normalized(extra=None, recipe=None):
    r = recipe or Q.load_template("hbn")
    r["convergence"] = dict(LADDER, **(extra or {}))
    return Q.normalize(r)


# ---------------------------------------------------------------------------------------------- the recipe field
def test_the_field_normalized_and_rendered():
    n, issues = normalized({"accept": [1e-6, 1e-8, 1e-7]})
    assert n["convergence"] == {"max_iterations": 300, "accept": [1e-8, 1e-7, 1e-6],
                                "stall": {"iterations": 40, "factor": 10.0}}
    assert not [i for i in issues if i.level == "error"]
    r = Q.load_template("hbn")
    r["convergence"] = {"accept": [1e-7], "max_iterations": 120, "stall": {"iterations": 30, "factor": 5}}
    inp = Q.render_inputs(r, prefix="x", outdir="./o", pseudo_dir="./p")
    assert "  electron_maxstep = 120\n  scf_must_converge = .false.\n" in inp["scf.in"]
    assert "electron_maxstep" not in inp["qe_bands.in"]
    assert "electron_maxstep" not in Q.render_inputs(Q.load_template("hbn"), prefix="x", outdir="./o",
                                                     pseudo_dir="./p")["scf.in"]
    assert Q.normalize(Q.load_template("hbn"))[0]["convergence"] is None


@pytest.mark.parametrize("extra,code", [
    ({"accept": []}, "convergence.accept"),
    ({"accept": [1e-12]}, "convergence.accept"),                  # not looser than conv_thr
    ({"accept": [1e-3]}, "convergence.accept"),                   # looser than 1e-4
    ({"accept": ["x"]}, "convergence.accept"),
    ({"max_iterations": 5}, "convergence.max_iterations"),
    ({"max_iterations": 2.5}, "convergence.max_iterations"),
    ({"stall": {"iterations": 5}}, "convergence.stall"),
    ({"stall": {"iterations": 300}}, "convergence.stall"),       # not fewer than max_iterations
    ({"stall": {"factor": 1}}, "convergence.stall"),
    ({"stall": {"window": 3}}, "convergence.stall"),
    ({"stall": 40}, "convergence.stall"),
    ({"tolerance": 1}, "convergence.unknown"),
])
def test_field_errors(extra, code):
    _, issues = normalized(extra)
    assert code in {i.code for i in issues if i.level == "error"}, [(i.code, i.message) for i in issues]


def test_field_refusals_and_warning():
    r = Q.load_template("hbn")
    r["convergence"] = "yes"
    assert "convergence.format" in {i.code for i in Q.normalize(r)[1] if i.level == "error"}
    r = Q.load_template("hbn")
    r["extra"] = {"electrons": {"electron_maxstep": 200}}
    assert "convergence.electron_maxstep" in {i.code for i in normalized(recipe=r)[1]}
    r = Q.load_template("hbn")
    r["relax"] = True
    assert "convergence.relax" in {i.code for i in normalized(recipe=r)[1] if i.level == "error"}
    _, issues = normalized({"accept": [1e-6, 1e-5]})
    assert "convergence.loose" in {i.code for i in issues if i.level == "warning"}


def test_phonons_refused():
    r = Q.load_template("hbn")
    r["phonons"] = {"qmesh": [2, 2, 1]}
    _, issues = normalized(recipe=r)
    assert "convergence.phonons" in {i.code for i in issues if i.level == "error"}


# ---------------------------------------------------------------------------------------------- the rules
def test_history_reads_pw_lines_not_harris_foulkes():
    text = ("     iteration #  1     ecut=    50.00 Ry     beta= 0.30\n"
            "     total energy              =    -719.00029938 Ry\n"
            "     Harris-Foulkes estimate   =    -719.10000000 Ry\n"
            "     estimated scf accuracy    <       1.25632587 Ry\n"
            "     iteration #  2     ecut=    50.00 Ry     beta= 0.30\n"
            "     total energy              =    -719.46065937 Ry\n"
            "     estimated scf accuracy    <       9.4E-01 Ry\n"
            "     iteration #  3     ecut=    50.00 Ry     beta= 0.30\n")          # cut short: left out
    assert L.history(text) == [{"iteration": 1, "energy_Ry": -719.00029938, "accuracy_Ry": 1.25632587},
                               {"iteration": 2, "energy_Ry": -719.46065937, "accuracy_Ry": 0.94}]


def test_stall_and_level_rules():
    falling = [10.0 ** (-i / 3) for i in range(1, 80)]
    assert not any(L.stalled(falling[:n], 40, 10) for n in range(1, 80))
    floor = [10.0 ** (-i / 3) for i in range(1, 19)] + [1e-7, 3e-7, 2e-8, 8e-7] * 15
    stops = [n for n in range(1, len(floor) + 1) if L.stalled(floor[:n], 40, 10)]
    assert stops and 55 <= stops[0] <= 62
    assert not L.stalled(floor[:40], 40, 10)                    # nothing before the window yet
    late = floor[:50] + [1e-9] * 5                              # a late drop: not stalled
    assert not L.stalled(late, 40, 10)
    assert L.level([5e-7] * 10, [1e-8, 1e-7, 1e-6], 10) == (1e-6, 5e-7)
    assert L.level([1e-4] * 3 + [5e-8] * 10, [1e-8, 1e-7, 1e-6], 10) == (1e-7, 5e-8)     # the window only
    assert L.level([2e-5] * 10, [1e-8, 1e-7, 1e-6], 10) == (None, 2e-5)
    st = L.energy_stats([-1.0] * 100 + [-1.0 + 1e-5, -1.0 - 1e-5], tail_from=-4)
    assert st["tail_iterations"] == 4 and st["spread_meV"] == pytest.approx(2e-5 * L.RY_EV * 1e3, abs=1e-4)
    assert st["mean_eV"] == pytest.approx(-L.RY_EV, abs=1e-7)
    assert L.energy_stats([-1.0] * 70)["tail_iterations"] == 50


@pytest.mark.parametrize("name,total", [("toy_a_300.csv", 300), ("toy_b_c_300.csv", 300),
                                        ("toy_b_a_300.csv", 300), ("toy_a_100_first.csv", 100),
                                        ("toy_b_c_100_first.csv", 100)])
def test_the_stalled_traces_stop_near_60(name, total):
    hist = trace(name)
    assert len(hist) == total
    lad = Q.normalize(dict(Q.load_template("hbn"), convergence=LADDER))[0]["convergence"]
    n, rec = replay(hist, lad)
    assert 55 <= n <= 65, n
    # the median over the 40-iteration stalled window accepts 1e-6 Ry; system B's first try, on a floor near 8e-8 Ry,
    # accepts 1e-7
    want = 1e-7 if name == "toy_b_c_100_first.csv" else 1e-6
    assert rec["accepted_Ry"] == want and rec["stopped"] == "stall" and rec["tail_iterations"] == 40
    assert rec["median_Ry"] <= want and rec["median_iterations"] == 40
    assert f"accepted at {L.sci(want)} Ry (target 1.00e-09 Ry)" in L.warning(rec)


def test_an_energy_difference_from_the_tail_means():
    lad = Q.normalize(dict(Q.load_template("hbn"), convergence=LADDER))[0]["convergence"]
    c, a = (replay(trace(n), lad)[1] for n in ("toy_b_c_300.csv", "toy_b_a_300.csv"))
    d = (a["mean_eV"] - c["mean_eV"]) * 1e3                       # meV: the moments along a lie 0.65 meV lower
    assert -0.8 < d < -0.55, d                                     # the tails' means find it through the noise
    assert c["std_meV"] < 0.2 and a["std_meV"] < 0.2
    first = replay(trace("toy_a_100_first.csv"), lad)[1]          # large mixing: a noisier tail, and it shows
    assert first["spread_meV"] > 10 * replay(trace("toy_a_300.csv"), lad)[1]["spread_meV"]


# ---------------------------------------------------------------------------------------------- runs (fake pw.x)
@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
def test_a_floor_that_drifts_up_is_accepted_over_the_stalled_window():
    # stalled window = iterations 15-54, mostly 2.4-9.5e-7 Ry, drifting up to 1.0-1.3e-6 at the end. The median of the
    # last 10 (1.040e-6) misses 1e-6 by 4 %; over the 40-iteration window the median is 6.7e-7 and 1e-6 is accepted.
    hist = trace("toy_drift_54.csv")
    acc = [h["accuracy_Ry"] for h in hist]
    lad = Q.normalize(dict(Q.load_template("hbn"), convergence=LADDER))[0]["convergence"]
    n, rec = replay(hist, lad)
    assert len(hist) == n == 54                               # the stall rule stops it at the last recorded iteration
    assert rec["accepted_Ry"] == 1e-6 and rec["stopped"] == "stall"
    assert rec["median_iterations"] == 40 and abs(rec["median_Ry"] - 6.7e-7) < 1e-9
    assert L.level(acc, lad["accept"], 10) == (None, 1.04e-6)  # the old rule
    assert "the median estimated accuracy of the last 40 iterations was 6.70e-07 Ry" in L.warning(rec)
    # max_iterations: the last 50
    rec = L.decide(hist, lad, 1e-11, "max_iterations")
    assert rec["median_iterations"] == rec["tail_iterations"] == 50


def test_ladder_failure_hint_names_max_iterations_not_electron_maxstep():
    stalled = "".join(f"     iteration #{i:3d}\n     estimated scf accuracy    <       {a:.8f} Ry\n"
                      for i, a in enumerate([1e-1, 1e-3, 2e-4, 1e-4, 1.5e-4, 1e-4, 1.2e-4, 1e-4, 1.3e-4, 1e-4,
                                             1.1e-4, 1.2e-4], 1)) + "     convergence threshold     =  1.0E-09\n"
    falling = "".join(f"     iteration #{i:3d}\n     estimated scf accuracy    <       {10 ** (-1 - i / 3):.3E} Ry\n"
                      for i in range(1, 25)) + "     convergence threshold     =  1.0E-09\n"
    for text in (stalled, falling, ""):                 # stalled / still falling / nothing to read (the fallback)
        h = R.ladder_failure_hint(text)
        assert "convergence.max_iterations" in h and "electron_maxstep" not in h, h
    assert R.ladder_failure_hint("").index("mixing_beta") < R.ladder_failure_hint("").index("max_iterations")
    assert "electron_maxstep" in R.scf_convergence_hint(falling) or "electron_maxstep" in R.explain(
        "convergence NOT achieved")                    # a plain SCF's advice keeps naming it


def test_fermi_note_of_an_accepted_scf():
    # L5 02 (27 Dec): an SCF the ladder stopped and accepted is said to be that, not "stopped unconverged"
    with tempfile.TemporaryDirectory() as work:
        shutil.copyfile(os.path.join(HBN, "qe_bands.xml"), os.path.join(work, "qe_bands.xml"))
        open(os.path.join(work, "qe_scf.out"), "w").close()                 # a soft exit prints no Fermi energy
        ef, src = R.scf_fermi(work)
        assert ef is not None and src.endswith("the SCF output has none - an SCF stopped unconverged)")
        rec = {"stopped": "stall", "accepted_Ry": 1e-6}
        ef2, src = R.scf_fermi(work, rec)
        assert ef2 == ef and src.endswith("the SCF output has none - stopped by the convergence ladder (accepted at "
                                          "1.00e-06 Ry))")
        assert "unconverged" in R.scf_fermi(work, {"stopped": "stall", "accepted_Ry": None})[1]   # failed: not accepted
        assert "unconverged" in R.scf_fermi(work, {"stopped": "converged", "accepted_Ry": 1e-9})[1]


def test_levels_and_medians_print_with_three_digits():
    assert L.sci(1.04e-6) == "1.04e-06" and L.sci(1e-6) == "1.00e-06" and L.sci(None) == "?"
    rec = {"accept": [1e-8, 1e-7, 1e-6], "target_Ry": 1e-10, "median_Ry": 1.04e-6, "median_iterations": 40}
    assert L.failed_text(rec) == ("the convergence ladder accepted no level: the median estimated accuracy of the last "
                                  "40 iterations was 1.04e-06 Ry (levels 1.00e-08, 1.00e-07, 1.00e-06 Ry; target "
                                  "1.00e-10 Ry)")


def _converging(n_wild, n_settled):
    """A made-up converged SCF: n_wild iterations far from the answer (energies swinging by ~1 eV, accuracies
    1e-1 .. 1e-5), then n_settled below 1e-6 Ry with micro-Ry noise."""
    hist = []
    for i in range(n_wild):
        hist.append({"iteration": i + 1, "energy_Ry": -100.0 + 0.1 * (-1) ** i / (i + 1),
                     "accuracy_Ry": 10.0 ** (-1 - 4 * i / max(1, n_wild - 1))})
    for j in range(n_settled):
        hist.append({"iteration": n_wild + j + 1, "energy_Ry": -100.0 + 1e-6 * (-1) ** j,
                     "accuracy_Ry": 1e-7 / (j + 1)})
    return hist


def test_converged_record_statistics_only_below_the_loosest_level():
    # Fe with spin-orbit (L5 pre-test, pw.x 7.5): over all 17 iterations the std was 758 meV - the early iterations
    rec = L.converged_record(_converging(8, 12), LADDER, 1e-11)
    assert rec["stopped"] == "converged" and rec["iterations"] == 20
    assert rec["tail_iterations"] == 12                     # only the iterations below 1e-6 Ry
    assert rec["std_meV"] < 0.05 and rec["spread_meV"] < 0.05
    assert abs(rec["mean_eV"] - (-100.0 * L.RY_EV)) < 1e-4
    rec = L.converged_record(_converging(8, 9), LADDER, 1e-11)   # fewer than 10 below the level: left out
    assert not {"mean_eV", "std_meV", "spread_meV", "tail_iterations"} & set(rec)
    assert rec["energy_eV"] == round(-100.0 * L.RY_EV + 1e-6 * L.RY_EV, 8)   # the last energy is kept
    assert L.converged_record(_converging(8, 10), LADDER, 1e-11)["tail_iterations"] == 10
    # L5 run 05 (Si, conv_thr 1e-10, accept up to 1e-7): converged in 10 iterations; the old rule recorded std 17.1 /
    # spread 66.9 meV over all 10. At most 9 of them can be below 1e-7 (the first never is): left out. Made-up
    # iterations of that shape (the run's columns are not kept here).
    si = _converging(4, 6)
    assert len(si) == 10
    rec = L.converged_record(si, {"accept": [1e-9, 1e-8, 1e-7]}, 1e-10)
    assert rec["iterations"] == 10 and "energy_eV" in rec
    assert not {"mean_eV", "std_meV", "spread_meV", "tail_iterations"} & set(rec)
    # the loosest level decides, whatever the order the recipe gave the levels in
    loose = L.converged_record(_converging(8, 12), {"accept": [1e-4, 1e-8]}, 1e-11)
    assert loose["tail_iterations"] == 12 + sum(1 for h in _converging(8, 0) if h["accuracy_Ry"] < 1e-4)


def test_progress_names_the_iteration_of_the_accuracy():
    # pw.x prints the next iteration's header before its accuracy; a chunk that ends there must not relabel the last
    # accuracy (L5 pre-test: "iteration 38" for the 37th, the last one the record counts)
    fd, path = tempfile.mkstemp(suffix=".out")
    os.close(fd)
    try:
        w = R._Watch(path, "scf", 1e-10)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("     iteration #  1     ecut=    30.00 Ry     beta= 0.30\n"
                     "     estimated scf accuracy    <       0.10000000 Ry\n"
                     "     iteration #  2     ecut=    30.00 Ry     beta= 0.30\n"
                     "     estimated scf accuracy    <       0.00100000 Ry\n"
                     "     iteration #  3     ecut=    30.00 Ry     beta= 0.30\n")
        _, msg = w.update()
        assert msg.startswith("SCF iteration 2: accuracy 1.0e-03 Ry"), msg
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("     estimated scf accuracy    <       0.00001000 Ry\n")
        _, msg = w.update()
        assert msg.startswith("SCF iteration 3: accuracy 1.0e-05 Ry"), msg
    finally:
        os.remove(path)


class LadderRuns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.work = os.path.join(self.tmp.name, "job")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hbn(self, mode, ladder=None, recipe=None, **kw):
        r = recipe or Q.load_template("hbn")
        if ladder is not False:
            r["electrons"] = dict(r.get("electrons") or {}, conv_thr=1e-9)
            r["convergence"] = ladder or {"accept": [1e-8, 1e-7, 1e-6], "max_iterations": 200,
                                          "stall": {"iterations": 20, "factor": 10}}
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.002")
        env.update(kw.pop("env", {}))
        logs = []
        res = R.run_recipe(r, self.work, self.lib, programs=PROGRAMS, env=env, launcher=[], poll_s=0.02,
                           prefix="hbn", log=logs.append, **kw)
        return res, logs

    def test_converging(self):
        res, _ = self.run_hbn("ladder_converge")
        rec = res.summary["scf_convergence"]
        assert rec["stopped"] == "converged" and rec["accepted_Ry"] == 1e-9
        assert not [w for w in res.summary["warnings"] if "accepted at" in w]
        assert res.summary["steps"]["scf"]["iterations"] == rec["iterations"] == 24
        below = [h for h in L.history(open(os.path.join(self.work, "qe_scf.out"), encoding="utf-8").read())
                 if h["accuracy_Ry"] < 1e-6]
        if len(below) >= L.CONVERGED_MIN:
            assert rec["tail_iterations"] == len(below)
        else:
            assert "mean_eV" not in rec and "std_meV" not in rec and "spread_meV" not in rec

    def test_stalling_then_finishing_pass(self):
        res, logs = self.run_hbn("ladder_stall")
        rec = res.summary["scf_convergence"]
        assert rec["stopped"] == "stall" and rec["accepted_Ry"] in (1e-7, 1e-6) and rec["iterations"] < 60
        assert rec["finishing_pass"]["returncode"] == 0
        assert any("finishing pass" in m for m in logs) and any("the SCF stalled" in m for m in logs)
        w = [x for x in res.summary["warnings"] if x.startswith("SCF: accepted at")]
        assert len(w) == 1 and "target 1.00e-09 Ry" in w[0] and "mean +- std over 20 iterations" in w[0]
        assert rec["tail_iterations"] == 20 and 0 < rec["std_meV"] < 0.2 and rec["spread_meV"] > 0
        assert set(res.files) >= set(Q.SKFITTER_FILES)                 # the bands and projections ran
        assert not any(f.endswith(".EXIT") for f in os.listdir(self.work))
        assert res.summary["steps"]["scf"]["iterations"] == rec["iterations"]

    def test_stalling_with_a_complete_save(self):
        res, logs = self.run_hbn("ladder_stall,ladder_exitfull")
        rec = res.summary["scf_convergence"]
        assert rec["stopped"] == "stall" and "finishing_pass" not in rec
        assert not any("finishing pass" in m for m in logs)

    def test_max_iterations(self):
        # the floor (2e-8..8e-8 Ry) from about iteration 17; the stall window longer than the run can stall in
        res, _ = self.run_hbn("ladder_maxsteps", {"accept": [1e-8, 1e-7, 1e-6], "max_iterations": 80,
                                                  "stall": {"iterations": 70, "factor": 10}})
        rec = res.summary["scf_convergence"]
        assert rec["stopped"] == "max_iterations" and rec["iterations"] == 80 and rec["accepted_Ry"] == 1e-7
        assert rec["median_iterations"] == rec["tail_iterations"] == 50 and "finishing_pass" not in rec
        assert any("max_iterations reached" in w for w in res.summary["warnings"])

    def test_failing_keeps_the_density_and_can_be_continued(self):
        with self.assertRaises(R.QERunError) as cm:
            self.run_hbn("ladder_fail")
        msg = str(cm.exception)
        assert "accepted no level" in msg and "1.00e-06" in msg
        # the iterations are convergence.max_iterations in a ladder run (the check refuses electron_maxstep with it);
        # the mixing comes first
        assert "convergence.max_iterations" in msg and "electron_maxstep" not in msg
        assert msg.index("mixing_beta") < msg.index("convergence.max_iterations")
        dens = R.save_density(self.work, "hbn")                         # as the server's save_failure keeps it
        assert dens and os.path.isfile(dens)
        keep = os.path.join(self.tmp.name, "keep")
        os.makedirs(keep)
        shutil.copy(dens, keep)
        shutil.rmtree(self.work)
        res, logs = self.run_hbn("", ladder=False, scf_mode="continue",
                                 scf_from={"density_zip": os.path.join(keep, R.DENSITY_FILE)})
        assert res.summary["scf_from"]["density_read"]

    def test_a_pw_that_ignores_the_soft_exit(self):
        with self.assertRaises(R.QERunError) as cm:
            self.run_hbn("ladder_stall,ignore_exit", stop_grace_s=0.3)
        assert "finishing pass" in str(cm.exception)                    # stopped by force: no density to finish from

    def test_a_time_limit_keeps_the_stopped_scfs_density(self):
        with self.assertRaises(R.QERunError) as cm:
            self.run_hbn("ladder_stall", {"accept": [1e-8], "max_iterations": 400,
                                          "stall": {"iterations": 300, "factor": 10}}, timeout_s=1.0,
                         env={"FAKE_QE_DELAY": "0.01"})
        assert "time limit" in str(cm.exception)
        assert os.path.isfile(os.path.join(self.work, R.DENSITY_FILE))        # for the server's save_failure
        assert not os.path.isdir(os.path.join(self.work, "qe_scratch"))
