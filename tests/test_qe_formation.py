# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Formation energies and charge states (D-3): the Ewald point charge (Madelung constants), the image-charge
correction with the potential alignment, chemical potentials (elements, rich / poor limits, impurities), the
formation energy lines and transition levels, charge-state recipes and element references."""
import math
import os
import tempfile
import unittest

import numpy as np

import _paths  # noqa: F401
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_defects as D
import prayoga_dft.qe_formation as F
from prayoga_dft.qe_library import PseudoLibrary


class Ewald(unittest.TestCase):
    def test_madelung(self):
        """psi = -alpha / L: simple cubic 2.837297, the same charge in an fcc / bcc cell of the same volume
        (Madelung constants of point charges in a neutralising background)."""
        L = 10.0
        _, psi = F.ewald_potential(np.eye(3) * L, [[1.0, 0, 0]])
        self.assertAlmostEqual(-psi * L, 2.837297, places=4)
        a = 7.0
        fcc = np.array([[0, 1, 1], [1, 0, 1], [1, 1, 0]]) * a / 2
        _, psi = F.ewald_potential(fcc, [[0.5, 0, 0]])
        self.assertAlmostEqual(-psi * abs(np.linalg.det(fcc)) ** (1 / 3), 2.888, places=2)
        # the potential does not depend on eta, and the cell's average is zero (the background)
        phi1, _ = F.ewald_potential(np.eye(3) * L, [[2.0, 3.0, 1.0]], eta=0.25)
        phi2, _ = F.ewald_potential(np.eye(3) * L, [[2.0, 3.0, 1.0]], eta=0.45)
        self.assertAlmostEqual(phi1[0], phi2[0], places=8)

    def test_correction(self):
        cell = np.eye(3) * 10.86
        centre = np.zeros(3)
        rng = np.random.default_rng(0)
        atoms = rng.uniform(0, 10.86, size=(40, 3))
        phi, _ = F.ewald_potential(cell, atoms - np.round(atoms / 10.86) * 10.86)
        eps = 11.7
        # the DFT shifts: the model's potential plus a constant 0.05 V
        shifts = 1 * F.COULOMB_EV_A * phi / eps + 0.05
        c = F.charge_correction(1, eps, cell, centre, atoms, shifts, min_image=10.86)
        self.assertAlmostEqual(c["alignment_V"], 0.05, places=4)
        self.assertLess(c["alignment_spread_V"], 1e-6)
        # E_PC for q = +1 in Si's 64-atom cell: alpha q^2 / (2 eps L) = 0.161 eV
        self.assertAlmostEqual(c["e_pc_eV"], 2.837297 * F.COULOMB_EV_A / (2 * eps * 10.86), places=4)
        self.assertAlmostEqual(c["e_corr_eV"], c["e_pc_eV"] - 0.05, places=4)
        c2 = F.charge_correction(-2, eps, cell, centre, atoms, -2 * F.COULOMB_EV_A * phi / eps, min_image=10.86)
        self.assertAlmostEqual(c2["e_pc_eV"], 4 * c["e_pc_eV"], places=4)
        self.assertAlmostEqual(c2["alignment_V"], 0.0, places=5)
        self.assertEqual(F.charge_correction(0, eps, cell, centre, atoms, shifts, min_image=10.86)["e_corr_eV"], 0.0)


class ChemicalPotentials(unittest.TestCase):
    def test_elemental_and_binary(self):
        m = F.chemical_potentials({"Si": 2}, -200.0, {"Si": -99.0})
        self.assertEqual(m["mu"]["Si"]["mu"], -100.0)
        self.assertAlmostEqual(m["mu"]["Si"]["delta"], -1.0)
        host = {"Mo": 1, "S": 2}
        refs = {"Mo": -10.0, "S": -4.0}
        e = -21.0                                         # formation enthalpy -3 eV per MoS2
        mo_rich = F.chemical_potentials(host, e, refs, rich="Mo")
        self.assertEqual(mo_rich["mu"]["Mo"]["mu"], -10.0)
        self.assertAlmostEqual(mo_rich["mu"]["S"]["mu"], -5.5)
        self.assertAlmostEqual(mo_rich["formation_enthalpy_eV"], -3.0)
        s_rich = F.chemical_potentials(host, e, refs, rich="S")
        self.assertAlmostEqual(s_rich["mu"]["Mo"]["mu"], -13.0)
        self.assertEqual(s_rich["mu"]["S"]["delta"], 0.0)
        # the Mo-rich limit needs no S reference
        only_mo = F.chemical_potentials(host, e, {"Mo": -10.0}, rich="Mo")
        self.assertAlmostEqual(only_mo["mu"]["S"]["mu"], -5.5)
        self.assertIsNone(only_mo["formation_enthalpy_eV"])
        # an impurity
        imp = F.chemical_potentials(host, e, dict(refs, C=-9.0), rich="Mo", delta={"C": -0.5})
        self.assertEqual(imp["mu"]["C"]["mu"], -9.5)
        for bad in (dict(rich="C"), dict(rich=None), dict(rich="Mo", delta={"N": 0.0})):
            with self.assertRaises(F.FormationError):
                F.chemical_potentials(host, e, refs, **bad)
        self.assertTrue(F.chemical_potentials(host, e, refs, delta={"Mo": 0.5})["warnings"])


class Formation(unittest.TestCase):
    def test_lines_and_levels(self):
        host = {"energy_eV": -1000.0, "composition": {"Si": 64}, "vbm_eV": 6.0, "gap_eV": 1.2}
        mu = {"Si": -10.0}

        def run(q, e):
            return {"q": q, "energy_eV": e, "composition": {"Si": 63}, "label": "V_Si"}
        # E_f(VBM): q=0: E - E_H + mu = (-986.5) + 1000 - 10 = 3.5; q=+1: (-992.0 + 1000 - 10 + 6) = 4.0 - ...
        res = F.formation_energies([run(0, -986.5), run(1, -992.7), run(-1, -980.2)], host, mu, epsilon=None)
        rows = {r["q"]: r for r in res["charges"]}
        self.assertAlmostEqual(rows[0]["formation_at_vbm_eV"], 3.5)
        self.assertAlmostEqual(rows[1]["formation_at_vbm_eV"], 3.3)        # -992.7 + 1000 - 10 + 6
        self.assertAlmostEqual(rows[-1]["formation_at_vbm_eV"], 3.8)       # -980.2 + 1000 - 10 - 6
        self.assertEqual(rows[1]["added"], {"Si": -1})
        # +1 lowest at the VBM, then 0 from E_F = 0.2, then -1 from 0.3 (the (0/-1) level)
        self.assertEqual([(s["q"], s["from_eV"], s["to_eV"]) for s in res["segments"]],
                         [(1, 0.0, 0.2), (0, 0.2, 0.3), (-1, 0.3, 1.2)])
        self.assertEqual([lv["label"] for lv in res["transition_levels"]], ["(+1/+0)", "(+0/-1)"])
        self.assertAlmostEqual(res["transition_levels"][1]["below_cbm_eV"], 0.9)
        self.assertEqual(len(res["all_pairs"]), 3)
        self.assertTrue(any("no dielectric constant" in w for w in res["warnings"]))
        with self.assertRaises(F.FormationError):
            F.formation_energies([run(0, -1.0), run(0, -2.0)], host, mu)

    def test_metal(self):
        host = {"energy_eV": -100.0, "composition": {"Al": 108}, "vbm_eV": 7.0, "gap_eV": 0.0}
        run = {"q": 0, "energy_eV": -98.5, "composition": {"Al": 107}}
        res = F.formation_energies([run], host, {"Al": -100.0 / 108})
        self.assertAlmostEqual(res["charges"][0]["formation_at_vbm_eV"], -98.5 + 100 - 100 / 108, places=3)
        self.assertEqual(res["gap_eV"], 0.0)
        with self.assertRaises(F.FormationError):
            F.formation_energies([dict(run, q=1)], host, {"Al": -1.0})

    def test_negative_u_and_2d(self):
        host = {"energy_eV": 0.0, "composition": {"A": 2}, "vbm_eV": 0.0, "gap_eV": 2.0}
        runs = [{"q": q, "energy_eV": e, "composition": {"A": 1}} for q, e in ((1, 1.0), (0, 2.4), (-1, 3.4))]
        res = F.formation_energies(runs, host, {"A": 0.0}, dims="2D", epsilon=5.0)
        # 0 is never the lowest: (+1/-1) directly (negative U)
        self.assertEqual([s["q"] for s in res["segments"]], [1, -1])
        self.assertAlmostEqual(res["transition_levels"][0]["energy_eV"], 1.2)
        self.assertTrue(any("2D" in w for w in res["warnings"]))


class Recipes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.hbn = Q.load_template("hbn")

    def test_with_charge(self):
        d, _, info = D.make_defect(self.hbn, [4, 4, 1], [{"kind": "vacancy", "site": 2}], library=self.lib,
                                   relax={})
        n0 = Q.valence_electrons(Q.normalize(d)[0], self.lib)
        r, notes = F.with_charge(d, +1, library=self.lib)
        self.assertEqual(r["extra"]["system"]["tot_charge"], 1.0)
        self.assertEqual(r["defect"]["charge"], 1)
        self.assertTrue(r["name"].endswith("(q = +1)"))
        n1 = Q.valence_electrons(Q.normalize(r)[0], self.lib)
        self.assertEqual(n1, n0 - 1)
        odd = abs(n1 % 2 - 1) < 1e-6
        self.assertEqual(r["spin"] == "collinear", odd)
        n_occ = Q.occupied_bands(Q.normalize(r)[0], n1)
        self.assertEqual(r["bands"]["nbnd"], n_occ + max(8, math.ceil(0.15 * n_occ)))
        self.assertIn("relax", r)
        self.assertFalse(Q.errors(Q.check_recipe(r, pseudos=self.lib)))
        back, _ = F.with_charge(r, 0, library=self.lib, relax=False)
        self.assertNotIn("tot_charge", (back.get("extra") or {}).get("system", {}))
        self.assertFalse(back["name"].endswith(")") and "q =" in back["name"])
        self.assertNotIn("relax", back)
        # a recipe with positions in Angstrom (a relaxed structure): the spins still go on the shell
        ang = dict(d, structure=dict(d["structure"]))
        n, _ = Q.normalize(d)
        ang["structure"]["positions"] = "angstrom"
        ang["structure"]["atoms"] = [[a["species"]] + list(map(float, p)) for a, p in
                                     zip(n["structure"]["atoms"], Q.cartesian_positions(n))]
        ra, _ = F.with_charge(ang, 1, library=self.lib)
        self.assertEqual(ra["spin"] == "collinear", odd)
        self.assertFalse(Q.errors(Q.check_recipe(ra, pseudos=self.lib)))
        for bad in (5, 0.5, "x"):
            with self.assertRaises(F.FormationError):
                F.with_charge(d, bad)
        with self.assertRaises(F.FormationError):
            F.with_charge(self.hbn, 1)

    def test_element_structures(self):
        for el in ("Si", "Mo", "Al", "Mg", "As", "N", "O", "S", "C"):
            text, kind, _ = F.element_structure(el)
            self.assertIn(el, text.splitlines()[5])
        with self.assertRaises(F.FormationError):
            F.element_structure("B")
        # the S8 crown: eight 2.05 A bonds
        text = F.element_structure("S")[0].splitlines()
        lat = np.array([[float(x) for x in ln.split()] for ln in text[2:5]])
        fr = np.array([[float(x) for x in ln.split()] for ln in text[8:16]])
        cart = fr @ lat
        bonds = [np.linalg.norm(cart[k] - cart[(k + 1) % 8]) for k in range(8)]
        self.assertTrue(all(abs(b - 2.05) < 1e-6 for b in bonds), bonds)
        # As (A7): nearest neighbours about 2.5 A
        text = F.element_structure("As")[0].splitlines()
        lat = np.array([[float(x) for x in ln.split()] for ln in text[2:5]])
        fr = np.array([[float(x) for x in ln.split()] for ln in text[8:10]])
        d = min(np.linalg.norm((fr[1] - fr[0] + np.array(t)) @ lat)
                for t in [(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)])
        self.assertAlmostEqual(d, 2.52, delta=0.05)

    def test_element_reference(self):
        try:
            import pymatgen  # noqa: F401
        except ImportError:
            self.skipTest("needs pymatgen")
        d, _, _ = D.make_defect(self.hbn, [4, 4, 1], [{"kind": "substitution", "site": 1, "element": "C"}],
                                library=self.lib)
        r, notes = F.element_reference("C", library=self.lib, like=d)
        n, _ = Q.normalize(r)
        self.assertEqual(len(n["structure"]["atoms"]), 2)
        self.assertEqual(n["species"][0]["pseudo"], Q.normalize(d)[0]["species"][
            [s["label"] for s in Q.normalize(d)[0]["species"]].index("C")]["pseudo"])
        self.assertEqual(r["cutoffs"]["ecutwfc"], Q.normalize(d)[0]["cutoffs"]["ecutwfc"])
        self.assertTrue(any("diamond" in x for x in notes))
        self.assertFalse(Q.errors(Q.check_recipe(r, pseudos=self.lib)))
        m, _ = F.element_reference("N", library=self.lib, like=d)
        self.assertEqual(m["scf"]["kmesh"], [1, 1, 1])
        self.assertEqual(len(m["structure"]["atoms"]), 2)
        self.assertFalse(Q.errors(Q.check_recipe(m, pseudos=self.lib)))

    def test_energy_and_composition(self):
        self.assertAlmostEqual(F.total_energy_eV("!    total energy              =     -93.45522180 Ry\n"
                                                 "!    total energy              =     -93.5 Ry\n"), -93.5 * F.RY_EV)
        self.assertIsNone(F.total_energy_eV("nothing"))
        self.assertEqual(F.composition(self.hbn), {"B": 1, "N": 1})


if __name__ == "__main__":
    unittest.main()
