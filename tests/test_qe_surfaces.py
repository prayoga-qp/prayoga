# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The surface builder (prayoga_dft.qe_surfaces, D-4): terminations, slabs and their oriented bulk reference, adsorption
sites, adsorbates, references, the work function from pp.x's potential, surface and adsorption energies; the run's
pp.x step with a stand-in pp.x (tests/fake_qe.py)."""
import math
import os
import sys
import tempfile
import unittest

import _paths
import numpy as np
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_edit as E
import prayoga_dft.qe_run as R
import prayoga_dft.qe_structure as QS
import prayoga_dft.qe_surfaces as S
from prayoga_dft.qe_library import PseudoLibrary

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"],
            "pp.x": [sys.executable, FAKE, "pp"]}


def fcc(a, atoms):
    h = a / 2
    els = list(dict.fromkeys(e for e, _ in atoms))
    return (f"x\n1.0\n0 {h} {h}\n{h} 0 {h}\n{h} {h} 0\n{' '.join(els)}\n"
            + " ".join(str(sum(1 for e, _ in atoms if e == x)) for x in els) + "\nDirect\n"
            + "\n".join(p for _, p in atoms) + "\n")


def bulk(text):
    r, _ = QS.recipe_from_structure(text, "POSCAR", cell="primitive")
    r["species"] = {k: {"pseudo": f"{k}.UPF"} for k in r["species"]}
    return r


AL = bulk(fcc(4.0495, [("Al", "0 0 0")]))
PT = bulk(fcc(3.9242, [("Pt", "0 0 0")]))
SI = bulk(fcc(5.431, [("Si", "0 0 0"), ("Si", "0.25 0.25 0.25")]))
NACL = bulk(fcc(5.64, [("Na", "0 0 0"), ("Cl", "0.5 0.5 0.5")]))


def on_bulk_lattice(slab, ref) -> int:
    """How many slab atoms are not on a site of the bulk reference's lattice (0: the slab is cut from that bulk)."""
    nb = E._norm(ref)
    bc, bf = E._cell_and_frac(nb)
    ns = E._norm(slab)
    sc, sf = E._cell_and_frac(ns)
    scart, bcart, inv = sf @ sc, bf @ bc, np.linalg.inv(bc)
    sel = [Q.element_of(a["species"]) for a in ns["structure"]["atoms"]]
    bel = [Q.element_of(a["species"]) for a in nb["structure"]["atoms"]]
    best = None
    for j in [k for k, e in enumerate(bel) if e == sel[0]]:
        t = bcart[j] - scart[0]
        bad = 0
        for e, p in zip(sel, scart):
            bad += not any(np.allclose((p + t - q) @ inv, np.round((p + t - q) @ inv), atol=1e-4)
                           for e2, q in zip(bel, bcart) if e2 == e)
        best = bad if best is None else min(best, bad)
    return best


class Terminations(unittest.TestCase):
    def test_fcc_faces(self):
        o = S.surface_options(AL, [1, 1, 1], 6)
        self.assertEqual(o["miller_primitive"], [1, 1, 1])
        self.assertAlmostEqual(o["area_A2"], math.sqrt(3) / 4 * 4.0495 ** 2, places=3)    # (a/sqrt2)^2 sqrt3/2
        self.assertEqual(len(o["terminations"]), 1)
        t = o["terminations"][0]
        self.assertEqual((t["layers"], t["atoms"], t["symmetric"], t["top"]), (6, 6, True, "Al"))
        o = S.surface_options(AL, [1, 1, 0], 6)
        self.assertEqual((o["in_plane"]["a_A"], o["in_plane"]["b_A"], o["in_plane"]["gamma_deg"]),
                         (2.8634, 4.0495, 90.0))                       # the reduced rectangular cell
        self.assertEqual(o["terminations"][0]["layers"], 6)

    def test_two_terminations_and_polar(self):
        o = S.surface_options(SI, [1, 1, 1], 8)
        self.assertEqual(len(o["terminations"]), 2)                     # the shuffle and glide planes
        o = S.surface_options(NACL, [1, 1, 1], 4)
        t = o["terminations"][0]
        self.assertEqual((t["top"], t["bottom"], t["symmetric"], t["polar"]), ("Na", "Cl", False, True))
        t = S.surface_options(NACL, [1, 0, 0], 4)["terminations"][0]
        self.assertEqual((t["symmetric"], t["polar"]), (True, False))

    def test_refusals(self):
        for bad in ([0, 0, 0], [1, 1], [5, 0, 0], ["a", 0, 0]):
            with self.assertRaises(S.SurfaceError):
                S.surface_options(AL, bad)
        slab, _, _ = S.make_slab(AL, [1, 1, 1], layers=4)
        with self.assertRaises(S.SurfaceError):                       # a slab is not a bulk
            S.surface_options(slab, [1, 1, 1])
        with self.assertRaises(S.SurfaceError):
            S.make_slab(AL, [1, 1, 1], vacuum=3)
        with self.assertRaises(S.SurfaceError):
            S.make_slab(AL, [1, 1, 1], supercell=[[1, 0], [0, -1]])


class Slabs(unittest.TestCase):
    def test_pt111_2x2(self):
        rec, notes, info = S.make_slab(PT, [1, 1, 1], layers=4, supercell=[2, 2])
        self.assertEqual(Q.errors(Q.check_recipe(rec)), [])
        n, _ = Q.normalize(rec)
        cell = np.asarray(Q.cell_vectors(n["structure"]["lattice"]), float)
        self.assertEqual(len(n["structure"]["atoms"]), 16)
        self.assertAlmostEqual(abs(cell[2] @ np.cross(cell[0], cell[1])) / np.linalg.norm(np.cross(cell[0], cell[1])),
                               cell[2, 2], places=6)                    # c normal to the plane
        self.assertEqual(n["scf"]["kmesh"][2], 1)
        self.assertEqual(info["layers"], 4)
        self.assertEqual(info["fixed_layers"], [1, 2])
        self.assertEqual(n["relax"]["fixed"], list(range(1, 9)))         # the two bottom layers
        d = np.diff(info["layer_z_A"])
        self.assertTrue(np.allclose(d, 3.9242 / math.sqrt(3), atol=1e-3))    # the bulk's (111) spacing
        self.assertAlmostEqual(info["vacuum_A"], 20.0, places=3)
        # the dipole correction (one face relaxes): its region in the vacuum above the slab
        dip = info["dipole"]
        ex = n["extra"]
        self.assertTrue(ex["control"]["tefield"] and ex["control"]["dipfield"])
        self.assertEqual(ex["system"]["edir"], 3)
        self.assertGreater(dip["emaxpos"], info["slab_z"][1] + 1.0 / cell[2, 2])
        self.assertLessEqual(dip["emaxpos"] + dip["eopreg"], 1.0)
        self.assertTrue(any("dipole correction" in x for x in notes))
        self.assertEqual([p[4] for p in rec["bands"]["path"]["points"]], ["G", "M", "K", "G"])
        self.assertEqual(rec["surface"]["kind"], "slab")
        self.assertEqual(info["units"], 4)

    def test_symmetric_slab_without_relaxation_has_no_dipole(self):
        rec, _, info = S.make_slab(AL, [1, 0, 0], layers=5, relax=None)
        self.assertIsNone(info["dipole"])
        self.assertNotIn("relax", rec)
        self.assertNotIn("extra", rec)
        rec, _, info = S.make_slab(AL, [1, 0, 0], layers=5, fix="middle", fixed_layers=1)
        self.assertIsNone(info["dipole"])                              # both faces relax alike
        self.assertEqual(info["fixed_layers"], [3])

    def test_bulk_reference(self):
        for bulk_r, hkl, layers, sc, term in ((PT, [1, 1, 1], 4, [2, 2], 0), (AL, [1, 1, 0], 6, None, 0),
                                              (SI, [1, 1, 1], 8, None, 1), (NACL, [1, 1, 1], 4, None, 0),
                                              (SI, [1, 0, 0], 8, [2, 1], 0), (AL, [1, 0, 0], 5, [[1, 1], [-1, 1]], 0)):
            slab, _, info = S.make_slab(bulk_r, hkl, layers=layers, supercell=sc, termination=term)
            ref, notes, rinfo = S.make_bulk_reference(slab)
            self.assertEqual(Q.errors(Q.check_recipe(ref)), [], hkl)
            nb, nh = E._norm(ref), E._norm(bulk_r)
            vb = abs(np.linalg.det(E._cell_and_frac(nb)[0])) / len(nb["structure"]["atoms"])
            vh = abs(np.linalg.det(E._cell_and_frac(nh)[0])) / len(nh["structure"]["atoms"])
            self.assertAlmostEqual(vb, vh, places=4)                    # the bulk, not a strained cell
            self.assertEqual(on_bulk_lattice(slab, ref), 0, hkl)        # the slab is cut from it
            self.assertEqual(ref["scf"]["kmesh"][:2], slab["scf"]["kmesh"][:2])
            self.assertNotIn("extra", ref)
            self.assertEqual(rinfo["kind"], "bulk")
            self.assertEqual(len(slab["structure"]["atoms"]) % len(ref["structure"]["atoms"]), 0)


class Adsorbates(unittest.TestCase):
    def setUp(self):
        self.slab, _, self.info = S.make_slab(PT, [1, 1, 1], layers=4, supercell=[2, 2])

    def test_sites_of_fcc111(self):
        sites = S.adsorption_sites(self.slab)
        kinds = sorted(s["kind"] for s in sites["sites"])
        self.assertEqual(kinds, ["bridge", "fcc", "hcp", "ontop"])
        by = {s["kind"]: s for s in sites["sites"]}
        self.assertEqual(by["hcp"]["below_layer"], 2)
        self.assertEqual(by["fcc"]["below_layer"], 3)
        self.assertEqual(by["ontop"]["coordination"], 1)
        self.assertEqual(by["fcc"]["coordination"], 3)
        self.assertAlmostEqual(by["fcc"]["nearest_A"], 3.9242 / math.sqrt(2) / math.sqrt(3), places=3)
        self.assertEqual(sites["top_atoms"], 4)

    def test_o_and_co(self):
        ad, notes, ai = S.make_adsorbate(self.slab, [{"species": "O", "site": "fcc-1"}])
        n, _ = Q.normalize(ad)
        self.assertEqual(len(n["structure"]["atoms"]), 17)
        self.assertEqual(ai["coverage_ML"], 0.25)
        self.assertEqual(ai["kind"], "adsorbate")
        cell, frac = E._cell_and_frac(n)
        d = Q.image_distances(cell, frac[:16], frac[16])
        self.assertAlmostEqual(float(np.sort(d)[0]), S._cov_radius("O") + S._cov_radius("Pt"), places=2)
        self.assertEqual(int(np.sum(d < float(np.sort(d)[0]) + 0.01)), 3)            # a three-fold hollow
        self.assertEqual(n["relax"]["fixed"], list(range(1, 9)))
        self.assertTrue(n["extra"]["control"]["tefield"])
        co, _, ci = S.make_adsorbate(self.slab, [{"species": "CO", "site": "ontop-1", "height": 1.85}])
        nc, _ = Q.normalize(co)
        c_at, o_at = nc["structure"]["atoms"][-2:]
        self.assertEqual((c_at["species"], o_at["species"]), ("C", "O"))
        cc, fc = E._cell_and_frac(nc)
        self.assertAlmostEqual(float(np.linalg.norm((fc[-1] - fc[-2]) @ cc)), 1.143, places=3)
        self.assertGreater(fc[-1][2], fc[-2][2])                        # C down, O up
        clean, _, cl = S.clean_reference_for(co)
        self.assertEqual(clean["structure"]["atoms"], co["structure"]["atoms"][:16])
        self.assertEqual(clean["extra"], co["extra"])
        self.assertEqual(clean["scf"]["kmesh"], co["scf"]["kmesh"])
        self.assertEqual(sorted(clean["species"]), ["Pt"])
        with self.assertRaises(S.SurfaceError):
            S.make_adsorbate(self.slab, [{"species": "Xx", "site": "fcc-1"}])
        with self.assertRaises(S.SurfaceError):
            S.make_adsorbate(self.slab, [{"species": "O", "site": "nowhere"}])
        with self.assertRaises(S.SurfaceError):                         # two O on one site
            S.make_adsorbate(self.slab, [{"species": "O", "site": "fcc-1"}, {"species": "O", "site": "fcc-1"}])
        with self.assertRaises(S.SurfaceError):
            S.make_adsorbate(ad, [{"species": "O", "site": "hcp-1"}])  # on a clean slab only

    def test_molecules(self):
        co, _ = S.molecule_reference("CO")
        self.assertEqual(co["spin"], "none")
        self.assertEqual(Q.errors(Q.check_recipe(dict(co, species={"C": {"pseudo": "C.UPF"},
                                                                   "O": {"pseudo": "O.UPF"}}))), [])
        oh, notes = S.molecule_reference("OH")
        self.assertEqual(oh["spin"], "collinear")
        self.assertEqual(oh["extra"]["system"]["tot_magnetization"], 1.0)
        o2, notes = S.molecule_reference("O")                           # an element: 1/2 O2 (D-3's reference)
        self.assertIn("molecule", o2["name"])


class WorkFunction(unittest.TestCase):
    def cube(self, cell, v_ry, n12=3):
        b = S.BOHR_A
        n3 = len(v_ry)
        lines = ["c", "c", "    1 0 0 0"]
        for k, n in enumerate((n12, n12, n3)):
            vec = np.asarray(cell[k], float) / n / b
            lines.append(f"{n} {vec[0]} {vec[1]} {vec[2]}")
        lines.append("1 0 0 0 0")
        vals = []
        for _ in range(n12 * n12):
            vals.extend(f"{x:.8e}" for x in v_ry)
        lines += [" ".join(vals[i:i + 6]) for i in range(0, len(vals), 6)]
        return "\n".join(lines) + "\n"

    def test_planar_average_and_work_function(self):
        c = 30.0
        z = np.arange(300) * c / 300
        v = np.where((z > 12) & (z < 18), -10.0, 0.5)                   # eV; the slab between 12 and 18 Angstrom
        prof = S.potential_profile(self.cube(np.diag([3.0, 3.0, c]), v / S.RY_EV))
        self.assertAlmostEqual(prof["c_A"], c, places=6)
        self.assertTrue(np.allclose(prof["v_eV"], v, atol=1e-6))
        wf = S.work_function(prof, -4.0, [12.5 / c, 17.5 / c])
        self.assertAlmostEqual(wf["work_function_eV"], 4.5, places=6)
        self.assertAlmostEqual(wf["work_function_bottom_eV"], 4.5, places=6)
        self.assertEqual(wf["warnings"], [])
        # a dipole correction: two vacuum levels, the sawtooth at the top of the cell
        dip = {"emaxpos": 0.9, "eopreg": 0.05}
        v2 = np.where((z > 9) & (z < 15), -10.0, np.where(z >= 15, 0.8, 0.3))
        m = (z >= 0.9 * c) & (z <= 0.95 * c)
        v2[m] = 0.8 - 0.5 * (z[m] - 0.9 * c) / (0.05 * c)
        v2[z > 0.95 * c] = 0.3
        wf = S.work_function({"z_A": z, "v_eV": v2, "c_A": c}, -4.0, [9.5 / c, 14.5 / c], dip)
        self.assertAlmostEqual(wf["work_function_top_eV"], 4.8, places=6)
        self.assertAlmostEqual(wf["work_function_bottom_eV"], 4.3, places=6)
        self.assertAlmostEqual(wf["step_eV"], 0.5, places=6)
        # a vacuum that is not flat is said
        v3 = v + 0.1 * np.sin(z)
        wf = S.work_function({"z_A": z, "v_eV": v3, "c_A": c}, -4.0, [12.5 / c, 17.5 / c])
        self.assertTrue(wf["warnings"])


class Energies(unittest.TestCase):
    def test_surface_energy(self):
        slab = {"energy_eV": -1000.0, "composition": {"Al": 6}, "area_A2": 7.0, "energy_change_eV": -0.1}
        bulk = {"energy_eV": -167.0, "composition": {"Al": 1}}
        g = S.surface_energy(slab, bulk)
        g0 = (-1000.0 + 0.1 + 6 * 167.0) / 14.0
        self.assertAlmostEqual(g["unrelaxed_eV_A2"], round(g0, 6), places=6)
        self.assertAlmostEqual(g["relaxed_eV_A2"], round(g0 - 0.1 / 7.0, 6), places=6)
        self.assertAlmostEqual(g["unrelaxed_J_m2"], round(g0 * S.J_PER_M2, 4), places=4)
        self.assertEqual(g["faces"], "top relaxed")
        g = S.surface_energy(dict(slab, both_relaxed=True), bulk)
        self.assertAlmostEqual(g["relaxed_eV_A2"], round((-1000.0 + 6 * 167.0) / 14.0, 6), places=6)
        with self.assertRaises(S.SurfaceError):
            S.surface_energy(dict(slab, composition={"Na": 3, "Cl": 2}), {"energy_eV": -1, "composition":
                                                                          {"Na": 1, "Cl": 1}})

    def test_adsorption_energy(self):
        e = S.adsorption_energy({"energy_eV": -110.0, "composition": {"Pt": 16, "C": 1, "O": 1}},
                                {"energy_eV": -90.0, "composition": {"Pt": 16}}, ["CO"], {"CO": -18.5})
        self.assertAlmostEqual(e["adsorption_eV"], -1.5, places=6)
        e = S.adsorption_energy({"energy_eV": -100.0, "composition": {"Pt": 16, "O": 2}},
                                {"energy_eV": -90.0, "composition": {"Pt": 16}}, ["O", "O"], {"O": -4.5})
        self.assertAlmostEqual(e["adsorption_eV"], -0.5, places=6)
        with self.assertRaises(S.SurfaceError):
            S.adsorption_energy({"energy_eV": -1, "composition": {"Pt": 16, "O": 1}},
                                {"energy_eV": -1, "composition": {"Pt": 16}}, ["CO"], {"CO": -1})
        with self.assertRaises(S.SurfaceError):
            S.adsorption_energy({"energy_eV": -1, "composition": {"Pt": 16, "O": 1}},
                                {"energy_eV": -1, "composition": {"Pt": 16}}, ["O"], {})


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class PotentialStep(unittest.TestCase):
    """The run's pp.x step on a slab recipe (the hBN layer as a 'slab', with the stand-in programs)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.work = os.path.join(self.tmp.name, "job")

    def tearDown(self):
        self.tmp.cleanup()

    def recipe(self, dipole=False):
        r = Q.load_template("hbn")
        n, _ = Q.normalize(r)
        cell = Q.cell_vectors(n["structure"]["lattice"])
        r["structure"] = {"lattice": {"ibrav": 0, "vectors": np.round(cell, 10).tolist()}, "positions": "crystal",
                          "atoms": [[a[0], a[1], a[2], 0.45] for a in r["structure"]["atoms"]]}
        info = {"kind": "slab", "label": "(001) 1x1", "host": "hBN", "dipole": None}
        if dipole:
            info["dipole"] = {"emaxpos": 0.9, "eopreg": 0.075}
            r["extra"] = {"control": {"tefield": True, "dipfield": True},
                          "system": {"edir": 3, "emaxpos": 0.9, "eopreg": 0.075, "eamp": 0.0}}
        r["surface"] = info
        return r

    def go(self, recipe, mode=""):
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.0")
        return R.run_recipe(recipe, self.work, self.lib, programs=PROGRAMS, env=env, launcher=[], poll_s=0.05,
                            prefix="hbn")

    def test_work_function(self):
        res = self.go(self.recipe())
        s = res.summary["surface"]
        self.assertAlmostEqual(s["work_function_eV"], 4.5, places=3)
        self.assertAlmostEqual(s["work_function_bottom_eV"], 4.5, places=3)
        self.assertIn(R.POTENTIAL_FILE, res.files)
        left = os.listdir(self.work)
        self.assertNotIn(R.POTENTIAL_CUBE, left)
        self.assertNotIn(R.POTENTIAL_FILPLOT, left)
        self.assertIn("potential", res.summary["steps"])

    def test_dipole(self):
        res = self.go(self.recipe(dipole=True))
        s = res.summary["surface"]
        self.assertAlmostEqual(s["work_function_top_eV"], 4.5, places=3)
        self.assertAlmostEqual(s["work_function_bottom_eV"], 4.2, places=3)

    def test_a_failing_pp_is_a_warning(self):
        res = self.go(self.recipe(), "ppfail")
        self.assertNotIn("surface", res.summary)
        self.assertTrue(any("work function: not read" in w for w in res.summary["warnings"]))

    def test_no_step_without_a_slab(self):
        r = self.recipe()
        r.pop("surface")
        res = self.go(r)
        self.assertNotIn("potential", res.summary["steps"])


if __name__ == "__main__":
    unittest.main()
