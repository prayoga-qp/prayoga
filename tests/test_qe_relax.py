# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The relaxation of a recipe (field relax, D-1): its checks, pw.x 'relax' input (BFGS, the cell fixed, atoms held
fixed by number or beyond a radius), the run with the stand-in pw.x (tests/fake_qe.py) - the SCF, bands and DOS inputs
written again with the relaxed positions, the displacements, the recipe with the relaxed structure - and reading
pw.x's own output."""
import copy
import os
import shutil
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


def hbn(**relax):
    r = copy.deepcopy(Q.load_template("hbn"))
    r["relax"] = relax or True
    return r


def codes(recipe):
    return {i.code: i for i in Q.check_recipe(recipe)}


class RelaxRecipe(unittest.TestCase):
    def test_defaults_and_input(self):
        n, issues = Q.normalize(hbn())
        self.assertFalse(Q.errors(issues))
        self.assertEqual(n["relax"], {"forc_conv_thr": 1e-3, "etot_conv_thr": 1e-4, "nstep": 50, "fixed": [],
                                      "free_radius": None, "center": None, "cell": None})
        self.assertIn("relax.atoms", codes(hbn()))

    def test_render(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        out = Q.render_inputs(hbn(fixed=[2], nstep=30, forc_conv_thr=5e-4), pseudos=lib)
        rel = out[Q.RELAX_INPUT]
        self.assertIn("calculation = 'relax'", rel)
        self.assertIn("nstep = 30", rel)
        self.assertIn("forc_conv_thr = 0.0005", rel.replace("5.0d-4", "0.0005").replace("5d-4", "0.0005"))
        self.assertIn("&IONS", rel)
        self.assertIn("ion_dynamics = 'bfgs'", rel)
        pos = rel.split("ATOMIC_POSITIONS")[1].split("K_POINTS")[0]
        lines = [ln for ln in pos.splitlines() if ln.strip().startswith(("B ", "N "))]
        self.assertFalse(lines[0].rstrip().endswith("0 0 0"))
        self.assertTrue(lines[1].rstrip().endswith("0 0 0"))
        self.assertNotIn("0 0 0", out["scf.in"].split("ATOMIC_POSITIONS")[1].split("K_POINTS")[0])
        self.assertNotIn(Q.RELAX_INPUT, Q.render_inputs(Q.load_template("hbn"), pseudos=lib))

    def test_free_radius(self):
        r = hbn(free_radius=1.0, center=[0.333333333333, 0.666666666667, 0.0])     # on the B atom: N is 1.45 A away
        n, _ = Q.normalize(r)
        self.assertEqual(Q.relax_fixed_atoms(n), [1])
        r = hbn(free_radius=2.0, center=[0.333333333333, 0.666666666667, 0.0])
        self.assertEqual(Q.relax_fixed_atoms(Q.normalize(r)[0]), [])
        # the defect builder's centre is the default
        r = hbn(free_radius=1.0)
        r["defect"] = {"label": "test", "center": [0.666666666667, 0.333333333333, 0.0]}
        self.assertEqual(Q.relax_fixed_atoms(Q.normalize(r)[0]), [0])

    def test_errors(self):
        self.assertIn("relax.fixed", codes(hbn(fixed=[3])))
        self.assertIn("relax.all_fixed", codes(hbn(fixed=[1, 2])))
        self.assertIn("relax.center", codes(hbn(free_radius=3.0)))
        self.assertIn("relax.nstep", codes(hbn(nstep=1000)))
        self.assertIn("relax.unknown_field", codes(hbn(stress=True)))                # (cell is relax.cell: vc-relax)
        self.assertIn("relax.loose", codes(hbn(forc_conv_thr=0.05)))
        r = hbn()
        r["defect"] = "a vacancy"
        self.assertIn("defect.format", codes(r))

    def test_estimate(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        plain = Q.estimate_size(Q.load_template("hbn"), lib)
        rel = Q.estimate_size(hbn(), lib)
        self.assertIsNone(plain["relax_steps"])
        self.assertEqual(rel["relax_steps"], 5)
        self.assertGreater(rel["work"], plain["work"])
        self.assertAlmostEqual(rel["work"] - plain["work"], rel["work_relax"], delta=1)


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
def hbn_vc(**cell):
    """hBN with explicit lattice vectors (ibrav 0) and a variable-cell relaxation."""
    r = copy.deepcopy(Q.load_template("hbn"))
    n, _ = Q.normalize(r)
    r["structure"]["lattice"] = {"ibrav": 0, "vectors": [[round(float(x), 10) for x in v]
                                                          for v in Q.cell_vectors(n["structure"]["lattice"])]}
    r["relax"] = {"cell": cell or True}
    r["electrons"] = dict(r.get("electrons") or {}, conv_thr=1e-11)
    return r


class VcRelaxRecipe(unittest.TestCase):
    def test_defaults_input_and_checks(self):
        n, issues = Q.normalize(hbn_vc())
        self.assertFalse(Q.errors(issues))
        self.assertEqual(n["relax"]["cell"], {"cell_dofree": "all", "press": 0.0, "press_conv_thr": 0.5, "cell_factor": 2.0})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        rel = Q.render_inputs(hbn_vc(cell_dofree="2Dxy", press=10, press_conv_thr=0.2), pseudos=lib)[Q.RELAX_INPUT]
        self.assertIn("calculation = 'vc-relax'", rel)
        self.assertIn("&IONS", rel)
        cell_nl = rel.split("&CELL")[1].split("/")[0]
        self.assertIn("cell_dynamics = 'bfgs'", cell_nl)
        self.assertIn("cell_dofree = '2Dxy'", cell_nl)
        self.assertIn("press = 10", cell_nl.replace("10.0", "10").replace("1.0d1", "10").replace("1d1", "10"))
        self.assertIn("cell_factor", cell_nl)
        self.assertLess(rel.index("&CELL"), rel.index("ATOMIC_SPECIES"))
        # hBN has 20 Angstrom of vacuum: "all" would shrink it - a warning; 2Dxy does not
        self.assertIn("relax.cell.vacuum", {i.code for i in Q.check_recipe(hbn_vc(), lib)})
        self.assertNotIn("relax.cell.vacuum", {i.code for i in Q.check_recipe(hbn_vc(cell_dofree="2Dxy"), lib)})
        loose = hbn_vc(cell_dofree="2Dxy")
        loose["electrons"]["conv_thr"] = 1e-6
        self.assertIn("relax.cell.conv_thr", {i.code for i in Q.check_recipe(loose, lib)})

    def test_pulay_warning(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        r = hbn_vc(cell_dofree="2Dxy")
        n, _ = Q.normalize(r)
        wc = max(float(lib.get(sp["pseudo"]).get("wfc_cutoff") or 0) for sp in n["species"])
        self.assertGreater(wc, 0)
        r["cutoffs"] = {"ecutwfc": wc * 1.1, "ecutrho": wc * 8}
        self.assertIn("cutoff.pulay", {i.code for i in Q.check_recipe(r, lib)})
        r["cutoffs"] = {"ecutwfc": wc * 1.4, "ecutrho": wc * 8}
        self.assertNotIn("cutoff.pulay", {i.code for i in Q.check_recipe(r, lib)})
        r.pop("relax")                                       # no cell relaxation: no Pulay warning
        r["cutoffs"] = {"ecutwfc": wc * 1.1, "ecutrho": wc * 8}
        self.assertNotIn("cutoff.pulay", {i.code for i in Q.check_recipe(r, lib)})

    def test_bad_cells(self):
        for cell, code in (({"cell_dofree": "sideways"}, "relax.cell.cell_dofree"), ({"cell_factor": 0.5},
                           "relax.cell.cell_factor"), ({"pressure": 1}, "relax.unknown_field")):
            self.assertIn(code, {i.code for i in Q.errors(Q.normalize(hbn_vc(**cell))[1])}, cell)

    def test_final_cell_in_alat_units(self):
        text = ("     lattice parameter (alat)  =      10.2000  a.u.\n"
                "CELL_PARAMETERS (alat= 10.20000000)\n  -0.500000000   0.000000000   0.500000000\n"
                "   0.000000000   0.500000000   0.500000000\n  -0.500000000   0.500000000   0.000000000\n\n"
                "CELL_PARAMETERS (alat= 10.20000000)\n  -0.505000000   0.000000000   0.505000000\n"
                "   0.000000000   0.505000000   0.505000000\n  -0.505000000   0.505000000   0.000000000\n")
        c = R.final_cell(text)
        self.assertAlmostEqual(c[0][2], 0.505 * 10.2 * Q.BOHR_ANGSTROM, places=8)          # the last block
        self.assertAlmostEqual(R._cell_info(c)["a"], (2 ** 0.5) * 0.505 * 10.2 * Q.BOHR_ANGSTROM, places=6)
        self.assertIsNone(R.final_cell("no cell here"))


class RelaxRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.work = os.path.join(self.tmp.name, "job")

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, recipe, mode="", **kw):
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.005")
        return R.run_recipe(recipe, self.work, self.lib, programs=PROGRAMS, env=env, launcher=[], poll_s=0.02,
                            prefix="hbn", **kw)

    def test_vc_relax_then_bands(self):
        r = hbn_vc(cell_dofree="2Dxy")
        res = self.run_it(r, "", )
        cell = res.summary["relax"]["cell"]
        self.assertAlmostEqual(cell["length_change_pct"]["a"], 3.0, places=3)          # the stand-in grows it 3 %
        self.assertAlmostEqual(cell["volume_change_pct"], 100 * (1.03 ** 3 - 1), places=2)
        self.assertEqual((cell["cell_dofree"], cell["pressure_kbar"]), ("2Dxy", 0.12))
        relaxed = Q.load_recipe(open(res.files[R.RELAXED_FILE]).read())
        self.assertNotIn("relax", relaxed)
        v0 = r["structure"]["lattice"]["vectors"]
        v1 = relaxed["structure"]["lattice"]["vectors"]
        self.assertEqual(relaxed["structure"]["lattice"]["ibrav"], 0)
        self.assertAlmostEqual(v1[0][0], 1.03 * v0[0][0], places=6)
        for name in ("scf.in", "qe_bands.in"):                                          # the next runs: the new cell
            with open(os.path.join(self.work, name)) as fh:
                cp = fh.read().split("CELL_PARAMETERS")[1].split("ATOMIC_POSITIONS")[0]
            self.assertIn(f"{1.03 * v0[0][0]:.6f}"[:7], cp, name)

    def test_relax_then_bands(self):
        steps = []
        r = hbn(fixed=[1])
        r["dos"] = True
        res = self.run_it(r, progress=lambda f, m: steps.append((f, m)))
        s = res.summary
        self.assertEqual(list(s["steps"])[:2], ["relax", "scf"])
        rel = s["relax"]
        self.assertTrue(rel["converged"])
        self.assertEqual((rel["bfgs_steps"], rel["fixed_atoms"], rel["atoms"]), (3, 1, 2))
        self.assertAlmostEqual(rel["energy_change_eV"], -0.03 * R.RY_EV, places=5)
        self.assertEqual(rel["all_displacements_A"][0], 0.0)
        self.assertAlmostEqual(rel["all_displacements_A"][1], 0.003 * 2.504, places=4)
        self.assertEqual(rel["displacements"][0]["atom"], 2)
        self.assertAlmostEqual(rel["total_force_Ry_bohr"], 0.0125, places=6)
        # the SCF, bands and DOS inputs carry the relaxed positions; the relaxed recipe has no relax field
        for name in ("scf.in", "qe_bands.in", "dos_nscf.in"):
            with open(os.path.join(self.work, name)) as fh:
                self.assertIn("0.6696666667", fh.read(), name)
        relaxed = Q.load_recipe(open(res.files[R.RELAXED_FILE]).read())
        self.assertNotIn("relax", relaxed)
        self.assertAlmostEqual(relaxed["structure"]["atoms"][1][1], 0.669666666667, places=8)
        self.assertEqual(relaxed["structure"]["atoms"][0][1:], r["structure"]["atoms"][0][1:])
        self.assertTrue(any(m.startswith("relaxation: step") for _, m in steps))
        fr = [f for f, _ in steps]
        self.assertEqual(fr, sorted(fr))
        self.assertIn(R.RELAXED_FILE, os.listdir(self.work))
        self.run_it(r)                               # the same folder again: its files are the run's own

    def test_not_converged(self):
        res = self.run_it(hbn(nstep=4), mode="relaxmax")
        rel = res.summary["relax"]
        self.assertFalse(rel["converged"])
        self.assertEqual(rel["bfgs_steps"], 4)
        self.assertTrue(any("not converged in 4 steps" in w for w in res.summary["warnings"]))
        self.assertAlmostEqual(rel["max_displacement_A"], 0.004 * 2.504, places=4)


QE_OUTPUT = """
     Program PWSCF v.7.5 starts on 16Oct2026 at 10:00:00
!    total energy              =     -93.45522180 Ry
     Total force =     0.034121     Total SCF correction =     0.000041
     number of scf cycles    =   1
     number of bfgs steps    =   0

!    total energy              =     -93.45790000 Ry
     Total force =     0.000391     Total SCF correction =     0.000002
     bfgs converged in   6 scf cycles and   5 bfgs steps
     (criteria: energy <  1.0E-04 Ry, force <  1.0E-03Ry/Bohr)

     End of BFGS Geometry Optimization

     Final energy   =     -93.4579000000 Ry
Begin final coordinates

ATOMIC_POSITIONS (angstrom)
Si               0.0000000000        0.0000000000        0.0000000000    0   0   0
Si               1.3200000000        1.3575000000        1.3575000000
End final coordinates
"""


class ReadQeOutput(unittest.TestCase):
    def test_final_coordinates(self):
        r = {"name": "Si", "structure": {"lattice": {"ibrav": 0, "vectors": [[0, 2.715, 2.715], [2.715, 0, 2.715],
                                                                             [2.715, 2.715, 0]]},
                                         "positions": "angstrom", "atoms": [["Si", 0, 0, 0], ["Si", 1.3575, 1.3575, 1.3575]]},
             "species": {"Si": {"pseudo": "Si.upf"}}, "cutoffs": {"ecutwfc": 30},
             "bands": {"path": {"points": [[0, 0, 0, 10, "G"], [0.5, 0, 0.5, 1, "X"]]}},
             "relax": {"fixed": [1]}}
        out, info = R.relaxed_recipe(r, QE_OUTPUT)
        self.assertNotIn("relax", out)
        self.assertEqual(out["structure"]["positions"], "angstrom")
        self.assertEqual(out["structure"]["atoms"][1], ["Si", 1.32, 1.3575, 1.3575])
        self.assertTrue(info["converged"])
        self.assertEqual((info["bfgs_steps"], info["scf_cycles"], info["fixed_atoms"]), (5, 6, 1))
        self.assertAlmostEqual(info["max_displacement_A"], 0.0375, places=6)
        self.assertAlmostEqual(info["energy_change_eV"], (-93.4579 + 93.4552218) * R.RY_EV, places=5)
        self.assertEqual(info["total_force_Ry_bohr"], 0.000391)
        with self.assertRaises(R.QERunError):
            R.relaxed_recipe(r, "no positions here")


if __name__ == "__main__":
    unittest.main()


class FormRecipe(unittest.TestCase):
    """What the web form's Relaxation tab writes (P1, 20 Dec 2026; web/src/pages/dft/RelaxTools.test.tsx makes the same
    fields): the phonon-grade preset on a vc-relax, tstress / tprnfor in extra.control - accepted without a relaxation
    warning and written to pw.x as given."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])

    def form(self):
        r = hbn_vc(cell_dofree="2Dxy", press_conv_thr=0.1)
        r["relax"].update(forc_conv_thr=1e-5, etot_conv_thr=1e-6)
        r.setdefault("electrons", {})["conv_thr"] = 1e-12
        r["extra"] = {"control": {"tstress": True, "tprnfor": True}}
        return r

    def test_phonon_grade_vc_relax_is_accepted(self):
        issues = Q.check_recipe(self.form(), self.lib)
        self.assertFalse(Q.errors(issues), [i.message for i in Q.errors(issues)])
        self.assertFalse([i.code for i in issues if i.level == "warning" and i.code.startswith("relax")])
        n, _ = Q.normalize(self.form())
        self.assertEqual(n["relax"]["cell"]["press_conv_thr"], 0.1)
        self.assertEqual((n["relax"]["forc_conv_thr"], n["relax"]["etot_conv_thr"]), (1e-5, 1e-6))

    def test_written_as_given(self):
        def val(text, key):
            line = next(ln for ln in text.splitlines() if ln.strip().startswith(key + " "))
            return float(line.split("=")[1].strip().replace("d", "e").replace("D", "e"))
        out = Q.render_inputs(self.form(), pseudos=self.lib)
        rel, scf = out[Q.RELAX_INPUT], out["scf.in"]
        self.assertIn("calculation = 'vc-relax'", rel)
        self.assertEqual(val(rel, "forc_conv_thr"), 1e-5)
        self.assertEqual(val(rel, "etot_conv_thr"), 1e-6)
        self.assertEqual(val(rel.split("&CELL")[1], "press_conv_thr"), 0.1)
        self.assertEqual(val(scf, "conv_thr"), 1e-12)
        for text in (rel, scf):
            self.assertIn("tstress = .true.", text)
            self.assertIn("tprnfor = .true.", text)
