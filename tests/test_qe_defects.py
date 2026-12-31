# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The defect builder (prayoga_dft.qe_defects, D-1): the host's sites by symmetry class, its empty places, the smallest
supercells with the defect's images far enough apart (3D and 2D), and the defect supercell recipes - vacancy,
substitution, antisite, interstitial, a complex -, with the library's file for a new element, smearing, the bands,
the relaxation and the defect's description."""
import os
import tempfile
import unittest

import numpy as np

import _paths  # noqa: F401
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_defects as D
from prayoga_dft.qe_library import PseudoLibrary

A = 5.431 / 2


def silicon():
    return {"name": "Si", "structure": {"lattice": {"ibrav": 0, "vectors": [[0, A, A], [A, 0, A], [A, A, 0]]},
                                        "positions": "crystal", "atoms": [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]]},
            "species": {"Si": {"pseudo": "Si.pbe.UPF"}}, "cutoffs": {"ecutwfc": 30, "ecutrho": 240},
            "occupations": {"kind": "fixed"}, "scf": {"kmesh": [8, 8, 8], "nbnd": 8},
            "bands": {"nbnd": 8, "path": {"units": "crystal_b", "points": [[0.5, 0.5, 0.5, 50, "L"], [0, 0, 0, 60, "G"],
                                                                          [0.5, 0, 0.5, 40, "X"], [0.5, 0.25, 0.75, 1, "W"]]}}}


def gaas():
    r = silicon()
    r["name"] = "GaAs"
    a = 5.653 / 2
    r["structure"] = {"lattice": {"ibrav": 0, "vectors": [[0, a, a], [a, 0, a], [a, a, 0]]}, "positions": "crystal",
                      "atoms": [["Ga", 0, 0, 0], ["As", 0.25, 0.25, 0.25]]}
    r["species"] = {"Ga": {"pseudo": "Ga.UPF"}, "As": {"pseudo": "As.UPF"}}
    return r


class Sites(unittest.TestCase):
    def test_host_sites(self):
        s = D.host_sites(silicon())
        self.assertEqual((s["spacegroup"], s["number"], s["dimensionality"]), ("Fd-3m", 227, "3D"))
        self.assertEqual(len(s["classes"]), 1)
        c = s["classes"][0]
        self.assertEqual((c["species"], c["count"], c["atoms"]), ("Si", 2, [1, 2]))
        self.assertEqual(c["neighbours"]["species"], {"Si": 4})
        self.assertAlmostEqual(c["neighbours"]["distance_A"], 2.3517, places=3)
        g = D.host_sites(gaas())
        self.assertEqual([c["species"] for c in g["classes"]], ["Ga", "As"])
        h = D.host_sites(Q.load_template("hbn"))
        self.assertEqual((h["dimensionality"], len(h["classes"])), ("2D", 2))

    def test_interstitials(self):
        v = D.interstitial_sites(silicon())
        self.assertEqual(v[0]["kind"], "tetrahedral")
        self.assertAlmostEqual(v[0]["radius_A"], 2.352, places=2)
        self.assertEqual(v[0]["neighbours"], {"Si": 4})
        self.assertIn([0.5, 0.5, 0.5], [x["frac"] for x in v[:1]])
        hexa = [x for x in v if x["kind"] == "hexagonal"]
        self.assertTrue(hexa and abs(hexa[0]["radius_A"] - 2.25) < 0.01 and hexa[0]["neighbours"] == {"Si": 6})
        self.assertTrue(any(x["kind"] == "bond-centred" and abs(x["radius_A"] - 1.176) < 0.01 for x in v))
        # fcc: octahedral and tetrahedral holes
        a = 3.61 / 2
        cu = {"name": "Cu", "structure": {"lattice": {"ibrav": 0, "vectors": [[0, a, a], [a, 0, a], [a, a, 0]]},
                                          "positions": "crystal", "atoms": [["Cu", 0, 0, 0]]},
              "species": {"Cu": {"pseudo": "Cu.UPF"}}, "cutoffs": {"ecutwfc": 40},
              "bands": {"path": {"points": [[0, 0, 0, 10, "G"], [0.5, 0, 0.5, 1, "X"]]}}}
        holes = [x for x in D.interstitial_sites(cu) if not x["saddle"]]
        self.assertEqual([(x["kind"], x["count"]) for x in holes], [("octahedral", 1), ("tetrahedral", 2)])
        # a flat layer: the middle of the hexagon, in the plane
        h = D.interstitial_sites(Q.load_template("hbn"))
        self.assertEqual(h[0]["frac"], [0.0, 0.0, 0.0])
        self.assertEqual(h[0]["neighbours"], {"B": 3, "N": 3})


class Supercells(unittest.TestCase):
    def test_silicon(self):
        o = D.supercell_options(silicon(), 10.0, 128)
        rec = o["recommended"]
        self.assertEqual((rec["atoms"], rec["cells"]), (48, 24))
        self.assertGreaterEqual(rec["image_distance_A"], 10.0)
        self.assertEqual(round(abs(np.linalg.det(np.array(rec["matrix"], float)))), 24)
        self.assertGreater(np.linalg.det(np.array(rec["matrix"], float)), 0)
        by_label = {x["label"]: x for x in o["options"]}
        self.assertEqual(by_label["conventional 2 x 2 x 2"]["atoms"], 64)
        self.assertAlmostEqual(by_label["conventional 2 x 2 x 2"]["image_distance_A"], 10.862, places=2)
        self.assertEqual(by_label["3 x 3 x 3"]["atoms"], 54)
        self.assertTrue(by_label["5 x 5 x 5"]["over_limit"])
        self.assertEqual(sum(x["recommended"] for x in o["options"]), 1)
        self.assertAlmostEqual(o["host_image_distance_A"], 3.840, places=2)

    def test_layer_and_limit(self):
        o = D.supercell_options(Q.load_template("hbn"), 10.0, 128)
        rec = o["recommended"]
        self.assertEqual((o["dimensionality"], rec["atoms"], rec["matrix"][2]), ("2D", 32, [0, 0, 1]))
        self.assertAlmostEqual(rec["image_distance_A"], 10.016, places=2)
        # not reachable within the limit: the farthest apart there is
        o = D.supercell_options(silicon(), 20.0, 64)
        self.assertLessEqual(o["recommended"]["atoms"], 64)
        self.assertLess(o["recommended"]["image_distance_A"], 20.0)
        self.assertIn("largest within the limit", o["recommended"]["label"])


class MakeDefect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])

    def tearDown(self):
        self.tmp.cleanup()

    def test_vacancy(self):
        si = silicon()
        M = D.supercell_options(si)["recommended"]["matrix"]
        r, notes, info = D.make_defect(si, M, [{"kind": "vacancy", "site": 1}], relax={"free_radius": 6.0})
        self.assertEqual(len(r["structure"]["atoms"]), 47)
        self.assertEqual(info["label"], "V_Si")
        self.assertEqual(info["center"], [0.5, 0.5, 0.5])
        self.assertEqual(info["vacancies"], [[0.5, 0.5, 0.5]])
        self.assertEqual(r["defect"], info)
        self.assertEqual(r["relax"], {"free_radius": 6.0, "center": [0.5, 0.5, 0.5]})
        self.assertEqual(r["occupations"]["kind"], "smearing")
        self.assertEqual(r["bands"]["nbnd"], "auto")
        self.assertNotIn("nbnd", r["scf"])
        self.assertEqual(r["scf"]["kmesh"], [3, 3, 3])
        self.assertLessEqual(sum(p[3] for p in r["bands"]["path"]["points"][:-1]), 44)
        self.assertEqual((r["bands"]["conv_thr"], r["bands"]["diago_full_acc"]), (1e-6, False))   # no library
        self.assertTrue(r["name"].startswith("Si: V_Si (47 atoms)"))
        self.assertIn("24-fold supercell", notes[0])
        # the empty place is where an atom was: nothing within 2 Angstrom of the centre, 4 neighbours at the bond
        n, issues = Q.normalize(r)
        self.assertFalse(Q.errors(issues), [i.message for i in issues if i.level == "error"])
        cell = Q.cell_vectors(n["structure"]["lattice"])
        frac = Q.cartesian_positions(n) @ np.linalg.inv(cell)
        d = np.sort(Q.image_distances(cell, frac, [0.5, 0.5, 0.5]))
        self.assertGreater(d[0], 2.3)
        self.assertAlmostEqual(d[3], 2.3517, places=3)
        self.assertGreater(d[4], 3.5)
        fixed = Q.relax_fixed_atoms(n)
        self.assertTrue(0 < len(fixed) < 47)
        self.assertIn("relax.atoms", {i.code for i in Q.check_recipe(r)})

    def test_substitution_with_the_library(self):
        r, notes, info = D.make_defect(Q.load_template("hbn"), [4, 4, 1],
                                       [{"kind": "substitution", "site": 1, "element": "C"}], library=self.lib)
        self.assertEqual(r["species"]["C"], {"pseudo": "C.pbe-n-kjpaw_psl.1.0.0.UPF"})
        self.assertEqual(r["bands"]["nbnd"], 75)          # 129 electrons: 65 occupied + 10 empty (not 132)
        self.assertTrue(any(n.startswith("bands: 75 (65 occupied") for n in notes), notes)
        self.assertEqual(r["bands"]["conv_thr"], 1.3e-7)  # 10 x 1e-10 x 129 electrons: ethr 1e-10 Ry
        self.assertEqual(info["operations"][0]["label"], "C_B")
        self.assertEqual(info["center"], [0.5, 0.5, 0.0])
        self.assertEqual([a[0] for a in r["structure"]["atoms"]].count("C"), 1)
        self.assertEqual(r["structure"]["atoms"][info["atoms"][0] - 1][0], "C")
        self.assertEqual(r["structure"]["atoms"][info["atoms"][0] - 1][1:], [0.5, 0.5, 0.0])
        self.assertFalse(Q.errors(Q.check_recipe(r, pseudos=self.lib)))
        self.assertNotIn("relax", r)

    def test_complex_antisite_interstitial(self):
        si = silicon()
        r, _, info = D.make_defect(si, [3, 3, 3], [{"kind": "substitution", "site": 1, "element": "N"},
                                                    {"kind": "vacancy", "site": 1}])
        self.assertEqual(info["label"], "N_Si+V_Si")
        n, _ = Q.normalize(r)
        cell = Q.cell_vectors(n["structure"]["lattice"])
        frac = Q.cartesian_positions(n) @ np.linalg.inv(cell)
        nat = frac[info["atoms"][0] - 1]
        self.assertAlmostEqual(float(Q.image_distances(cell, np.array([nat]), info["vacancies"][0])[0]), 2.3517,
                               places=3)                     # the vacancy is next to the N (the NV centre's shape)
        g, _, gi = D.make_defect(gaas(), [2, 2, 2], [{"kind": "antisite", "site": 1, "element": "As"}])
        self.assertEqual(gi["label"], "As_Ga")
        self.assertEqual([a[0] for a in g["structure"]["atoms"]].count("As"), 9)
        self.assertNotIn("Ga1", g["species"])
        hole = D.interstitial_sites(si)[0]["frac"]
        i, _, ii = D.make_defect(si, [3, 3, 3], [{"kind": "interstitial", "element": "Si", "position": hole}])
        self.assertEqual((ii["label"], len(i["structure"]["atoms"]), ii["atoms"]), ("Si_i", 55, [55]))
        self.assertEqual(ii["center"], [0.5, 0.5, 0.5])

    def test_refusals(self):
        si = silicon()
        bad = [([], "no defect"), ([{"kind": "swap", "site": 1}], "kind is one of"),
               ([{"kind": "substitution", "site": 1}], "chemical element"),
               ([{"kind": "substitution", "site": 1, "element": "Si"}], "is Si already"),
               ([{"kind": "antisite", "site": 1, "element": "C"}], "another element of the host"),
               ([{"kind": "vacancy", "site": 5}], "the host has 2 atoms"),
               ([{"kind": "interstitial", "element": "H", "position": [0.01, 0, 0]}], "not an empty place"),
               ([{"kind": "vacancy", "atom": 3}, {"kind": "vacancy", "atom": 3}], "already changed")]
        for ops, msg in bad:
            with self.subTest(msg=msg):
                with self.assertRaises(D.DefectError) as cm:
                    D.make_defect(si, [2, 2, 2], ops)
                self.assertIn(msg, str(cm.exception))
        with self.assertRaises(D.DefectError):
            D.make_defect(si, [6, 6, 6], [{"kind": "vacancy", "site": 1}])            # 432 atoms
        r, _, _ = D.make_defect(si, [2, 2, 2], [{"kind": "vacancy", "site": 1}])
        with self.assertRaises(D.DefectError) as cm:
            D.make_defect(r, [1, 1, 1], [{"kind": "vacancy", "site": 1}])
        self.assertIn("already a defect supercell", str(cm.exception))


class SpinAndSymmetry(unittest.TestCase):
    """D-2: spins on the defect, symmetry breaking, the host reference."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.hbn = Q.load_template("hbn")

    def test_shells(self):
        r, _, info = D.make_defect(self.hbn, [4, 4, 1], [{"kind": "substitution", "site": 1, "element": "C"}])
        first, second = info["shells"]
        self.assertEqual(len(first), 3)
        self.assertEqual(len(second), 6)
        atoms = r["structure"]["atoms"]
        self.assertTrue(all(atoms[i - 1][0] == "N" for i in first))
        self.assertTrue(all(atoms[i - 1][0] == "B" for i in second))
        self.assertNotIn(info["atoms"][0], first)

    def test_spin_on_the_shell(self):
        r, notes, info = D.make_defect(self.hbn, [4, 4, 1], [{"kind": "vacancy", "site": 2}], library=self.lib,
                                       spin={"moment": 1})
        self.assertEqual(r["spin"], "collinear")
        self.assertEqual(r["species"]["B1"]["starting_magnetization"], 0.5)
        self.assertNotIn("starting_magnetization", r["species"]["B"])
        self.assertEqual(r["extra"]["system"]["tot_magnetization"], 1.0)
        self.assertEqual(sorted(i for i, a in enumerate(r["structure"]["atoms"], 1) if a[0] == "B1"),
                         info["shells"][0])
        self.assertEqual(info["spin"]["species"], {"B": "B1"})
        self.assertTrue(any(n.startswith("spin: collinear") for n in notes))
        self.assertFalse(Q.errors(Q.check_recipe(r, pseudos=self.lib)))
        self.assertIn("starting_magnetization(", Q.render_inputs(r, pseudos=self.lib)["scf.in"])

    def test_spin_on_the_defect(self):
        r, _, info = D.make_defect(self.hbn, [4, 4, 1], [{"kind": "substitution", "site": 1, "element": "C"}],
                                   library=self.lib, spin={"on": "defect", "start": 0.3})
        self.assertEqual(info["spin"]["species"], {"C": "C1"})
        self.assertNotIn("C", r["species"])               # the one C atom has its own species now
        self.assertEqual(r["species"]["C1"]["starting_magnetization"], 0.3)
        self.assertNotIn("extra", r)
        with self.assertRaises(D.DefectError) as cm:
            D.make_defect(self.hbn, [4, 4, 1], [{"kind": "vacancy", "site": 2}], spin={"on": "defect"})
        self.assertIn("no atom of its own", str(cm.exception))
        for bad in ({"start": 0}, {"start": 2}, {"moment": -1}, {"on": "all"}, {"spin": 1}):
            with self.assertRaises(D.DefectError):
                D.make_defect(self.hbn, [4, 4, 1], [{"kind": "vacancy", "site": 2}], spin=bad)

    def test_distortion(self):
        ops = [{"kind": "vacancy", "site": 1}]
        r0, _, i0 = D.make_defect(self.hbn, [4, 4, 1], ops, relax={})
        r1, notes, i1 = D.make_defect(self.hbn, [4, 4, 1], ops, relax={}, distort={"amplitude": 0.2, "seed": 3})
        self.assertEqual(i1["distortion"]["atoms"], i1["shells"][0])
        n0 = Q.normalize(r0)[0]
        cell = np.asarray(Q.cell_vectors(n0["structure"]["lattice"]))
        moved = []
        for a, b in zip(r0["structure"]["atoms"], r1["structure"]["atoms"]):
            d = np.asarray(b[1:]) - np.asarray(a[1:])
            moved.append(float(np.linalg.norm((d - np.round(d)) @ cell)))
        self.assertEqual([i + 1 for i, m in enumerate(moved) if m > 1e-6], i1["shells"][0])
        self.assertTrue(all(abs(moved[i - 1] - 0.2) < 1e-6 for i in i1["shells"][0]))
        again = D.make_defect(self.hbn, [4, 4, 1], ops, relax={}, distort={"amplitude": 0.2, "seed": 3})[0]
        self.assertEqual(again["structure"]["atoms"], r1["structure"]["atoms"])      # the seed repeats it
        with self.assertRaises(D.DefectError) as cm:
            D.make_defect(self.hbn, [4, 4, 1], ops, distort=True)
        self.assertIn("needs the relaxation", str(cm.exception))
        with self.assertRaises(D.DefectError):
            D.make_defect(self.hbn, [4, 4, 1], ops, relax={}, distort={"amplitude": 1.0})

    def test_smearing(self):
        """A defect in a semiconductor or insulator gets a narrow smearing (D-3 pilot); in a metal its own."""
        r, notes, _ = D.make_defect(self.hbn, [4, 4, 1], [{"kind": "vacancy", "site": 2}])
        self.assertEqual(r["occupations"], {"kind": "smearing", "smearing": "mv", "degauss": D.DEFECT_DEGAUSS})
        self.assertTrue(any("narrow smearing" in n for n in notes))
        h, _, _ = D.make_host_reference(self.hbn, [4, 4, 1], like=r)
        self.assertEqual(h["occupations"], r["occupations"])
        al = {"name": "Al", "structure": {"lattice": {"ibrav": 0, "vectors": [[0, 2.025, 2.025], [2.025, 0, 2.025],
                                                                              [2.025, 2.025, 0]]},
                                          "positions": "crystal", "atoms": [["Al", 0, 0, 0]]},
              "species": {"Al": {"pseudo": "Al.upf"}}, "cutoffs": {"ecutwfc": 30},
              "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.02},
              "bands": {"path": {"points": [[0, 0, 0, 10, "G"], [0.5, 0, 0.5, 1, "X"]]}}}
        m, _, _ = D.make_defect(al, [3, 3, 3], [{"kind": "vacancy", "site": 1}])
        self.assertEqual(m["occupations"]["degauss"], 0.02)
        forced, _, _ = D.make_defect(al, [3, 3, 3], [{"kind": "vacancy", "site": 1}], metal=False)
        self.assertEqual(forced["occupations"]["degauss"], D.DEFECT_DEGAUSS)

    def test_host_reference(self):
        d, _, info = D.make_defect(self.hbn, [4, 4, 1], [{"kind": "substitution", "site": 1, "element": "C"}],
                                   library=self.lib, relax={}, spin=True)
        h, notes, hi = D.make_host_reference(self.hbn, [4, 4, 1], library=self.lib, like=d)
        self.assertTrue(hi["reference"])
        self.assertEqual(hi["atoms_total"], 32)
        self.assertEqual(len(h["structure"]["atoms"]), 32)
        self.assertNotIn("relax", h)
        self.assertEqual(h["spin"], self.hbn.get("spin", "none"))
        self.assertEqual(h["cutoffs"], d["cutoffs"])
        self.assertEqual(h["occupations"], d["occupations"])
        self.assertEqual(h["bands"]["path"], d["bands"]["path"])
        self.assertEqual(h["scf"]["kmesh"], d["scf"]["kmesh"])
        self.assertIsInstance(h["bands"]["nbnd"], int)
        self.assertFalse(Q.errors(Q.check_recipe(h, pseudos=self.lib)))
        alone = D.make_host_reference(self.hbn, [4, 4, 1], library=self.lib)[0]
        self.assertEqual(alone["bands"]["nbnd"], h["bands"]["nbnd"])
        with self.assertRaises(D.DefectError):
            D.make_host_reference(self.hbn, [3, 3, 1], like=d)        # another supercell
        with self.assertRaises(D.DefectError):
            D.make_host_reference(d, [1, 1, 1])                        # not the host crystal
        with self.assertRaises(D.DefectError):
            D.make_host_reference(self.hbn, [4, 4, 1], like=h)         # like: a defect, not a reference


if __name__ == "__main__":
    unittest.main()
