# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Changing a recipe's physics (G-3): starting moments per atom (species split by moment, DFT+U carried over, the spin
switched on), the distinct ferro / antiferromagnetic orders of a cell, supercells (atoms, path, k-mesh), DFT+U
suggestions and the special k-points for the path editor."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "dft"))

import numpy as np  # noqa: E402

import prayoga_dft.qe as Q  # noqa: E402

try:
    import pymatgen  # noqa: F401
    import prayoga_dft.qe_edit as E
    HAVE = True
except ImportError:                                         # pragma: no cover
    HAVE = False


def square(a=3.0, c=6.0, atoms=(("Mn", 0, 0, 0), ("O", 0.5, 0.5, 0.5))):
    """A tetragonal cell with one Mn (and an O) - the toy antiferromagnet."""
    return {"format": Q.FORMAT, "version": Q.VERSION, "name": "MnO toy",
            "structure": {"lattice": {"ibrav": 0, "vectors": [[a, 0, 0], [0, a, 0], [0, 0, c]]}, "positions": "crystal",
                          "atoms": [list(x) for x in atoms]},
            "species": {"Mn": {"pseudo": "Mn.upf"}, "O": {"pseudo": "O.upf"}}, "spin": "none",
            "cutoffs": {"ecutwfc": 40, "ecutrho": 320}, "scf": {"kmesh": [8, 8, 4]},
            "hubbard": {"projector": "ortho-atomic", "u": {"Mn-3d": 3.9}},
            "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": [[0, 0, 0, 20, "G"], [0.5, 0, 0, 20, "X"],
                                                                                  [0.5, 0.5, 0, 1, "M"]]}}}


@unittest.skipUnless(HAVE, "pymatgen not installed")
class EditTest(unittest.TestCase):
    def test_moments_split_species(self):
        r, _ = E.supercell(square(), [2, 1, 1])
        self.assertEqual([a[0] for a in r["structure"]["atoms"]].count("Mn"), 2)
        out, notes = E.set_site_moments(r, [0.5 if a[0] == "Mn" and a[1] < 0.25 else -0.5 if a[0] == "Mn" else 0
                                            for a in r["structure"]["atoms"]])
        self.assertEqual(sorted(out["species"]), ["Mn1", "Mn2", "O"])
        self.assertEqual(out["species"]["Mn1"], {"pseudo": "Mn.upf", "starting_magnetization": 0.5})
        self.assertEqual(out["species"]["Mn2"]["starting_magnetization"], -0.5)
        self.assertEqual(out["hubbard"]["u"], {"Mn1-3d": 3.9, "Mn2-3d": 3.9})
        self.assertEqual(out["spin"], "collinear")
        self.assertTrue(any("collinear" in n for n in notes))
        norm, issues = Q.normalize(out)
        self.assertFalse([i for i in issues if i.level == "error"], issues)
        self.assertEqual(sorted(m["m"] for m in E.site_moments(out)), [-0.5, 0.0, 0.0, 0.5])
        back, _ = E.set_site_moments(out, [0.0] * 4)                          # all zero: one species per element again
        self.assertEqual(sorted(back["species"]), ["Mn", "O"])
        nc, notes = E.set_site_moments(r, [{"m": 0.5, "theta": 90, "phi": 0} if a[0] == "Mn" else None
                                           for a in r["structure"]["atoms"]])
        self.assertEqual(nc["spin"], "noncollinear")
        self.assertEqual(nc["species"]["Mn"]["angle1"], 90)
        with self.assertRaises(E.EditError):
            E.set_site_moments(r, [2.0, 0, 0, 0])
        with self.assertRaises(E.EditError):
            E.set_site_moments(r, [0.5])

    def test_orders_of_a_square_lattice(self):
        one = E.magnetic_orders(square())
        self.assertEqual([o["kind"] for o in one["orders"]], ["FM"])
        self.assertIn("supercell", one["notes"][0])
        sc, _ = E.supercell(square(), [2, 2, 1])
        res = E.magnetic_orders(sc)
        self.assertEqual(len(res["sites"]), 4)
        kinds = [o["kind"] for o in res["orders"]]
        self.assertEqual(kinds, ["FM", "AFM", "AFM"])                         # checkerboard and stripes, nothing else
        checker = res["orders"][1]
        mn = [sc["structure"]["atoms"][i][1:3] for i in res["sites"]]
        for (x, y), s in zip(mn, checker["signs"]):                          # neighbours opposite: (-1)^(2x + 2y)
            self.assertEqual(s * checker["signs"][0], (-1) ** round(2 * x + 2 * y))
        self.assertEqual(sum(checker["moments"]), 0)
        root2, _ = E.supercell(square(), [[1, 1, 0], [-1, 1, 0], [0, 0, 1]])  # the sqrt2 x sqrt2 cell: checkerboard
        r2 = E.magnetic_orders(root2)
        self.assertEqual([o["kind"] for o in r2["orders"]], ["FM", "AFM"])

    def test_supercell(self):
        sc, notes = E.supercell(square(), [2, 1, 1])
        self.assertEqual(len(sc["structure"]["atoms"]), 4)
        self.assertEqual(sc["structure"]["lattice"]["vectors"][0], [6.0, 0.0, 0.0])
        self.assertEqual(sc["scf"]["kmesh"], [4, 8, 4])
        self.assertEqual(sc["bands"]["path"]["points"][1][:3], [1.0, 0.0, 0.0])    # X of the small cell
        self.assertIn("2x1x1 supercell", sc["name"])
        a = Q.normalize(sc)[0]
        cart_small = Q.cartesian_positions(Q.normalize(square())[0])
        cart_big = Q.cartesian_positions(a)
        self.assertTrue(any(np.allclose(c, cart_small[0]) for c in cart_big))
        with self.assertRaises(E.EditError):
            E.supercell(square(), [0, 1, 1])
        with self.assertRaises(E.EditError):
            E.supercell(square(), [5, 5, 1])                                    # 25 x: too large

    def test_hubbard_and_kpoints(self):
        h = E.hubbard_suggestions(square())
        self.assertEqual(h, [{"species": "Mn", "element": "Mn", "manifold": "3d", "u": 3.9, "suggested": 3.9,
                              "source": "Materials Project (oxides)"}])
        k = E.kpoint_choices(Q.load_template("hbn"))
        labels = {p["label"] for p in k["points"] if p["in_plane"]}
        self.assertTrue({"G", "K", "M"} <= labels)
        self.assertEqual(k["dimensionality"], "2D")
        self.assertEqual(k["standard"][0][4], "G")
        kc = E.kpoint_choices(square())
        self.assertEqual(kc["dimensionality"], "3D")
        self.assertIn("X", {p["label"] for p in kc["points"]})


if __name__ == "__main__":
    unittest.main()
