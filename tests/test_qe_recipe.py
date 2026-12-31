# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Quantum ESPRESSO recipes (prayoga_dft.qe): the ready-made recipes give the same pw.x / projwfc.x inputs as the scripts
in tools/qe_2d and tools/qe_f_material (tests/data/qe_recipes/script_inputs, written by the scripts) and as the bands
inputs of the illustrative projects; the lattice matches pw.x's own cell (qe_bands.xml); bad recipes are rejected
with the right error; pw.x inputs import back into recipes. No Quantum ESPRESSO needed."""
import copy
import os
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

import _paths
import numpy as np

import prayoga_dft.qe as Q
from prayoga_branding.formats import same_format

SCRIPT_INPUTS = os.path.join(_paths.ROOT, "tests", "data", "qe_recipes", "script_inputs")
EXAMPLES = os.path.join(_paths.ROOT, "examples", "skfitter")
CASES = {"graphene_soc": "graphene-soc", "hbn": "hbn-valley", "graphene_hbn": "graphene-on-hbn", "ce": "cerium-f",
         "ceo2": "ceria-f"}

# what read_upf_info reports for the pseudopotentials of the recipes (z_valence etc. as in the files)
LIBRARY = {
    "C.rel-pbe-n-kjpaw_psl.1.0.0.UPF": {"element": "C", "pseudo_type": "PAW", "relativistic": "full", "has_so": True,
                                        "functional": "PBE", "z_valence": 4.0, "wfc_cutoff": 40.0, "rho_cutoff": 326.0,
                                        "wavefunctions": [{"label": "2S", "l": 0}, {"label": "2P", "l": 1}]},
    "C.pbe-n-kjpaw_psl.1.0.0.UPF": {"element": "C", "pseudo_type": "PAW", "relativistic": "scalar", "has_so": False,
                                    "functional": "PBE", "z_valence": 4.0, "wfc_cutoff": 40.0, "rho_cutoff": 326.0,
                                    "wavefunctions": [{"label": "2S", "l": 0}, {"label": "2P", "l": 1}]},
    "B.pbe-n-kjpaw_psl.1.0.0.UPF": {"element": "B", "pseudo_type": "PAW", "relativistic": "scalar", "has_so": False,
                                    "functional": "PBE", "z_valence": 3.0, "wfc_cutoff": 35.0, "rho_cutoff": 200.0,
                                    "wavefunctions": [{"label": "2S", "l": 0}, {"label": "2P", "l": 1}]},
    "N.pbe-n-kjpaw_psl.1.0.0.UPF": {"element": "N", "pseudo_type": "PAW", "relativistic": "scalar", "has_so": False,
                                    "functional": "PBE", "z_valence": 5.0, "wfc_cutoff": 40.0, "rho_cutoff": 320.0,
                                    "wavefunctions": [{"label": "2S", "l": 0}, {"label": "2P", "l": 1}]},
    "Ce.paw.pbe.z_12.atompaw.wentzcovitch.v1.0.legacy.upf": {
        "element": "Ce", "pseudo_type": "PAW", "relativistic": "scalar", "has_so": False, "functional": "PBE",
        "z_valence": 12.0, "wfc_cutoff": 0.0, "rho_cutoff": 0.0,
        "wavefunctions": [{"label": "6S", "l": 0}, {"label": "5D", "l": 2}, {"label": "4F", "l": 3}]},
    "O.paw.pbe.z_6.ld1.psl.v0.1.upf": {"element": "O", "pseudo_type": "PAW", "relativistic": "scalar", "has_so": False,
                                       "functional": "PBE", "z_valence": 6.0, "wfc_cutoff": 0.0, "rho_cutoff": 0.0,
                                       "wavefunctions": [{"label": "2S", "l": 0}, {"label": "2P", "l": 1}]},
}


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def canonical(text, ignore=("pseudo_dir",)):
    """A pw.x / projwfc.x input in a form that compares equal when pw.x would read the same thing: namelist values
    (numbers as floats), card options and card lines as tokens (numbers as floats, the '! label' kept)."""
    p = Q.parse_pw_input(text)
    nls = {}
    for name, entries in p["namelists"].items():
        nls[name] = {k: (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
                     for k, v in entries.items() if k not in ignore}
    cards = {}
    for name, card in p["cards"].items():
        rows = []
        for ln in card["lines"]:
            body = Q._strip_comment(ln).split()
            row = []
            for t in body:
                try:
                    row.append(round(float(t.replace("d", "e").replace("D", "e")), 9))
                except ValueError:
                    row.append(t)
            label = ln[len(Q._strip_comment(ln)):].lstrip("!# ").strip()
            rows.append((tuple(row), label))
        cards[name] = (card["option"], tuple(rows))
    return nls, cards


class TemplatesMatchScripts(unittest.TestCase):
    def test_templates_listed(self):
        ids = {t["id"] for t in Q.list_templates()}
        self.assertEqual(ids, set(CASES) | {"graphene_quick"})

    def test_templates_have_no_errors_or_warnings(self):
        for case in list(CASES) + ["graphene_quick"]:
            with self.subTest(case=case):
                issues = Q.check_recipe(Q.load_template(case), pseudos=LIBRARY)
                bad = [(i.level, i.code, i.message) for i in issues if i.level != "note"]
                self.assertEqual(bad, [])

    def test_inputs_equal_the_scripts(self):
        for case in CASES:
            files = Q.render_inputs(Q.load_template(case), prefix=case, outdir="./tmp", pseudo_dir="PSEUDO_DIR",
                                    pseudos=LIBRARY)
            for name in Q.INPUT_FILES:
                with self.subTest(case=case, file=name):
                    ref = read(os.path.join(SCRIPT_INPUTS, case, name))
                    self.assertEqual(canonical(files[name], ignore=()), canonical(ref, ignore=()))

    def test_bands_input_equals_the_illustrative_project(self):
        """The bands input the user's run actually used (examples/skfitter/<id>/qe_bands.in)."""
        for case, folder in CASES.items():
            path = os.path.join(EXAMPLES, folder, "qe_bands.in")
            if not os.path.isfile(path):
                continue
            with self.subTest(case=case):
                files = Q.render_inputs(Q.load_template(case), prefix=case, outdir="./tmp", pseudo_dir="x")
                self.assertEqual(canonical(files["qe_bands.in"]), canonical(read(path)))

    def test_rendered_inputs_are_stable_text(self):
        """Fixed layout: server-set keys first, Fortran reals, the k-path with labels."""
        f = Q.render_inputs(Q.load_template("graphene_soc"), prefix="job1", outdir="./tmp", pseudo_dir="/srv/pseudo",
                            max_seconds=3500)
        b = f["qe_bands.in"]
        self.assertIn("  calculation = 'bands'\n  prefix = 'job1'\n  outdir = './tmp'\n  pseudo_dir = '/srv/pseudo'", b)
        self.assertIn("  max_seconds = 3500.0", b)
        self.assertIn("  conv_thr = 1.0d-13", b)
        self.assertIn("  noncolin = .true.\n  lspinorb = .true.", b)
        self.assertIn("K_POINTS crystal_b\n4\n  0.000000000000 0.000000000000 0.000000000000 40 ! G", b)
        self.assertIn("filproj = 'qe_proj'", f["projwfc.in"])


class Geometry(unittest.TestCase):
    def xml_cell(self, folder):
        root = ET.parse(os.path.join(EXAMPLES, folder, "qe_bands.xml")).getroot()
        s = root.find("output/atomic_structure")
        cell = np.array([[float(x) for x in s.find(f"cell/{a}").text.split()] for a in ("a1", "a2", "a3")])
        pos = np.array([[float(x) for x in at.text.split()] for at in s.find("atomic_positions")])
        return cell * Q.BOHR_ANGSTROM, pos * Q.BOHR_ANGSTROM

    def test_cells_match_pw(self):
        for case, folder in (("ce", "cerium-f"), ("ceo2", "ceria-f"), ("graphene_soc", "graphene-soc"),
                             ("graphene_hbn", "graphene-on-hbn"), ("hbn", "hbn-valley")):
            if not os.path.isfile(os.path.join(EXAMPLES, folder, "qe_bands.xml")):
                continue
            with self.subTest(case=case):
                norm, _ = Q.normalize(Q.load_template(case))
                cell, pos = self.xml_cell(folder)
                np.testing.assert_allclose(Q.cell_vectors(norm["structure"]["lattice"]), cell, atol=1e-6)
                np.testing.assert_allclose(Q.cartesian_positions(norm), pos, atol=1e-6)

    def test_lattices_have_the_right_volume(self):
        a, b, c = 4.0, 5.0, 6.0
        cases = {1: a ** 3, 2: a ** 3 / 4, 3: a ** 3 / 2, -3: a ** 3 / 2, 6: a * a * c, 7: a * a * c / 2,
                 8: a * b * c, 9: a * b * c / 2, -9: a * b * c / 2, 91: a * b * c / 2, 10: a * b * c / 4,
                 11: a * b * c / 2, 4: a * a * c * np.sqrt(3) / 2}
        for ib, vol in cases.items():
            with self.subTest(ibrav=ib):
                lat = {"ibrav": ib, "style": "abc", "abc": {"a": a, "b": b, "c": c}}
                self.assertAlmostEqual(abs(np.linalg.det(Q.cell_vectors(lat))), vol, places=6)
        # monoclinic / triclinic: volume a b c sqrt(1 + 2 ca cb cg - ca^2 - cb^2 - cg^2)
        ca, cb, cg = 0.1, -0.2, 0.3
        tri = {"ibrav": 14, "style": "abc", "abc": {"a": a, "b": b, "c": c, "cosbc": ca, "cosac": cb, "cosab": cg}}
        v = a * b * c * np.sqrt(1 + 2 * ca * cb * cg - ca * ca - cb * cb - cg * cg)
        self.assertAlmostEqual(abs(np.linalg.det(Q.cell_vectors(tri))), v, places=6)
        cell = Q.cell_vectors(tri)
        self.assertAlmostEqual(cell[0] @ cell[1] / a / b, cg, places=9)
        self.assertAlmostEqual(cell[0] @ cell[2] / a / c, cb, places=9)
        self.assertAlmostEqual(cell[1] @ cell[2] / b / c, ca, places=9)
        for ib in (5, -5):
            trig = Q.cell_vectors({"ibrav": ib, "style": "abc", "abc": {"a": a, "cosab": 0.4}})
            for i, j in ((0, 1), (0, 2), (1, 2)):
                self.assertAlmostEqual(trig[i] @ trig[j] / a / a, 0.4, places=9)

    def test_auto_kmesh_and_vacuum(self):
        r = Q.load_template("graphene_soc")
        del r["scf"]["kmesh"]
        issues = Q.check_recipe(r, pseudos=LIBRARY)
        note = [i for i in issues if i.code == "scf.kmesh_auto"]
        self.assertTrue(note and "x 1 from" in note[0].message)
        scf = Q.render_inputs(r, pseudos=LIBRARY)["scf.in"]
        self.assertIn("K_POINTS automatic\n  15 15 1 0 0 0", scf)          # |b| = 2.94 / 0.2 -> 15


class Rejects(unittest.TestCase):
    def codes(self, recipe, level="error", pseudos=LIBRARY, limits=None):
        return {i.code for i in Q.check_recipe(recipe, pseudos=pseudos, limits=limits) if i.level == level}

    def base(self, case="hbn"):
        return Q.load_template(case)

    def test_unsafe_pseudo_names(self):
        for name in ("../../etc/passwd.UPF", "/srv/x.UPF", "a b.UPF", "C.pbe.txt", "C\\x.UPF"):
            with self.subTest(name=name):
                r = self.base()
                r["species"]["B"]["pseudo"] = name
                self.assertIn("species.pseudo", self.codes(r))

    def test_server_keys_cannot_be_set(self):
        for nl, key in (("control", "outdir"), ("control", "pseudo_dir"), ("control", "prefix"),
                        ("control", "calculation"), ("system", "nbnd"), ("system", "ibrav"), ("electrons", "conv_thr"),
                        ("control", "wfcdir")):
            with self.subTest(key=key):
                r = self.base()
                r["extra"] = {nl: {key: "/tmp"}}
                self.assertIn("extra.not_allowed", self.codes(r))
        r = self.base()
        r["extra"] = {"system": {"input_dft": "bad'value"}}
        self.assertIn("extra.value", self.codes(r))
        with self.assertRaises(ValueError):
            Q.render_inputs(self.base(), prefix="a'b")
        with self.assertRaises(ValueError):
            Q.render_inputs(self.base(), pseudo_dir="/x'\n/")

    def test_gate_and_blocking_potential(self):
        # a gated slab: the charged plate (gate, zgate) and its blocking potential, with the sawtooth field settings
        r = self.base()
        r["extra"] = {"control": {"tefield": True, "dipfield": True},
                      "system": {"gate": True, "zgate": 0.75, "block": True, "block_1": 0.7, "block_2": 0.8,
                                 "block_height": 0.1, "edir": 3, "emaxpos": 0.9, "eopreg": 0.05, "eamp": 0.0,
                                 "tot_charge": 0.05, "assume_isolated": "none"}}
        issues = Q.check_recipe(r, pseudos=LIBRARY)
        self.assertFalse([i for i in issues if i.code.startswith("extra.") and i.level != "note"], issues)
        self.assertNotIn("error", {i.level for i in issues})
        norm, _ = Q.normalize(r)
        self.assertEqual(norm["extra"]["system"]["block_height"], 0.1)
        scf = Q.render_inputs(r, pseudos=LIBRARY)["scf.in"]
        system = scf.split("&SYSTEM")[1].split("\n/")[0]
        for line in ("zgate = 0.75", "block = .true.", "block_1 = 0.7", "block_2 = 0.8", "block_height = 0.1"):
            self.assertIn(line, system)
        control = scf.split("&CONTROL")[1].split("\n/")[0]
        self.assertIn("tefield = .true.", control)
        self.assertIn("dipfield = .true.", control)
        # gate is a &CONTROL keyword of pw.x (7.5 stops on it in &SYSTEM: "bad line in namelist &system")
        self.assertIn("gate = .true.", control)
        self.assertNotIn("gate = .true.", system.replace("zgate", ""))
        self.assertIn("extra.moved", {i.code for i in issues})
        r["extra"]["control"]["gate"] = r["extra"]["system"].pop("gate")         # where pw.x reads it: the same input
        self.assertEqual(Q.render_inputs(r, pseudos=LIBRARY)["scf.in"], scf)

    def test_form_errors(self):
        cases = {
            "species.unused": lambda r: r["species"].update({"C": {"pseudo": "C.pbe-n-kjpaw_psl.1.0.0.UPF"}}),
            "atoms.species": lambda r: r["structure"]["atoms"].append(["Si", 0.5, 0.5, 0.5]),
            "lattice.missing_parameter": lambda r: r["structure"]["lattice"].pop("c"),
            "lattice.mixed": lambda r: r["structure"]["lattice"].update({"celldm": {1: 4.7}}),
            "lattice.ibrav": lambda r: r["structure"]["lattice"].update({"ibrav": 15}),
            "scf.kmesh": lambda r: r["scf"].update({"kmesh": [24, 0, 1]}),
            "path.points": lambda r: r["bands"]["path"].update({"points": [[0, 0, 0, 1, "G"]]}),
            "path.units": lambda r: r["bands"]["path"].update({"units": "crystal"}),
            "cutoff.ecutrho": lambda r: r["cutoffs"].update({"ecutrho": 200}),
            "spin": lambda r: r.update({"spin": "magnetic"}),
            "unknown_field": lambda r: r.update({"run": "bash evil.sh"}),
            "species.label": lambda r: r["species"].update({"b": r["species"].pop("B")}),
            "atoms.overlap": lambda r: r["structure"]["atoms"].__setitem__(1, ["N", 0.3333, 0.6667, 0.0]),
            "bands.too_few": lambda r: r["bands"].update({"nbnd": 4}),
            "hubbard.manifold": lambda r: r.update({"hubbard": {"u": {"Ce-4f": 4.0}}}),
            "occupations.fixed_spin": lambda r: r.update({"spin": "collinear"}),
            "extra.hybrid": lambda r: r.update({"extra": {"system": {"input_dft": "hse"}}}),
            "format.version": lambda r: r.update({"version": 2}),
        }
        for code, change in cases.items():
            with self.subTest(code=code):
                r = self.base()
                change(r)
                self.assertIn(code, self.codes(r))
                with self.assertRaises(Q.RecipeError) as ctx:
                    Q.render_inputs(r, pseudos=LIBRARY)
                self.assertIn(code, {i.code for i in ctx.exception.issues})

    def test_pseudo_errors(self):
        r = Q.load_template("graphene_soc")
        r["species"]["C"]["pseudo"] = "C.pbe-n-kjpaw_psl.1.0.0.UPF"          # scalar relativistic with SOC
        self.assertIn("pseudo.not_relativistic", self.codes(r))
        lib = copy.deepcopy(LIBRARY)                                         # mixed set: N fully relativistic, B not
        lib["N.pbe-n-kjpaw_psl.1.0.0.UPF"].update(relativistic="full", has_so=True)
        r = self.base()
        r["spin"] = "soc"
        self.assertNotIn("pseudo.not_relativistic", self.codes(r, pseudos=lib))
        self.assertIn("pseudo.scalar_in_soc", self.codes(r, level="warning", pseudos=lib))
        self.assertIn("pseudo.not_relativistic", self.codes(r))                 # all scalar: still an error
        r = self.base()
        r["species"]["B"]["pseudo"] = "N.pbe-n-kjpaw_psl.1.0.0.UPF"           # nitrogen file for boron
        self.assertIn("pseudo.element", self.codes(r))
        lib = copy.deepcopy(LIBRARY)
        lib["B.pbe-n-kjpaw_psl.1.0.0.UPF"]["wavefunctions"] = []             # projwfc.x cannot project
        self.assertIn("pseudo.no_wavefunctions", self.codes(self.base(), pseudos=lib))
        r = self.base()
        r["species"]["B"]["pseudo"] = "B.not-in-library.UPF"
        self.assertIn("pseudo.unknown", self.codes(r))
        self.assertEqual(self.codes(self.base(), pseudos={}), {"pseudo.library_empty"})   # one clear error
        lib = copy.deepcopy(LIBRARY)
        lib["Ce.paw.pbe.z_12.atompaw.wentzcovitch.v1.0.legacy.upf"]["wavefunctions"] = [{"label": "5D", "l": 2}]
        self.assertIn("pseudo.no_f", self.codes(Q.load_template("ce"), "warning", pseudos=lib))
        lib = copy.deepcopy(LIBRARY)
        lib["N.pbe-n-kjpaw_psl.1.0.0.UPF"]["functional"] = "SLA PW PZ NOGC"
        self.assertIn("pseudo.functionals", self.codes(self.base(), "warning", pseudos=lib))

    def test_warnings(self):
        r = self.base()
        r["scf"]["kmesh"] = [24, 24, 4]
        self.assertIn("kmesh.vacuum", self.codes(r, "warning"))
        r = Q.load_template("ce")
        r["scf"]["kmesh"] = [4, 4, 4]
        self.assertIn("kmesh.coarse", self.codes(r, "warning"))
        r = self.base()
        r["bands"]["path"]["points"][1][4] = ""
        self.assertIn("path.labels", self.codes(r, "warning"))
        r = self.base()
        r["cutoffs"] = {"ecutwfc": 30, "ecutrho": 120}
        self.assertTrue({"cutoff.below_suggested", "cutoff.ratio"} <= self.codes(r, "warning"))
        r = Q.load_template("ce")
        r["spin"] = "collinear"
        self.assertIn("spin.no_moment", self.codes(r, "warning"))

    def test_limits(self):
        lim = {"max_atoms": 1, "max_kpoints_scf": 100, "max_bands": 10, "max_ecutwfc": 40}
        codes = self.codes(self.base(), limits=lim)
        self.assertTrue({"limit.max_atoms", "limit.max_kpoints_scf", "limit.max_bands", "limit.max_ecutwfc"} <= codes)
        self.assertFalse(self.codes(self.base(), limits={"max_atoms": 2}) & {"limit.max_atoms"})


class Spin(unittest.TestCase):
    def test_collinear_magnet(self):
        r = Q.load_template("ce")
        r["spin"] = "collinear"
        r["species"]["Ce"]["starting_magnetization"] = 0.5
        r["hubbard"] = {"projector": "ortho-atomic", "u": {"Ce-4f": 4.5}}
        self.assertEqual(Q.expected_outputs(r), Q.SKFITTER_FILES + ("qe_projwfc_down",))
        scf = Q.render_inputs(r, pseudos=LIBRARY)["scf.in"]
        self.assertIn("  nspin = 2\n  starting_magnetization(1) = 0.5", scf)
        self.assertIn("HUBBARD {ortho-atomic}\n  U Ce-4f 4.5", scf)
        self.assertEqual(Q.expected_outputs(Q.load_template("graphene_soc")), Q.SKFITTER_FILES)

    def test_auto_nbnd(self):
        r = Q.load_template("graphene_soc")
        r["bands"]["nbnd"] = "auto"            # 8 spinor bands occupied; 2 C x (s + 3 p) x 2 spinor = 16 orbitals
        b = Q.render_inputs(r, pseudos=LIBRARY)["qe_bands.in"]
        self.assertIn("  nbnd = 20\n", b)
        with self.assertRaises(Q.RecipeError):                               # without the library: unknown
            Q.render_inputs(r)
        r = Q.load_template("ceo2")
        r["bands"]["nbnd"] = "auto"            # 12 occupied; orbitals Ce s+d+f 13, O s+p 4 x 2 = 21
        self.assertIn("  nbnd = 25\n", Q.render_inputs(r, pseudos=LIBRARY)["qe_bands.in"])
        lib = copy.deepcopy(LIBRARY)                  # wavefunctions unknown: 12 occupied + 4
        for v in lib.values():
            v["wavefunctions"] = [{"label": "", "l": -1}]
        self.assertIn("  nbnd = 16\n", Q.render_inputs(r, pseudos=lib)["qe_bands.in"])


class FilesAndImport(unittest.TestCase):
    def test_yaml_json_round_trip(self):
        for case in CASES:
            r = Q.load_template(case)
            for fmt in ("yaml", "json"):
                with self.subTest(case=case, fmt=fmt):
                    again = Q.load_recipe(Q.dump_recipe(r, fmt), fmt)
                    self.assertEqual(Q.render_inputs(again, pseudos=LIBRARY), Q.render_inputs(r, pseudos=LIBRARY))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.json")
            with open(path, "w") as fh:
                fh.write(Q.dump_recipe(Q.load_template("hbn"), "json"))
            self.assertEqual(Q.load_recipe(path)["name"], "Monolayer hBN")
        with self.assertRaises(ValueError):
            Q.load_recipe("[1, 2, 3]")

    def test_numbers_as_text(self):
        r = Q.load_template("hbn")
        r["bands"]["conv_thr"] = "1d-13"
        r["electrons"]["conv_thr"] = "1e-10"
        self.assertEqual(Q.render_inputs(r), Q.render_inputs(Q.load_template("hbn")))

    def test_import_the_scripts_inputs(self):
        """scf.in + qe_bands.in written by the scripts -> recipe -> the same inputs again."""
        for case in CASES:
            with self.subTest(case=case):
                scf = read(os.path.join(SCRIPT_INPUTS, case, "scf.in"))
                bands = read(os.path.join(SCRIPT_INPUTS, case, "qe_bands.in"))
                rec, issues = Q.recipe_from_pw_inputs(scf, bands)
                self.assertEqual([i for i in issues if i.level != "note"], [])
                files = Q.render_inputs(rec, prefix=case, outdir="./tmp", pseudo_dir="PSEUDO_DIR", pseudos=LIBRARY)
                for name in ("scf.in", "qe_bands.in"):
                    self.assertEqual(canonical(files[name]), canonical(read(os.path.join(SCRIPT_INPUTS, case, name))))

    def test_import_reports_what_it_leaves_out(self):
        scf = read(os.path.join(SCRIPT_INPUTS, "hbn", "scf.in"))
        scf = scf.replace("&CONTROL", "&CONTROL\n  tstress = .true.\n  wfcdir = '/tmp/x'").replace(
            "&SYSTEM", "&SYSTEM\n  lda_plus_u = .true.\n  ecfixed = 10.0")
        rec, issues = Q.recipe_from_pw_inputs(scf)
        codes = {(i.code, i.where) for i in issues}
        self.assertIn(("import.ignored", "system.ecfixed"), codes)
        self.assertIn(("import.hubbard_old", "system.lda_plus_u"), codes)
        self.assertIn(("import.path", "bands.path"), codes)
        self.assertEqual(rec["extra"], {"control": {"tstress": True}})
        self.assertNotIn("wfcdir", str(rec))

    def test_parse_pw_input(self):
        text = ("&control\n calculation='scf', prefix = 'a!b' ! comment\n/\n&SYSTEM\n ibrav=2, celldm(1)=10.2d0,"
                " nat=1, ntyp=1, lspinorb=.TRUE.\n starting_magnetization( 1 ) = 0.5 /\nATOMIC_SPECIES\n"
                " Si 28.086 Si.UPF\nATOMIC_POSITIONS {crystal}\n Si 0 0 0\nK_POINTS {crystal_b}\n2\n 0 0 0 10 ! G\n"
                " 0.5 0 0 1 # X\n")
        p = Q.parse_pw_input(text)
        self.assertEqual(p["namelists"]["CONTROL"], {"calculation": "scf", "prefix": "a!b"})
        s = p["namelists"]["SYSTEM"]
        self.assertEqual((s["celldm(1)"], s["lspinorb"], s["starting_magnetization(1)"]), (10.2, True, 0.5))
        self.assertEqual(p["cards"]["ATOMIC_POSITIONS"]["option"], "crystal")
        self.assertEqual(p["cards"]["K_POINTS"]["lines"], ["2", "0 0 0 10 ! G", "0.5 0 0 1 # X"])

    @unittest.skipUnless(_paths.HAS_SCIENCE, "needs skfitter.py (pymatgen, WannierBerri)")
    def test_skfitter_reads_the_k_path(self):
        import skfitter.core as sk
        with tempfile.TemporaryDirectory() as d:
            for case in CASES:
                path = os.path.join(d, case + ".in")
                with open(path, "w") as fh:
                    fh.write(Q.render_inputs(Q.load_template(case))["qe_bands.in"])
                kp = sk.read_qe_kpath(path)
                norm, _ = Q.normalize(Q.load_template(case))
                pts = norm["bands"]["path"]["points"]
                self.assertTrue(kp["band_path"])
                self.assertEqual(kp["labels"], [sk.normalise_kpoint_label(p["label"]) for p in pts])
                np.testing.assert_allclose(kp["nodes"], [p["k"] for p in pts])


class UpfInfo(unittest.TestCase):
    V2 = ('<UPF version="2.0.1">\n<PP_INFO>...</PP_INFO>\n<PP_HEADER generated="ld1.x" author="ADC"\n'
          ' element="Pt" pseudo_type="PAW" relativistic="full" is_ultrasoft="T" is_paw="T"\n'
          ' core_correction="T" functional="SLA  PW   PBX  PBC" z_valence="1.000000000000000E+001"\n'
          ' wfc_cutoff="4.5E+001" rho_cutoff="2.25E+002" l_max="2" mesh_size="1000" number_of_wfc="4"\n'
          ' has_so="T"/>\n<PP_PSWFC>\n<PP_CHI.1 type="real" size="1000" label="6S" l="0" occupation="1.0"/>\n'
          '<PP_CHI.2 type="real" size="1000" label="5D" l="2" occupation="9.0">\n</PP_CHI.2>\n</PP_PSWFC>\n</UPF>\n')
    V1 = ("<PP_INFO>\n</PP_INFO>\n<PP_HEADER>\n   0                   Version Number\n  Ce                   Element\n"
          "   US                  Ultrasoft pseudopotential\n    T                  Nonlinear Core Correction\n"
          " SLA  PW   PBX  PBC    PBE  Exchange-Correlation functional\n   12.00000000000      Z valence\n"
          "    0.00000000000      Total energy\n    30.0000000    240.0000000 Suggested cutoff for wfc and rho\n"
          "    3                  Max angular momentum component\n  1203                  Number of points in mesh\n"
          "    3    6             Number of Wavefunctions, Number of Projectors\n"
          " Wavefunctions         nl  l   occ\n                       6S  0  2.00\n                       5D  2  1.00\n"
          "                       4F  3  1.00\n</PP_HEADER>\n<PP_CHI>\n</PP_CHI>\n")

    def test_v2(self):
        i = Q.read_upf_info(self.V2)
        self.assertEqual((i["element"], i["pseudo_type"], i["relativistic"], i["has_so"], i["z_valence"]),
                         ("Pt", "PAW", "full", True, 10.0))
        self.assertEqual((i["wfc_cutoff"], i["rho_cutoff"]), (45.0, 225.0))
        self.assertEqual([w["l"] for w in i["wavefunctions"]], [0, 2])
        self.assertEqual(Q._functional_key(i["functional"]), "PBE")

    def test_v1(self):
        i = Q.read_upf_info(self.V1)
        self.assertEqual((i["element"], i["pseudo_type"], i["relativistic"], i["z_valence"]), ("Ce", "US", "scalar", 12.0))
        self.assertEqual((i["wfc_cutoff"], i["rho_cutoff"]), (30.0, 240.0))
        self.assertEqual([w["label"] for w in i["wavefunctions"]], ["6S", "5D", "4F"])


class Estimate(unittest.TestCase):
    def test_sizes(self):
        g = Q.estimate_size(Q.load_template("graphene_soc"), LIBRARY)
        self.assertEqual((g["kpoints_scf"], g["kpoints_bands"], g["bands"], g["spinor"]), (576, 113, 24, 2))
        self.assertGreater(g["plane_waves"], 1000)
        ce = Q.estimate_size(Q.load_template("ce"), LIBRARY)
        ceo2 = Q.estimate_size(Q.load_template("ceo2"), LIBRARY)
        self.assertAlmostEqual(ce["volume_A3"], (9.753 * Q.BOHR_ANGSTROM) ** 3 / 4, places=6)
        self.assertGreater(ceo2["plane_waves"], ce["plane_waves"])
        for e in (g, ce, ceo2):
            self.assertGreater(e["work"], 0)
            self.assertGreater(e["memory_mb"], 50)

    def test_grids_and_kpoints_as_pw_counts_them(self):
        """pw.x's dense and smooth FFT grids and its SCF k-points after symmetry (qe_scf.out of the illustrative
        projects, made with the same settings as the ready-made recipes) are what the estimate says."""
        import re
        for case, folder in CASES.items():
            path = os.path.join(EXAMPLES, folder, "qe_scf.out")
            if not os.path.isfile(path):
                continue
            text = read(path)
            grid = lambda kind: [int(x) for x in re.search(
                kind + r" grid:.*FFT dimensions: \(\s*(\d+),\s*(\d+),\s*(\d+)\)", text).groups()]
            with self.subTest(case=case):
                est = Q.estimate_size(Q.load_template(case), LIBRARY)
                self.assertEqual(est["fft_grid"], grid("Dense "))
                self.assertEqual(est["fft_smooth"], grid("Smooth"))
                nk = int(re.search(r"number of k points=\s*(\d+)", text).group(1))
                self.assertEqual(est["kpoints_scf_irr"], nk)

    def test_symmetry_of_known_crystals(self):
        """Rotations kept by the crystal (pw.x's "Sym. Ops." without fractional-translation checks) and the k-points
        after symmetry for meshes checked against spglib."""
        h = np.array([[2.5, 0, 0], [-1.25, 2.5 * 3 ** 0.5 / 2, 0], [0, 0, 6.0]])
        fcc = np.array([[0, 2, 2], [2, 0, 2], [2, 2, 0.0]])
        self.assertEqual(len(Q.crystal_rotations(np.eye(3) * 3, [[0, 0, 0]], [0])), 48)
        self.assertEqual(len(Q.crystal_rotations(fcc, [[0, 0, 0], [.25, .25, .25]], [0, 1])), 24)     # zincblende
        self.assertEqual(len(Q.crystal_rotations(h, [[1 / 3, 2 / 3, .25], [2 / 3, 1 / 3, .75]], [0, 0])), 24)  # hcp
        cases = [  # (cell, fractional positions, species, mesh, shift, spin, spglib's count)
            (fcc, [[0, 0, 0], [.25, .25, .25]], ["Si", "Si"], [4, 4, 4], [1, 1, 1], "none", 10),
            (fcc, [[0, 0, 0], [.25, .25, .25]], ["Ga", "As"], [6, 6, 6], [0, 0, 0], "none", 16),
            (h, [[0, 0, 0], [0, 0, .5], [1 / 3, 2 / 3, .25], [2 / 3, 1 / 3, .75]], ["Mn1", "Mn2", "Te", "Te"],
             [9, 9, 9], [0, 0, 0], "none", None),
            (np.eye(3) * 3, [[0, 0, 0]], ["Fe"], [5, 5, 5], [0, 0, 0], "noncollinear", None)]
        try:
            import spglib
        except ImportError:
            spglib = None
        for cell, frac, species, mesh, shift, spin, want in cases:
            norm = {"structure": {"atoms": [{"species": sp} for sp in species]}, "scf": {"kshift": shift}, "spin": spin}
            with mock.patch.object(Q, "cartesian_positions", return_value=np.array(frac) @ cell):
                got = Q.irreducible_kpoints(norm, cell, mesh)
            if want is None and spglib is not None:
                types = [sorted(set(species)).index(sp) for sp in species]
                m, _ = spglib.get_ir_reciprocal_mesh(mesh, (cell, np.array(frac), types), is_shift=shift,
                                                     is_time_reversal=spin != "noncollinear")
                want = len(np.unique(m))
            if want is not None:
                with self.subTest(species=species, mesh=mesh):
                    self.assertEqual(got, want)

    def test_good_fft_sizes(self):
        self.assertEqual([Q.good_fft_size(n) for n in (1, 7, 31, 34, 241, 263)], [1, 8, 32, 36, 243, 270])

    def test_run_time_model(self):
        """The QE-5 pilot's real times (Quantum ESPRESSO 7.5, the Docker QE worker on a laptop; MPI processes, seconds):
        the model stays within a factor 1.5 of each, and more processes take less time."""
        measured = {("graphene_quick", 2): 12.7, ("hbn", 2): 75.5, ("hbn", 1): 117.6, ("hbn", 4): 63.4,
                    ("graphene_hbn", 2): 123.9, ("graphene_soc", 2): 260.0, ("ce", 2): 70.3, ("ceo2", 2): 106.2}
        for (case, nprocs), real in measured.items():
            with self.subTest(case=case, nprocs=nprocs):
                est = Q.estimate_size(Q.load_template(case), LIBRARY)
                model = Q.rough_seconds(est, nprocs)
                self.assertLess(max(real / model, model / real), 1.5, f"{case}: real {real} s, model {model:.0f} s")
                self.assertGreater(Q.rough_seconds(est, nprocs), Q.rough_seconds(est, 2 * nprocs))
                self.assertAlmostEqual(est["serial_seconds"], est["work"] * Q.TIME_PER_WORK_S, delta=0.1)
        self.assertIsNone(Q.rough_seconds({"work": None}, 2))


if __name__ == "__main__":
    unittest.main()


EXAMPLE_RECIPES = os.path.join(_paths.ROOT, "examples", "dft", "recipes")
DOJO_FR = {                       # PseudoDojo 0.4 PBE fully relativistic (norm-conserving), as the Mn3Ir recipes use
    "Mn.dojo04-pbe-fr.upf": {"element": "Mn", "pseudo_type": "NC", "relativistic": "full", "has_so": True,
                             "functional": "PBE", "z_valence": 15.0, "wfc_cutoff": 0.0, "rho_cutoff": 0.0,
                             "wavefunctions": [{"label": "3S", "l": 0}, {"label": "3P", "l": 1}, {"label": "3D", "l": 2},
                                               {"label": "4S", "l": 0}]},
    "Ir.dojo04-pbe-fr.upf": {"element": "Ir", "pseudo_type": "NC", "relativistic": "full", "has_so": True,
                             "functional": "PBE", "z_valence": 17.0, "wfc_cutoff": 0.0, "rho_cutoff": 0.0,
                             "wavefunctions": [{"label": "5S", "l": 0}, {"label": "5P", "l": 1}, {"label": "5D", "l": 2},
                                               {"label": "6S", "l": 0}]},
}


def example_recipe_files():
    out = []
    for d, _dirs, files in os.walk(EXAMPLE_RECIPES):
        out += [os.path.join(d, f) for f in sorted(files) if f.endswith((".json", ".yaml", ".yml"))]
    return sorted(out)


class ExampleRecipes(unittest.TestCase):
    """examples/dft/recipes/: recipes shipped as examples (no finished run) load, pass the checks and render."""

    def test_there_are_example_recipes(self):
        names = {os.path.basename(p) for p in example_recipe_files()}
        self.assertTrue({"mn3ir.json", "mn3ir_k6.json", "mn3ir_k8.json"} <= names, names)

    def test_they_pass_the_checks_and_render(self):
        for path in example_recipe_files():
            with self.subTest(recipe=os.path.relpath(path, _paths.ROOT)):
                rec = Q.load_recipe(path)
                self.assertTrue(same_format(rec.get("format"), Q.FORMAT), rec.get("format"))   # examples: either spelling
                issues = Q.check_recipe(rec, pseudos=DOJO_FR)
                self.assertEqual([(i.level, i.code, i.message) for i in issues if i.level == "error"], [])
                files = Q.render_inputs(rec, prefix="ex", outdir="./tmp", pseudo_dir="PSEUDO_DIR", pseudos=DOJO_FR)
                for name in Q.INPUT_FILES:
                    self.assertIn(name, files)

    def test_mn3ir_is_noncollinear_with_its_120_degree_order(self):
        for name in ("mn3ir.json", "mn3ir_k6.json", "mn3ir_k8.json"):
            with self.subTest(recipe=name):
                rec = Q.load_recipe(os.path.join(EXAMPLE_RECIPES, "mn3ir", name))
                scf = Q.parse_pw_input(Q.render_inputs(rec, prefix="mn3ir", outdir="./tmp", pseudo_dir="PSEUDO_DIR",
                                                       pseudos=DOJO_FR)["scf.in"])
                system = scf["namelists"]["SYSTEM"]
                self.assertIs(system.get("noncolin"), True)
                self.assertIs(system.get("lspinorb"), True)
                angles = {k: float(v) for k, v in system.items() if k.startswith(("angle1(", "angle2("))}
                self.assertEqual(len([k for k in angles if k.startswith("angle1(")]), 4)     # Ir + three Mn
                self.assertIn(144.7356, angles.values())
                self.assertIn(296.5651, angles.values())
                self.assertIn(153.4349, angles.values())
