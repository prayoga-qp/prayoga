# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The pseudopotential library (prayoga_dft.qe_library): indexing UPF files, sources with recommended cutoffs, the
choices per element (the 'starting values' table) and its use as `pseudos` in the recipe checks."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import _paths  # noqa: F401
from _qe_fixtures import make_library, upf_text, UPF

import prayoga_dft.qe as Q
from prayoga_dft.qe_library import PseudoLibrary, main


class Library(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = make_library(os.path.join(self.tmp.name, "pseudo"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_index(self):
        lib = PseudoLibrary([self.dir])
        self.assertEqual(len(lib), len(UPF))
        info = lib.get("C.rel-pbe-n-kjpaw_psl.1.0.0.UPF")
        self.assertEqual((info["element"], info["relativistic"], info["z_valence"]), ("C", "full", 4.0))
        self.assertEqual(lib("C.pbe-nc-nowfc.UPF")["wavefunctions"], [])
        self.assertTrue(any("no atomic wavefunctions" in w for w in lib.warnings))
        self.assertEqual(lib.elements(), ["B", "C", "Ce", "N", "O"])
        self.assertIn("B.pbe-n-kjpaw_psl.1.0.0.UPF", lib)

    def test_cache_and_clash(self):
        cache = os.path.join(self.tmp.name, "index.json")
        PseudoLibrary([self.dir], cache=cache)
        with open(cache) as fh:
            self.assertEqual(len(json.load(fh)["files"]), len(UPF))
        lib = PseudoLibrary([self.dir], cache=cache)                         # read from the cache
        self.assertEqual(len(lib), len(UPF))
        other = os.path.join(self.tmp.name, "other")                         # same name, other contents
        os.makedirs(other)
        with open(os.path.join(other, "B.pbe-n-kjpaw_psl.1.0.0.UPF"), "w") as fh:
            fh.write(upf_text("B", "NC", "scalar", 3.0, 50.0, 200.0, [("2S", 0)]))
        with open(os.path.join(other, "bad name.UPF"), "w") as fh:
            fh.write(upf_text("B", "NC", "scalar", 3.0, 50.0, 200.0, [("2S", 0)]))
        lib = PseudoLibrary([self.dir, other])
        self.assertEqual(lib.get("B.pbe-n-kjpaw_psl.1.0.0.UPF")["pseudo_type"], "PAW")
        self.assertTrue(any("two different files" in w for w in lib.warnings))
        self.assertTrue(any("bad name.UPF" in w for w in lib.warnings))

    def test_options_and_sources(self):
        os.makedirs(os.path.join(self.dir, "sources"))
        with open(os.path.join(self.dir, "sources", "SSSP_test.json"), "w") as fh:  # SSSP format
            json.dump({"C": {"filename": "C.pbe-n-kjpaw_psl.1.0.0.UPF", "cutoff_wfc": 45, "cutoff_rho": 360}}, fh)
        lib = PseudoLibrary([self.dir])
        opts = lib.options("C")
        self.assertEqual(opts[0].file, "C.pbe-n-kjpaw_psl.1.0.0.UPF")      # named by a source, scalar
        self.assertTrue(opts[0].recommended)
        self.assertEqual((opts[0].ecutwfc, opts[0].ecutrho, opts[0].source), (45, 360, "SSSP_test"))
        self.assertEqual(opts[-1].file, "C.pbe-nc-nowfc.UPF")               # no projections: last
        self.assertIn("no atomic wavefunctions: no projections", opts[-1].notes)
        soc = lib.options("C", spin="soc")
        self.assertEqual(soc[0].file, "C.rel-pbe-n-kjpaw_psl.1.0.0.UPF")
        ce = lib.options("Ce")
        self.assertEqual(ce[0].file, "Ce.paw.pbe.z_12.atompaw.wentzcovitch.v1.0.legacy.upf")
        self.assertIn("no f wavefunction", ce[1].notes)
        self.assertEqual(lib.cutoffs_for(["C.pbe-n-kjpaw_psl.1.0.0.UPF", "B.pbe-n-kjpaw_psl.1.0.0.UPF"]),
                         (45, 360))
        self.assertEqual(lib.cutoffs_for(["B.pbe-n-kjpaw_psl.1.0.0.UPF"]), (35.0, 280.0))   # 8 x for PAW
        # a header's cutoff converted from Hartree (46.649...): whole Rydbergs, ecutrho from the rounded ecutwfc, so
        # the check's "ecutrho is usually 8-12 x ecutwfc" holds (373.2 rounded alone would be 374 < 8 x 47)
        lib.files[ce[0].file].update(wfc_cutoff=46.64946111663, rho_cutoff=0)
        self.assertEqual(lib.cutoffs_for([ce[0].file]), (47.0, 376.0))
        self.assertEqual(set(lib.suggest(["B", "N", "Zn"])), {"B", "N", "Zn"})
        self.assertIsNone(lib.suggest(["Zn"])["Zn"])

    def test_library_as_pseudos(self):
        lib = PseudoLibrary([self.dir])
        for case in ("graphene_soc", "hbn", "graphene_hbn", "ce", "ceo2"):
            with self.subTest(case=case):
                issues = Q.check_recipe(Q.load_template(case), pseudos=lib)
                self.assertEqual([i for i in issues if i.level != "note"], [])
        r = Q.load_template("hbn")
        r["species"]["B"]["pseudo"] = "C.pbe-nc-nowfc.UPF"
        codes = {i.code for i in Q.check_recipe(r, pseudos=lib)}
        self.assertTrue({"pseudo.element", "pseudo.no_wavefunctions"} <= codes)

    def test_collect_pseudos_fills_a_library(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "collect_pseudos", os.path.join(_paths.ROOT, "tools", "qe_pseudo", "collect_pseudos.py"))
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        lib = os.path.join(self.tmp.name, "library")
        partial = os.path.join(self.tmp.name, "partial")
        make_library(partial, names={"B.pbe-n-kjpaw_psl.1.0.0.UPF", "N.pbe-n-kjpaw_psl.1.0.0.UPF", "C.pbe-nc-nowfc.UPF"})
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(tool.main(["--to", lib, "--from", partial]), 1)       # Ce, O, C still missing
        self.assertEqual(sorted(os.listdir(lib)), ["B.pbe-n-kjpaw_psl.1.0.0.UPF", "N.pbe-n-kjpaw_psl.1.0.0.UPF"])
        self.assertIn("SSSP", buf.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(tool.main(["--to", lib, "--from", self.dir]), 0)      # all six of the recipes
            tool.main(["--to", lib, "--from", partial, "--all"])                  # + the rest of a collection
        self.assertIn("C.pbe-nc-nowfc.UPF", os.listdir(lib))
        lib_obj = PseudoLibrary([lib])
        for case in ("graphene_soc", "hbn", "graphene_hbn", "ce", "ceo2", "graphene_quick"):
            self.assertFalse([i for i in Q.check_recipe(Q.load_template(case), pseudos=lib_obj) if i.level == "error"])

    def test_command_line(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main([self.dir, "--elements", "C", "Ce", "--json", os.path.join(self.tmp.name, "i.json")]), 0)
        text = buf.getvalue()
        self.assertIn("C.rel-pbe-n-kjpaw_psl.1.0.0.UPF", text)
        self.assertIn("no f wavefunction", text)
        self.assertNotIn("B.pbe", text.split("warnings:")[0])


if __name__ == "__main__":
    unittest.main()
