# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Structure files -> Quantum ESPRESSO recipes (prayoga_dft.qe_structure, the DFT module's "Structure file" source): the
ready-made recipes' and the illustrative projects' structures written as CIF / POSCAR / XSF read back into complete
recipes (no errors with a library) in all three cells; the band path is the standard one and lands on the same
special points in every cell (lengths of k), in-plane only for 2D layers; what cannot be calculated is refused with a
reason; the vacuum and the scale; the structure meta for the 3D view."""
import glob
import os
import tempfile
import unittest
import warnings

import _paths
from _qe_fixtures import make_library

import numpy as np

import prayoga_dft.qe as Q

try:
    import pymatgen  # noqa: F401
    HAS_PMG = True
except ImportError:
    HAS_PMG = False

if HAS_PMG:
    import prayoga_dft.qe_structure as S
    from pymatgen.core import Lattice, Structure
    from pymatgen.io.cif import CifWriter
    from pymatgen.io.vasp import Poscar
    from pymatgen.io.xcrysden import XSF

EXAMPLES = os.path.join(_paths.ROOT, "examples", "skfitter")


def template_structure(tid):
    n, _ = Q.normalize(Q.load_template(tid))
    cell = Q.cell_vectors(n["structure"]["lattice"])
    return Structure(Lattice(cell), [Q.element_of(a["species"]) for a in n["structure"]["atoms"]],
                     Q.cartesian_positions(n), coords_are_cartesian=True)


def files_of(st):
    return [("cif", str(CifWriter(st)), "m.cif"), ("poscar", Poscar(st).get_str(), "POSCAR"),
            ("xsf", XSF(st).to_str(), "m.xsf")]


def k_lengths(recipe):
    rec = 2 * np.pi * np.linalg.inv(np.array(recipe["structure"]["lattice"]["vectors"], float)).T
    return {p[4]: float(np.linalg.norm(np.array(p[:3], float) @ rec)) for p in recipe["bands"]["path"]["points"]}


@unittest.skipUnless(HAS_PMG, "needs pymatgen")
class FromStructureFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        warnings.simplefilter("ignore")
        cls.tmp = tempfile.TemporaryDirectory()
        from prayoga_dft.qe_library import PseudoLibrary
        cls.lib = PseudoLibrary([make_library(os.path.join(cls.tmp.name, "pseudo"))])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_ready_made_structures_round_trip(self):
        expect = {"hbn": ("BN", "P-6m2", "2D", ["G", "M", "K", "G"]), "graphene_soc": ("C", "P6/mmm", "2D", ["G", "M", "K", "G"]),
                  "graphene_hbn": ("BC2N", "P3m1", "2D", ["G", "M", "K", "G"]),
                  "ce": ("Ce", "Fm-3m", "3D", "G X W K G L U W L K U X".split()),
                  "ceo2": ("CeO2", "Fm-3m", "3D", "G X W K G L U W L K U X".split())}
        for tid, (formula, sg, dim, labels) in expect.items():
            st = template_structure(tid)
            for fmt, text, name in files_of(st):
                lengths = {}
                for cell in S.CELLS:
                    with self.subTest(recipe=tid, fmt=fmt, cell=cell):
                        r, info = S.recipe_from_structure(text, name, cell=cell, library=self.lib)
                        self.assertEqual((info["format"], info["formula"], info["spacegroup"]["symbol"],
                                          info["dimensionality"], info["path_labels"]), (fmt, formula, sg, dim, labels))
                        errors = [f"{i.where}: {i.message}" for i in Q.check_recipe(r, pseudos=self.lib) if i.level == "error"]
                        self.assertEqual(errors, [])
                        self.assertEqual(info["missing_pseudos"], [])
                        if dim == "2D":
                            self.assertEqual(info["kmesh"][info["vacuum_axes"][0]], 1)
                        lengths[cell] = k_lengths(r)
                        if cell == "as_given":                         # the file's own cell (a CIF keeps no orientation)
                            n, _ = Q.normalize(r)
                            got = Lattice(Q.cell_vectors(n["structure"]["lattice"]))
                            self.assertTrue(np.allclose(got.abc + got.angles, st.lattice.abc + st.lattice.angles, atol=1e-4))
                            if fmt != "cif":
                                self.assertTrue(np.allclose(got.matrix, st.lattice.matrix, atol=1e-6))
                for cell in ("conventional", "as_given"):
                    for lab, k in lengths["primitive"].items():
                        self.assertAlmostEqual(lengths[cell][lab], k, places=4, msg=f"{tid} {fmt} {cell} {lab}")

    def test_hexagonal_layer_path_points(self):
        """K of a hexagonal layer at |k| = 4 pi / (3 a), M at 2 pi / (sqrt(3) a); in-plane only."""
        r, info = S.recipe_from_structure(str(CifWriter(template_structure("hbn"))), "hbn.cif", library=self.lib)
        k = k_lengths(r)
        a = 2.504
        self.assertAlmostEqual(k["K"], 4 * np.pi / (3 * a), places=3)
        self.assertAlmostEqual(k["M"], 2 * np.pi / (np.sqrt(3) * a), places=3)
        self.assertTrue(all(p[2] == 0.0 for p in r["bands"]["path"]["points"]))
        pts = r["bands"]["path"]["points"]
        self.assertEqual(pts[-1][3], 1)
        self.assertTrue(80 <= sum(p[3] for p in pts[:-1]) + 1 <= 200)            # about 150 k-points in all

    def test_rotated_supercell_in_its_own_cell(self):
        """A rotated 2 x 1 x 1 supercell kept as it is: the special points are found in its frame."""
        st = template_structure("hbn")
        st.make_supercell([[2, 0, 0], [0, 1, 0], [0, 0, 1]])
        rot = np.array([[np.cos(0.4), -np.sin(0.4), 0], [np.sin(0.4), np.cos(0.4), 0], [0, 0, 1]])
        st = Structure(Lattice(np.asarray(st.lattice.matrix) @ rot.T), st.species, st.frac_coords)
        text = Poscar(st).get_str()
        prim, _ = S.recipe_from_structure(text, "POSCAR", library=self.lib)
        given, info = S.recipe_from_structure(text, "POSCAR", cell="as_given", library=self.lib)
        self.assertEqual((info["atoms"]["used"], info["atoms"]["primitive"]), (4, 2))
        for lab, k in k_lengths(prim).items():
            self.assertAlmostEqual(k_lengths(given)[lab], k, places=4)

    def test_illustrative_vasp_structures(self):
        from pymatgen.io.vasp import Vasprun
        found = sorted(glob.glob(os.path.join(EXAMPLES, "*", "vasprun.xml*")))
        if not found:
            self.skipTest("no VASP examples")
        expect = {"graphene-basic": "P6/mmm", "iron-magnetic": "Im-3m", "platinum-soc": "Fm-3m",
                  "mos2-TMDC-2D": "P6_3/mmc", "MnTe-altermagnet": "P6_3/mmc", "EuMnBi": "P-3m1"}
        for path in found:
            ex = os.path.basename(os.path.dirname(path))
            st = Vasprun(path, parse_dos=False, parse_eigen=False, parse_projected_eigen=False,
                         parse_potcar_file=False).final_structure
            lengths = {}
            for cell in S.CELLS:
                with self.subTest(example=ex, cell=cell):
                    r, info = S.recipe_from_structure(str(CifWriter(st)), f"{ex}.cif", cell=cell)
                    self.assertEqual(info["spacegroup"]["symbol"], expect.get(ex, info["spacegroup"]["symbol"]))
                    self.assertEqual([i.message for i in Q.check_recipe(r) if i.level == "error"
                                      and not i.code.startswith("species.pseudo")], [])
                    lengths[cell] = k_lengths(r)
            for cell in ("conventional", "as_given"):
                for lab, k in lengths["primitive"].items():
                    self.assertAlmostEqual(lengths[cell][lab], k, places=3, msg=f"{ex} {cell} {lab}")

    def test_refused_with_a_reason(self):
        st = template_structure("ce")
        with self.assertRaisesRegex(S.StructureError, "no unit cell"):
            S.recipe_from_structure("2\n\nC 0 0 0\nC 0 0 1.4\n", "mol.xyz")
        disordered = str(CifWriter(st)).replace("  1\n", "  0.5\n")
        self.assertIn(" 0.5\n", disordered)
        with self.assertRaisesRegex(S.StructureError, "partial occupancies"):
            S.recipe_from_structure(disordered, "x.cif")
        vasp4 = "fcc test\n1.0\n0 2.58 2.58\n2.58 0 2.58\n2.58 2.58 0\n1\nDirect\n0 0 0\n"   # no element names
        with self.assertRaisesRegex(S.StructureError, "POSCAR"):
            S.recipe_from_structure(vasp4, "POSCAR")
        two = Structure(Lattice.cubic(4.0), ["Si", "Si"], [[0, 0, 0], [0.05, 0, 0]])
        with self.assertRaisesRegex(S.StructureError, "only 0.200 Å apart"):
            S.recipe_from_structure(Poscar(two).get_str(), "POSCAR")
        with self.assertRaisesRegex(S.StructureError, "2D layer only"):
            S.recipe_from_structure(str(CifWriter(st)), "x.cif", vacuum=20.0)
        with self.assertRaisesRegex(S.StructureError, "between 0.5 and 2"):
            S.recipe_from_structure(str(CifWriter(st)), "x.cif", scale=3)
        with self.assertRaisesRegex(S.StructureError, "could not read the file as CIF"):
            S.recipe_from_structure("data_x\n_cell_length_a 3\n", "x.cif")

    def test_vacuum_scale_and_missing_pseudopotentials(self):
        text = str(CifWriter(template_structure("hbn")))
        r, info = S.recipe_from_structure(text, "hbn.cif", cell="as_given", vacuum=30.0, library=self.lib)
        self.assertAlmostEqual(np.linalg.norm(r["structure"]["lattice"]["vectors"][2]), 30.0, places=6)
        self.assertAlmostEqual(info["vacuum_gap"], 30.0, places=3)                 # a flat layer: all of it is vacuum
        self.assertEqual(info["warnings"], [])
        r, info = S.recipe_from_structure(text, "hbn.cif", cell="as_given", vacuum=10.0, library=self.lib)
        self.assertIn("10.0 Å of vacuum", info["warnings"][0])
        r, info = S.recipe_from_structure(text, "hbn.cif", scale=1.01, library=self.lib)
        self.assertAlmostEqual(info["abc"][0], 2.504 * 1.01, places=4)
        from prayoga_dft.qe_library import PseudoLibrary
        only_b = PseudoLibrary([make_library(os.path.join(self.tmp.name, "only_b"), ["B.pbe-n-kjpaw_psl.1.0.0.UPF"])])
        r, info = S.recipe_from_structure(text, "hbn.cif", library=only_b)
        self.assertEqual(info["missing_pseudos"], ["N"])
        self.assertIn("no pseudopotential for N", info["warnings"][0])
        self.assertTrue(any(i.code == "species.pseudo" for i in Q.check_recipe(r, pseudos=only_b) if i.level == "error"))

    def test_structure_meta_for_the_view(self):
        import skfitter.structure as skfitter_structure
        meta = S.structure_meta(Q.load_template("ceo2"))
        self.assertEqual([s["symbol"] for s in meta["sites"]], ["Ce", "O", "O"])
        self.assertEqual(meta["sites"][0]["Z"], 58)
        view = skfitter_structure.structure_view(meta)
        self.assertEqual((view["n_sites"], view["spacegroup"]["symbol"], view["dimensionality"]), (3, "Fm-3m", "3D"))


if __name__ == "__main__":
    unittest.main()
