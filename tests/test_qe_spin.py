# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The spin texture (recipe field spin_texture): bands.x with lsigma(1:3) after the bands run, read with the run's
qe_bands.xml into qe_spin_texture.json. The reader is checked on real Quantum ESPRESSO 7.5 output (tests/data/
bandsx_wse2: a WSe2 monolayer with spin-orbit coupling, tools/qe_checks/bands_x_format.py); the runner with the
stand-in programs of tests/fake_qe.py."""
import json
import math
import os
import sys
import tempfile
import unittest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_results as QR
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

HERE = os.path.dirname(os.path.abspath(__file__))
WSE2 = os.path.join(HERE, "data", "bandsx_wse2")
FAKE = os.path.join(HERE, "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"],
            "bands.x": [sys.executable, FAKE, "bandsx"]}
try:
    import spglib  # noqa: F401
    HAVE_SPGLIB = True
except ImportError:
    HAVE_SPGLIB = False


def wse2_recipe():
    """The recipe of the real run in tests/data/bandsx_wse2 (cell, atoms, path G 6 M 4 K 6 G 6 K')."""
    return {"format": Q.FORMAT, "version": Q.VERSION, "name": "WSe2 monolayer (bands.x check)",
            "structure": {"lattice": {"ibrav": 0, "vectors": [[3.282, 0, 0], [-1.641, 2.842295, 0], [0, 0, 20.0]]},
                          "positions": "crystal",
                          "atoms": [["W", 0.6666666667, 0.3333333333, 0.5], ["Se", 0.3333333333, 0.6666666667, 0.5836],
                                    ["Se", 0.3333333333, 0.6666666667, 0.4164]]},
            "species": {"W": {"pseudo": "W.dojo04-pbe-fr.upf"}, "Se": {"pseudo": "Se.dojo04-pbe-fr.upf"}},
            "spin": "soc", "cutoffs": {"ecutwfc": 40, "ecutrho": 160},
            "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01},
            "scf": {"kmesh": [9, 9, 1]},
            "bands": {"nbnd": 40, "path": {"units": "crystal_b", "points": [
                [0, 0, 0, 6, "G"], [0.5, 0, 0, 4, "M"], [1 / 3, 1 / 3, 0, 6, "K"], [0, 0, 0, 6, "G"],
                [-1 / 3, -1 / 3, 0, 1, "K'"]]}},
            "spin_texture": True}


@unittest.skipUnless(os.path.isfile(os.path.join(WSE2, "qe_spin.3")), "needs tests/data/bandsx_wse2")
class RealBandsX(unittest.TestCase):
    def test_reads_the_files_as_qe_writes_them(self):
        k, v = QR.read_bands_x(os.path.join(WSE2, "qe_spin.3"))
        self.assertEqual((k.shape, v.shape), ((23, 3), (23, 40)))
        self.assertAlmostEqual(k[1][0], 0.083333)
        self.assertEqual(list(v[0][:4]), [-0.423, 0.423, 0.146, -0.146])
        xml = QR._xml_basics(os.path.join(WSE2, "qe_bands.xml"))
        self.assertLess(abs(k - xml["k_cart"]).max(), 2e-5)                # the XML's k-points (2 pi / alat)
        e, _ = QR.read_bands_x(os.path.join(WSE2, "qe_spin"))[1], None
        self.assertLess(abs(e - xml["energies"]).max(), 0.0011)              # its energies, to bands.x's 0.001

    def test_fixed_width_values_that_touch(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "f")
            with open(p, "w") as fh:
                fh.write(" &plot nbnd=   3, nks=     1 /\n            0.000000  0.000000  0.000000\n"
                         "-1000.000-1000.000    0.500\n")
            self.assertEqual(QR.read_bands_x(p)[1].tolist(), [[-1000.0, -1000.0, 0.5]])
            with open(p, "w") as fh:
                fh.write("not a bands.x file\n")
            with self.assertRaises(QR.SpinTextureError):
                QR.read_bands_x(p)

    def test_the_texture_json(self):
        tex = QR.spin_texture(WSE2, wse2_recipe(), fermi_eV=-2.5, fermi_source="Fermi energy", qe_version="7.5",
                              seed="wse2")
        self.assertEqual((tex["format"], tex["version"]), (QR.SPIN_FORMAT, QR.SPIN_VERSION))
        self.assertEqual(tex["program"]["tool"], "bands.x")
        self.assertEqual(tex["frame"]["spin_axes"], "cartesian")
        self.assertAlmostEqual(tex["frame"]["lattice_A"][1][1], 2.842295, places=4)
        self.assertEqual(tex["band_index"], list(range(1, 41)))
        self.assertEqual(tex["energy_reference"], "absolute")
        self.assertEqual(tex["fermi_eV"], -2.5)
        m = tex["k_frac"][6]                                                  # M = (1/2, 0, 0)
        self.assertAlmostEqual(m[0], 0.5, places=6)
        self.assertAlmostEqual(m[1], 0.0, places=6)
        self.assertEqual([t[1] for t in tex["ticks"]], ["Γ", "M", "K", "Γ", "K'"])
        self.assertEqual(tex["sz"][0][:2], [-0.846, 0.846])                  # sigma = 2 x bands.x's s
        self.assertEqual(tex["sigma_precision"], 0.002)
        json.dumps(tex)                                                       # JSON-ready
        p = tex["pairs"]
        self.assertTrue(p["kramers_at_trim"])                                 # no moments: T is a symmetry
        self.assertEqual(len(p["by_k"][0]), 20)                               # Gamma: every band a Kramers pair
        self.assertEqual(len(p["by_k"][6]), 20)                               # M too
        self.assertLess(len(p["by_k"][10]), 20)                               # K: spin-orbit splits the pairs
        if HAVE_SPGLIB:
            self.assertEqual((p["rule"], p["symmetry"]["pt"]), ("threshold", False))   # D3h: no inversion
        s = QR.spin_summary(tex)
        self.assertEqual((s["kpoints"], s["bands"]), (23, 40))

    def test_version_1_is_upgraded(self):
        old = {"format": QR.SPIN_FORMAT, "version": 1, "sx": [[0.1, -0.5]], "sy": [[0.0, 0.0]], "sz": [[0.499, 0.2]]}
        new = QR.upgrade_spin_texture(old)
        self.assertEqual((new["version"], new["sz"], new["sx"]), (QR.SPIN_VERSION, [[0.998, 0.4]], [[0.2, -1.0]]))
        self.assertEqual(old["sz"], [[0.499, 0.2]])                          # the original is left alone
        self.assertIs(QR.upgrade_spin_texture(new), new)

    def test_a_newer_format_is_refused(self):
        tex = {"format": QR.SPIN_FORMAT, "version": QR.SPIN_VERSION}
        QR.check_spin_texture(tex)
        with self.assertRaises(QR.SpinTextureError):
            QR.check_spin_texture(dict(tex, version=QR.SPIN_VERSION + 1))
        with self.assertRaises(QR.SpinTextureError):
            QR.check_spin_texture({"format": "other"})


class Pairs(unittest.TestCase):
    def test_threshold_rule(self):
        import numpy as np
        e = np.array([[0.0, 0.003, 1.0, 1.0005, 2.0, 2.004]])                # meV-split pairs
        s = np.zeros((1, 6, 3))
        s[0, 0, 2], s[0, 1, 2] = 0.8, -0.79                                  # cancelling: a pair
        s[0, 2, 2], s[0, 3, 2] = 0.5, 0.5                                    # an accidental crossing: not a pair
        s[0, 4, 0], s[0, 5, 0] = 0.3, -0.3                                   # cancelling but 4 meV apart (tol 5)
        k = np.array([[0.1, 0.2, 0.0]])                                      # not a TRIM
        r = QR.mark_pairs(e, s, k, {"pt": False, "time_reversal": True}, 5.0)
        self.assertEqual(r["pairs"], [[(0, 1), (4, 5)]])
        self.assertEqual(r["max_split_meV"], 4.0)
        r = QR.mark_pairs(e, s, k, {"pt": False, "time_reversal": True}, 3.5)
        self.assertEqual(r["pairs"], [[(0, 1)]])
        r = QR.mark_pairs(e, s, k, {"pt": True}, 1.0)                        # P*T: every band, whatever the split
        self.assertEqual((r["rule"], r["pairs"]), ("PT", [[(0, 1), (2, 3), (4, 5)]]))

    @unittest.skipUnless(HAVE_SPGLIB, "needs spglib")
    def test_pt_from_the_structure_and_moments(self):
        cubic = {"ibrav": 0, "vectors": [[3, 0, 0], [0, 3, 0], [0, 0, 3]]}

        def rec(atoms, species):
            return {"format": Q.FORMAT, "version": Q.VERSION, "structure": {"lattice": cubic, "positions": "crystal",
                    "atoms": atoms}, "species": species, "spin": "noncollinear",
                    "cutoffs": {"ecutwfc": 30}, "bands": {"path": {"units": "crystal_b", "points": [
                        [0, 0, 0, 2, "G"], [0.5, 0, 0, 1, "X"]]}}}
        fe = {"pseudo": "Fe.upf"}
        afm = rec([["Fe1", 0.25, 0, 0], ["Fe2", 0.75, 0, 0]],
                  {"Fe1": dict(fe, starting_magnetization=0.5), "Fe2": dict(fe, starting_magnetization=-0.5)})
        self.assertTrue(QR.pt_symmetry(afm)["pt"])                           # inversion swaps the opposite moments
        fm = rec([["Fe1", 0.25, 0, 0], ["Fe2", 0.75, 0, 0]],
                 {"Fe1": dict(fe, starting_magnetization=0.5), "Fe2": dict(fe, starting_magnetization=0.5)})
        self.assertFalse(QR.pt_symmetry(fm)["pt"])                           # P keeps the moments: P*T flips them
        para = rec([["Fe", 0.25, 0, 0], ["Fe", 0.75, 0, 0]], {"Fe": fe})
        s = QR.pt_symmetry(para)
        self.assertTrue(s["pt"] and s["time_reversal"])


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class SpinMap(unittest.TestCase):
    """spin_texture.map (ST-4): a square kx-ky grid instead of the path, and the texture's grid layout."""

    def recipe(self, **m):
        r = wse2_recipe()
        r["spin_texture"] = {"map": m}
        return r

    def test_the_grid_becomes_the_k_points(self):
        r = self.recipe(centre=[1 / 3, 1 / 3, 0], extent=0.2, n=5)
        del r["bands"]["path"]                                               # a map needs no path
        n, out = Q.normalize(r)
        self.assertEqual(Q.errors(out), [])
        pts = n["bands"]["path"]["points"]
        self.assertEqual((len(pts), Q.path_kpoints(n)), (25, 25))
        self.assertEqual(pts[12]["label"], "C")
        self.assertAlmostEqual(pts[12]["k"][0], 1 / 3, places=8)              # the centre: K
        self.assertTrue(all(p["n"] == 1 for p in pts))
        cell = Q.cell_vectors(n["structure"]["lattice"])
        off, centre, frac = Q.spin_map_grid(cell, n["spin_texture"]["map"])
        cart = frac @ Q.reciprocal_vectors(cell)
        self.assertAlmostEqual(off[-1] - off[0], 0.2)
        self.assertTrue(abs(cart[:, 2] - centre[2]).max() < 1e-9)            # one kz plane
        self.assertAlmostEqual(cart[1, 0] - cart[0, 0], 0.05)                 # kx inner, 0.2 / 4 apart
        self.assertAlmostEqual(cart[5, 1] - cart[0, 1], 0.05)                 # ky outer
        self.assertEqual(Q.normalize(self.recipe())[0]["spin_texture"]["map"]["n"], Q.SPIN_MAP_N)

    def test_bad_maps(self):
        def codes(**m):
            return {e.code for e in Q.errors(Q.normalize(self.recipe(**m))[1])}
        self.assertIn("spin_texture.map.n", codes(n=40))                     # even: no centre point
        self.assertIn("spin_texture.map.n", codes(n=201))
        self.assertIn("spin_texture.map.extent", codes(extent=5))
        self.assertIn("spin_texture.map.plane", codes(plane="kxkz"))
        self.assertIn("spin_texture.map.centre", codes(centre=[0, 0]))
        r = self.recipe()
        r["spin"] = "none"
        self.assertIn("spin_texture.spin", {e.code for e in Q.errors(Q.normalize(r)[1])})

    def test_the_grid_layout_keeps_the_bands_near_ef(self):
        n = 3
        kc = [[0.1 * i - 0.1, 0.1 * j - 0.1, 0.25] for j in range(n) for i in range(n)]
        e = [[-10.0, -1.0, 0.5, 9.0] for _ in kc]                            # bands 1 and 4 far from E_F = 0
        tex = {"k_cart_inv_A": kc, "band_index": [1, 2, 3, 4], "energies_eV": e, "fermi_eV": 0.0,
               "sx": [[0.1, 0.2, 0.3, 0.4]] * 9, "sy": [[0.0] * 4] * 9, "sz": [[1.0, -1.0, 1.0, -1.0]] * 9,
               "pairs": {"rule": "threshold", "by_k": [[[1, 2], [2, 3]]] + [[]] * 8}, "layout": "path"}
        g = QR.map_layout(tex, {"n": 3, "extent": 0.2, "centre": [0, 0, 0.5]})
        self.assertEqual((g["layout"], g["band_index"], g["bands_in_run"]), ("grid", [2, 3], 4))
        self.assertEqual(g["grid"]["kx_inv_A"], [-0.1, 0.0, 0.1])
        self.assertEqual(g["grid"]["ky_inv_A"], [-0.1, 0.0, 0.1])
        self.assertEqual(g["pairs"]["by_k"][0], [[2, 3]])                     # a pair with a dropped band goes
        self.assertEqual(g["sz"][0], [-1.0, 1.0])
        with self.assertRaises(QR.SpinTextureError):
            QR.map_layout(tex, {"n": 5, "extent": 0.2, "centre": [0, 0, 0]})


class QuietBandsX(unittest.TestCase):
    def test_bands_x_may_be_quiet_for_a_share_of_the_bands_run(self):
        summary = {"steps": {"bands": {"seconds": 49295.2}}}
        self.assertAlmostEqual(R._quiet_allowance("spin", summary), 0.25 * 49295.2)   # EuMn2Bi2's grid: 3.4 h
        self.assertEqual(R._quiet_allowance("projwfc", summary), 0.0)
        self.assertEqual(R._quiet_allowance("spin", {"steps": {}}), 0.0)                # the general rule then


class SpinStep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.work = os.path.join(self.tmp.name, "job")

    def tearDown(self):
        self.tmp.cleanup()

    def recipe(self, **extra):
        r = Q.load_template("hbn")
        r.update({"spin": "noncollinear", "spin_texture": True}, **extra)   # the stand-in library has no FR files
        return r

    def run_it(self, mode, recipe):
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.01")
        return R.run_recipe(recipe, self.work, self.lib, programs=PROGRAMS, env=env, poll_s=0.05, prefix="hbn")

    def test_bands_x_after_the_bands_and_before_the_dos(self):
        res = self.run_it("noncolin", self.recipe(dos=True))
        steps = list(res.summary["steps"])
        self.assertEqual(steps[steps.index("bands") + 1], "spin")
        self.assertLess(steps.index("spin"), steps.index("dos"))
        for n in (R.SPIN_FILE,) + R.SPIN_RAW:
            self.assertIn(n, res.files)
        with open(res.files[R.SPIN_FILE], encoding="utf-8") as fh:
            tex = json.load(fh)
        QR.check_spin_texture(tex)
        self.assertEqual(tex["sz"][0][:2], [1.0, -1.0])                      # bands.x wrote s = +-0.5
        self.assertEqual(res.summary["spin_texture"]["bands"], len(tex["band_index"]))
        with open(os.path.join(self.work, "spin_bands.in")) as fh:
            inp = fh.read()
        self.assertIn("lsigma(3) = .true.", inp)
        self.assertIn("lsym = .false.", inp)

    def test_a_failing_bands_x_is_a_warning(self):
        res = self.run_it("noncolin,bandsxfail", self.recipe())
        self.assertNotIn(R.SPIN_FILE, res.files)
        self.assertTrue(any("spin texture: bands.x failed" in w for w in res.summary["warnings"]))
        self.assertIn("qe_bands.xml", res.files)                             # the run itself went on

    def test_collinear_spins_are_refused(self):
        r = self.recipe()
        r["spin"] = "collinear"
        self.assertTrue(any(i.code == "spin_texture.spin" for i in Q.errors(Q.normalize(r)[1])))
        r = self.recipe(spin_texture={"pair_tol_meV": 2})
        self.assertEqual(Q.normalize(r)[0]["spin_texture"], {"pair_tol_meV": 2.0, "map": None})


if __name__ == "__main__":
    unittest.main()
