# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The DFT module's results (G-4): the recipe's optional density of states (dos: the inputs, the size, the limits),
a run with it (stand-in pw.x / projwfc.x, tests/fake_qe.py), reading projwfc.x's DOS files (prayoga_dft.qe_results), the
band structure from pw.x's XML, comparing runs and the provenance record."""
import copy
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_results as QR
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"]}


def with_dos(recipe, **dos):
    r = copy.deepcopy(recipe)
    r["dos"] = dos
    return r


class DosRecipe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])

    def tearDown(self):
        self.tmp.cleanup()

    def test_inputs(self):
        r = with_dos(Q.load_template("hbn"))
        files = Q.render_inputs(r, pseudos=self.lib)
        self.assertEqual(set(files), set(Q.INPUT_FILES) | set(Q.DOS_INPUT_FILES))
        nscf = files["dos_nscf.in"]
        self.assertIn("calculation = 'nscf'", nscf)
        km = Q.dos_kmesh(Q.normalize(r)[0])
        self.assertEqual(km[2], 1)                                     # hBN: a layer, one k-point across the vacuum
        self.assertIn(f"K_POINTS automatic\n  {km[0]} {km[1]} 1 0 0 0", nscf)
        nb = Q.parse_pw_input(files["qe_bands.in"])["namelists"]["SYSTEM"]["nbnd"]
        self.assertEqual(Q.parse_pw_input(nscf)["namelists"]["SYSTEM"]["nbnd"], nb)   # the bands of the path
        proj = Q.parse_pw_input(files["dos_projwfc.in"])["namelists"]["PROJWFC"]
        self.assertEqual((proj["filpdos"], proj["filproj"], proj["degauss"], proj["ngauss"]), ("qe_dos", "qe_dosproj", 0.01, 0))
        self.assertNotIn("lsym", proj)                                  # symmetrised: the mesh is reduced by symmetry
        self.assertNotIn("dos_nscf.in", Q.render_inputs(Q.load_template("hbn"), pseudos=self.lib))
        # true / {} take the defaults; an explicit mesh and broadening are used as given
        self.assertEqual(Q.normalize(dict(Q.load_template("hbn"), dos=True))[0]["dos"]["kspacing"], 0.1)
        files = Q.render_inputs(with_dos(Q.load_template("hbn"), kmesh=[30, 30, 1], degauss=0.005, deltae=0.01),
                                pseudos=self.lib)
        self.assertIn("30 30 1 0 0 0", files["dos_nscf.in"])
        self.assertIn("degauss = 0.005", files["dos_projwfc.in"])

    def test_checks_limits_and_size(self):
        base = Q.load_template("hbn")
        issues = Q.check_recipe(with_dos(base, kmesh=[60, 60, 1]), pseudos=self.lib, limits={"max_kpoints_scf": 400})
        self.assertIn("limit.max_kpoints_scf", [i.code for i in issues if i.level == "error"])
        issues = Q.check_recipe(with_dos(base), pseudos=self.lib, limits={"max_kpoints_scf": 20000})
        self.assertFalse(Q.errors(issues))
        self.assertIn("dos.kmesh", [i.code for i in issues if i.level == "note"])
        coarse = Q.check_recipe(with_dos(base, kmesh=[2, 2, 1]), pseudos=self.lib)
        self.assertIn("dos.coarse", [i.code for i in coarse])
        wide = Q.check_recipe(with_dos(base, degauss=0.1), pseudos=self.lib)
        self.assertIn("dos.degauss", [i.code for i in wide])
        bad = Q.check_recipe(dict(base, dos={"kmesh": [1, 2], "smearing": 1}), pseudos=self.lib)
        self.assertEqual({"dos.kmesh", "dos.unknown_field"} & {i.code for i in bad}, {"dos.kmesh", "dos.unknown_field"})
        e0, e1 = Q.estimate_size(base, self.lib), Q.estimate_size(with_dos(base), self.lib)
        self.assertIsNone(e0["kpoints_dos"])
        self.assertGreater(e1["kpoints_dos"], e1["kpoints_dos_irr"])
        self.assertGreater(e1["work"], e0["work"])
        # the SCF mesh from the spacing is held to the limit too
        issues = Q.check_recipe(dict(base, scf={"kspacing": 0.01}), pseudos=self.lib, limits={"max_kpoints_scf": 400})
        self.assertIn("limit.max_kpoints_scf", [i.code for i in issues])


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class DosRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.work = os.path.join(self.tmp.name, "job")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hbn(self, recipe, mode="", **kw):
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.005")
        return R.run_recipe(recipe, self.work, self.lib, programs=PROGRAMS, env=env, launcher=[], poll_s=0.05,
                            prefix="hbn", **kw)

    def test_run_with_dos(self):
        steps = []
        res = self.run_hbn(with_dos(Q.load_template("hbn")), progress=lambda f, m: steps.append((f, m)))
        self.assertEqual(list(res.summary["steps"]), ["scf", "bands", "projwfc", "dos", "dos_projwfc"])
        self.assertIn(R.DOS_FILE, res.files)
        with open(res.files[R.DOS_FILE]) as fh:
            dos = json.load(fh)
        self.assertFalse(dos["spin"])
        self.assertEqual(len(dos["energies"]), 601)
        self.assertEqual([(p["element"], p["l"]) for p in dos["projected"]], [("B", "s"), ("B", "p"), ("N", "s"), ("N", "p")])
        self.assertAlmostEqual(dos["fermi_eV"], res.summary["fermi_energy_eV"])
        s = res.summary["dos"]
        self.assertEqual((s["points"], s["spin"], s["projections"][0]), (601, False, "B-s"))
        fr = [f for f, _ in steps]
        self.assertEqual(fr, sorted(fr))
        self.assertTrue(any("density of states" in m for _, m in steps))
        left = os.listdir(self.work)                                    # projwfc.x's DOS files are removed ...
        self.assertFalse([f for f in left if f.startswith(("qe_dos.pdos", "qe_dosproj."))], left)
        shutil.rmtree(self.work)
        res = self.run_hbn(with_dos(Q.load_template("hbn")), keep_pdos=True)    # ... or kept in qe_pdos/
        kept = os.listdir(os.path.join(res.workdir, R.PDOS_DIR))
        self.assertIn("qe_dos.pdos_tot", kept)
        res = self.run_hbn(Q.load_template("hbn"))                       # the same folder without DOS: none left
        self.assertNotIn(R.DOS_FILE, res.files)
        self.assertFalse(os.path.exists(os.path.join(self.work, R.DOS_FILE)))

    def test_no_dos_written(self):
        """projwfc.x writes no DOS: the run keeps the rest and succeeds with a warning (was a failed run until
        rc3, 24 Dec 2026; tests/test_qe_run.py, test_failed_dos_projections_keep_the_run)."""
        res = self.run_hbn(with_dos(Q.load_template("hbn")), mode="nodos")
        self.assertNotIn(R.DOS_FILE, res.files)
        self.assertTrue(any(w.startswith("density of states:") for w in res.summary["warnings"]))


class ReadPdos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, head, rows):
        with open(os.path.join(self.d, name), "w") as fh:
            fh.write(head + "\n" + "\n".join(" ".join(f"{x:.4E}" for x in r) for r in rows) + "\n")

    def test_spin_polarised_and_soc_names(self):
        E = [-1.0, 0.0, 1.0]
        self.write("qe_dos.pdos_tot", "# E (eV)  dosup(E)   dosdw(E)  pdosup(E)  pdosdw(E)",
                   [[e, 1, 2, 1, 2] for e in E])
        self.write("qe_dos.pdos_atm#1(Fe1)_wfc#2(d)", "# E (eV)  ldosup(E)  ldosdw(E)" + "  pdosup(E)  pdosdw(E)" * 5,
                   [[e, 0.5, 0.25] + [0.1, 0.05] * 5 for e in E])
        self.write("qe_dos.pdos_atm#2(Fe2)_wfc#2(d)", "# E (eV)  ldosup(E)  ldosdw(E)" + "  pdosup(E)  pdosdw(E)" * 5,
                   [[e, 0.25, 0.5] + [0.05, 0.1] * 5 for e in E])
        self.write("qe_dos.pdos_atm#3(O)_wfc#1(s)", "# E (eV)  ldosup(E)  ldosdw(E)  pdosup(E)  pdosdw(E)",
                   [[e, 0.1, 0.1, 0.1, 0.1] for e in E])
        d = QR.read_pdos(self.d, fermi_eV=0.5)
        self.assertTrue(d["spin"])
        self.assertEqual(d["total"], {"up": [1.0] * 3, "down": [2.0] * 3})
        fe = d["projected"][0]
        self.assertEqual((fe["element"], fe["species"], fe["l"], fe["up"], fe["down"]),
                         ("Fe", ["Fe1", "Fe2"], "d", [0.75] * 3, [0.75] * 3))
        self.assertEqual(d["projected"][1]["element"], "O")
        self.assertEqual(d["files"], 4)

    def test_soc(self):
        E = [-1.0, 0.0]
        self.write("qe_dos.pdos_tot", "# E (eV)  dos(E)    pdos(E)", [[e, 3, 3] for e in E])
        self.write("qe_dos.pdos_atm#1(Bi)_wfc#2(p_j0.5)", "# E (eV)  ldos(E)  pdos(E)  pdos(E)", [[e, 1, .5, .5] for e in E])
        self.write("qe_dos.pdos_atm#1(Bi)_wfc#3(p_j1.5)", "# E (eV)  ldos(E)" + "  pdos(E)" * 4, [[e, 2] + [.5] * 4 for e in E])
        d = QR.read_pdos(self.d)
        self.assertEqual(d["total"], {"dos": [3.0, 3.0]})
        self.assertEqual(d["projected"], [{"element": "Bi", "species": ["Bi"], "l": "p", "dos": [3.0, 3.0]}])

    def test_missing(self):
        with self.assertRaises(ValueError):
            QR.read_pdos(self.d)


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class BandsCompareProvenance(unittest.TestCase):
    def test_bands_xml(self):
        r = Q.load_template("hbn")
        b = QR.read_bands_xml(os.path.join(HBN, "qe_bands.xml"), r)
        self.assertEqual(len(b["x"]), 129)
        self.assertEqual(len(b["energies"][0]), 12)
        self.assertFalse(b["lsda"])
        self.assertEqual([t[1] for t in b["ticks"]], [("Γ" if p[4] == "G" else p[4]) for p in r["bands"]["path"]["points"]])
        self.assertEqual(b["x"], sorted(b["x"]))
        self.assertEqual(QR.read_bands_xml(os.path.join(HBN, "qe_bands.xml"))["ticks"], [])
        wrong = copy.deepcopy(r)
        wrong["bands"]["path"]["points"][0][3] = 5                  # a path that is not this run's: no ticks
        self.assertEqual(QR.read_bands_xml(os.path.join(HBN, "qe_bands.xml"), wrong)["ticks"], [])

    def test_compare_rows(self):
        a = Q.load_template("hbn")
        b = copy.deepcopy(a)
        b["cutoffs"]["ecutwfc"] = 80
        b["protocol"] = {"name": "precise", "library": "SSSP 1.3 PBE precision"}
        rows = QR.compare_rows([QR.digest(a, {"gap_eV": 4.6, "seconds": 70}), QR.digest(b, {"gap_eV": 4.7, "seconds": 300})])
        diff = {r["key"] for r in rows if r["differs"]}
        self.assertEqual(diff, {"cutoffs", "protocol", "library", "gap", "time"})
        gap = next(r for r in rows if r["key"] == "gap")
        self.assertEqual((gap["values"], gap["result"]), (["4.600 eV", "4.700 eV"], True))
        self.assertEqual(next(r for r in rows if r["key"] == "time")["values"], ["70 s", "5.0 min"])

    def test_provenance(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        r = Q.load_template("hbn")
        p = QR.provenance(r, lib, {"qe_version": "7.5", "nprocs": 2, "steps": {"scf": {"seconds": 3}}, "gap_eV": 4.6,
                                   "seconds": 9, "other": 1},
                          user={"id": 3, "name": "Fay"}, job={"id": "j1"}, files={"qe_bands.xml": "f1"})
        self.assertEqual(p["format"], QR.FORMAT)
        self.assertEqual(p["program"]["version"], "7.5")
        self.assertEqual([x["species"] for x in p["pseudopotentials"]], ["B", "N"])
        self.assertTrue(all(x["md5"] and len(x["md5"]) == 32 for x in p["pseudopotentials"]))
        self.assertEqual(p["result"], {"qe_version": "7.5", "nprocs": 2, "steps": {"scf": {"seconds": 3}}, "gap_eV": 4.6,
                                       "seconds": 9})
        self.assertIn("Quantum ESPRESSO", p["cite"][0])
        self.assertEqual(p["recipe"]["name"], Q.normalize(r)[0]["name"])
        json.dumps(p)


class Magnetisation(unittest.TestCase):
    """pw.x's magnetisation (G-6) and the gap at E_F of spin-polarised runs."""

    def test_magnetization(self):
        text = """
     total magnetization       =     2.20 Bohr mag/cell
     absolute magnetization    =     2.38 Bohr mag/cell
     Magnetic moment per site  (integrated on atomic sphere of radius R)
     atom   1 (R=0.198)  charge=  6.6047  magn=  2.0731

     total magnetization       =     0.01 Bohr mag/cell
     absolute magnetization    =     3.62 Bohr mag/cell

     Magnetic moment per site  (integrated on atomic sphere of radius R)
     atom   1 (R=0.198)  charge=  8.2047  magn=  1.6731
     atom   2 (R=0.198)  charge=  8.2047  magn= -1.6731
     atom:    3    charge:    6.6047    magn:    0.0000    constr:    0.0000

     End of self-consistent calculation
"""
        m = R.magnetization(text)
        self.assertEqual(m, {"total_magnetization": 0.01, "absolute_magnetization": 3.62,
                             "site_moments": [1.6731, -1.6731, 0.0]})
        nc = R.magnetization("     total magnetization       =     0.00     0.00     1.50 Bohr mag/cell\n")
        self.assertEqual((nc["total_magnetization"], nc["total_magnetization_vector"]), (1.5, [0.0, 0.0, 1.5]))
        self.assertEqual(R.magnetization("no spin here"), {})

    def test_fermi_gap(self):
        up = [[0, 1, 3], [0.5, 1.2, 4]]
        dn = [[0, 1.1, 3.5], [0.4, 1.3, 4.1]]
        g = R.fermi_gap(up + dn, 2.0, 2)
        self.assertEqual((g["gap_eV"], g["vbm_point"], g["cbm_point"], g["gap_direct"]), (1.7, 2, 1, False))
        self.assertTrue(R.fermi_gap([[0, 1, 3], [0.5, 2.2, 4]], 2.0, 2)["band_overlap"])     # a band crosses E_F


class PilotFixes(unittest.TestCase):
    """What the G-6 pilot found: a direct gap seen twice along a path, fully relativistic files listed per j, the
    SCF's wavefunctions in memory, a library's tested cutoffs, a failed Davidson diagonalisation, a killed run."""

    def test_direct_gap_on_a_path_through_gamma_twice(self):
        # k-points: Gamma, X, Gamma - the top of the valence band at the first Gamma, the bottom of the conduction
        # band at the second: the same point, so direct
        g = R.fermi_gap([[0.0, 5.0], [-1.0, 6.0], [-0.0005, 4.9]], 2.0, 3)
        self.assertEqual((g["vbm_point"], g["cbm_point"], g["gap_direct"]), (1, 3, True))
        g = R.fermi_gap([[0.0, 5.0], [-1.0, 4.0], [-0.5, 4.9]], 2.0, 3)
        self.assertFalse(g["gap_direct"])

    def test_fully_relativistic_orbitals_and_disk_io(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        r = Q.load_template("graphene_soc")
        norm, _ = Q.normalize(r)
        info = lib.get(norm["species"][0]["pseudo"])
        self.assertEqual(info["relativistic"], "full")
        self.assertEqual(Q.atomic_orbitals(norm, lib), 2 * 4 * 2)          # 2 C x (s + p) x 2 spinors
        dup = dict(info, wavefunctions=info["wavefunctions"] + [{"label": "2P", "l": 1}])   # p1/2 and p3/2
        self.assertEqual(Q.atomic_orbitals(norm, {norm["species"][0]["pseudo"]: dup}), 2 * 4 * 2)
        e = Q.estimate_size(r, lib)
        self.assertEqual(e["disk_io"], "low")
        self.assertNotIn("disk_io", Q.render_inputs(r, pseudos=lib)["scf.in"])
        big = copy.deepcopy(r)
        big["scf"] = {"kmesh": [60, 60, 1]}
        big["cutoffs"] = {"ecutwfc": 120, "ecutrho": 480}
        self.assertGreater(Q.estimate_size(big, lib)["scf_wavefunctions_mb"], Q.DISK_IO_MB)
        files = Q.render_inputs(big, pseudos=lib)
        self.assertIn("disk_io = 'medium'", files["scf.in"])
        self.assertNotIn("disk_io", files["qe_bands.in"])

    def test_library_cutoffs_beat_the_header(self):
        class Lib(dict):
            sources = {"SSSP": {"C": {"file": "C.pbe-n-kjpaw_psl.1.0.0.UPF", "ecutwfc": 30.0, "ecutrho": 240.0}}}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        r = Q.load_template("graphene_quick")
        r["cutoffs"] = {"ecutwfc": 32, "ecutrho": 256}                     # the header suggests 40 / 326
        codes = [i.code for i in Q.check_recipe(r, pseudos=lib)]
        self.assertIn("cutoff.below_suggested", codes)
        tested = Lib({k: lib.get(k) for k in lib.files})
        self.assertNotIn("cutoff.below_suggested", [i.code for i in Q.check_recipe(r, pseudos=tested)])
        Lib.sources = {"Dojo": {"C": {"file": "C.pbe-n-kjpaw_psl.1.0.0.UPF", "ecutwfc": 40.0, "ecutrho": 326.0,
                                      "hints": {"low": (31.0, 248.0), "normal": (40.0, 326.0)}}}}
        self.assertNotIn("cutoff.below_suggested", [i.code for i in Q.check_recipe(r, pseudos=tested)])   # 32 >= low
        r["cutoffs"] = {"ecutwfc": 28, "ecutrho": 224}
        self.assertIn("cutoff.below_suggested", [i.code for i in Q.check_recipe(r, pseudos=tested)])


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class DiagonalisationRetry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.work = os.path.join(self.tmp.name, "job")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hbn(self, mode):
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.002")
        return R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, env=env, launcher=[],
                            poll_s=0.05, prefix="hbn")

    def test_davidson_fails_then_cg(self):
        res = self.run_hbn("davidson")
        self.assertTrue(any("diagonalization = 'cg'" in w for w in res.summary["warnings"]))
        with open(os.path.join(self.work, "qe_bands.in")) as fh:
            self.assertIn("diagonalization = 'cg'", fh.read())

    def test_one_mpi_process_fails_and_the_others_wait(self):
        t0 = time.monotonic()
        res = R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, launcher=[], poll_s=0.05,
                           prefix="hbn", crash_grace_s=0.5,
                           env=dict(os.environ, FAKE_QE="hang", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.002"))
        self.assertLess(time.monotonic() - t0, 60)
        self.assertTrue(any("S matrix not positive definite" in w and "'cg'" in w for w in res.summary["warnings"]))

    def test_bands_not_converged_then_cg(self):
        res = self.run_hbn("notconv")
        self.assertTrue(any("too many bands are not converged" in w and "'cg'" in w for w in res.summary["warnings"]))

    def test_stalled(self):
        env = dict(os.environ, FAKE_QE="stall", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.002")
        res = R.run_recipe(Q.load_template("hbn"), self.work, self.lib, programs=PROGRAMS, launcher=[], poll_s=0.05,
                           prefix="hbn", stall_s=1.5, env=env)
        self.assertTrue(any("stopped making progress" in w for w in res.summary["warnings"]))

    def test_killed_says_memory(self):
        with self.assertRaises(R.QERunError) as cm:
            self.run_hbn("oom")
        self.assertIn("out of memory", cm.exception.reason)
        self.assertIn("more memory", cm.exception.hint)


if __name__ == "__main__":
    unittest.main()
