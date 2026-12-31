# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The states of a defect supercell (D-2): projwfc.x's projections read per atom, the bands' localisation on the
defect and its neighbour shells, the levels near the gap with their occupation (one spin channel and two), the
moments on the defect, the alignment with the host reference (the perfect supercell), the DOS on the defect's atoms,
and the run (stand-in pw.x) writing qe_defect_states.json."""
import copy
import json
import os
import sys
import tempfile
import unittest

import numpy as np

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_defect_states as S
import prayoga_dft.qe_defects as D
import prayoga_dft.qe_results as QR
import prayoga_dft.qe_run as R
from prayoga_dft.qe_library import PseudoLibrary

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
ROOT = _paths.ROOT
PROGRAMS = {"pw.x": [sys.executable, FAKE, "pw"], "projwfc.x": [sys.executable, FAKE, "projwfc"]}
NK, NB = 4, 10


def write_run(folder, nat, channels, weights, *, fermi, nelec, moments=None):
    """Files of a made-up run: qe_bands.xml (channels: {name: energies nk x nb, eV}), qe_projwfc_up [/ _down]
    (weights: {name: nat x nk x nb}, split over an s and a p state per atom) and qe_scf.out."""
    os.makedirs(folder, exist_ok=True)
    lsda = len(channels) == 2
    eig = np.concatenate([channels[c] for c in (("up", "down") if lsda else ("all",))], axis=1) / S.HARTREE_EV
    ks = "".join(f"<ks_energies><k_point weight=\"1\">{0.1 * k} 0 0</k_point><eigenvalues size=\"{eig.shape[1]}\">"
                 + " ".join(f"{x:.10e}" for x in eig[k]) + "</eigenvalues></ks_energies>" for k in range(NK))
    extra = f"<nbnd_up>{NB}</nbnd_up><nbnd_dw>{NB}</nbnd_dw>" if lsda else ""
    with open(os.path.join(folder, "qe_bands.xml"), "w") as fh:
        fh.write(f"<?xml version=\"1.0\"?><qes:espresso xmlns:qes=\"http://www.quantum-espresso.org/ns/qes/qes-1.0\">"
                 f"<output><atomic_structure alat=\"4.7\"/><band_structure><lsda>{str(lsda).lower()}</lsda>"
                 f"<noncolin>false</noncolin>{extra}<nelec>{nelec}</nelec>{ks}</band_structure></output>"
                 "</qes:espresso>")
    for ch, name in ((("up", "qe_projwfc_up"), ("down", "qe_projwfc_down")) if lsda else (("all", "qe_projwfc_up"),)):
        w = weights[ch]
        lines = ["", " header", f"{2 * nat:8d}{NK:8d}{NB:8d}", "    F    F"]
        n = 0
        for a in range(nat):
            for lab, l, part in (("2S", 0, 0.3), ("2P", 1, 0.7)):
                n += 1
                lines.append(f"{n:5d}{a + 1:5d} B    {lab}     {l + 1}    {l}    1")
                lines += [f"{k + 1:8d}{b + 1:8d}{w[a, k, b] * part:20.10f}" for k in range(NK) for b in range(NB)]
        with open(os.path.join(folder, name), "w") as fh:
            fh.write("\n".join(lines) + "\n")
    scf = ["     Program PWSCF v.7.5 starts"]
    if isinstance(fermi, tuple):
        scf.append(f"     the spin up/dw Fermi energies are     {fermi[0]:.4f}    {fermi[1]:.4f} ev")
    else:
        scf.append(f"     the Fermi energy is     {fermi:.4f} ev")
    if moments is not None:
        scf.append(f"     total magnetization       =     {sum(moments):.2f} Bohr mag/cell")
        scf.append(f"     absolute magnetization    =     {sum(abs(m) for m in moments):.2f} Bohr mag/cell")
        scf.append("     Magnetic moment per site  (integrated on atomic sphere of radius R)")
        scf += [f"     atom {i + 1:4d} (R=0.300)  charge=  2.0000  magn=  {m:.4f}" for i, m in enumerate(moments)]
    scf.append("     JOB DONE.")
    with open(os.path.join(folder, "qe_scf.out"), "w") as fh:
        fh.write("\n".join(scf) + "\n")


def energies(level=None, shift=0.0):
    """Valence bands 0-4 (bottom -15, top 0), conduction 6-9 (from 4 eV); band 5: a flat level at ``level`` eV
    or a conduction band."""
    e = np.zeros((NK, NB))
    for k in range(NK):
        e[k, :5] = [-15 + 0.2 * k, -9, -6, -3, -0.3 * (NK - 1 - k)]
        e[k, 5] = level + 0.01 * k if level is not None else 4.0 + 0.2 * k
        e[k, 6:] = [4.5 + 0.2 * k, 6, 7, 8]
    return np.sort(e, axis=1) + shift


def uniform(nat):
    return np.full((nat, NK, NB), 0.9 / nat)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        host = Q.load_template("hbn")
        self.defect, _, self.info = D.make_defect(host, [3, 3, 1], [{"kind": "vacancy", "site": 2}])
        self.ref, _, _ = D.make_host_reference(host, [3, 3, 1], like=self.defect)
        self.nat = len(self.defect["structure"]["atoms"])
        self.shell = self.info["shells"][0]

    def localised(self, band=5, share=0.8, channels=("all",)):
        out = {}
        for ch in channels:
            w = uniform(self.nat)
            w[:, :, band] = (1 - share) * 0.9 / (self.nat - len(self.shell))
            for a in self.shell:
                w[a - 1, :, band] = share * 0.9 / len(self.shell)
            out[ch] = w
        return out


class Region(Fixture):
    def test_shells(self):
        self.assertEqual(len(self.shell), 3)
        self.assertEqual(len(self.info["shells"][1]), 6)
        reg = S.defect_region(self.defect)
        self.assertEqual((reg["defect"], reg["shell1"]), ([], self.shell))
        old = copy.deepcopy(self.defect)                  # a D-1 recipe without shells: worked out again
        old["defect"].pop("shells")
        self.assertEqual(S.defect_region(old)["shell1"], self.shell)


    def test_empty_shells_are_worked_out(self):
        """A vacancy recipe written with "shells": [] (scripts, hand-written recipes): the shells are worked out."""
        empty = copy.deepcopy(self.defect)
        empty["defect"]["shells"] = []
        reg = S.defect_region(empty)
        self.assertEqual((reg["defect"], reg["shell1"]), ([], self.shell))
        self.assertEqual(reg["shell2"], self.info["shells"][1])


TOY_VAC = os.path.join(_paths.ROOT, "tests", "data", "defect_toy")


def write_toy(folder, name):
    """A synthetic vacancy run reduced to the bands near the gap (a toy rock-salt crystal with made-up bands and
    projections: tests/data/defect_toy/make_fixture.py), as run files; returns (the recipe, the run's number of the
    fixture's first band)."""
    z = np.load(os.path.join(TOY_VAC, f"{name}_gap_bands.npz"))
    os.makedirs(folder, exist_ok=True)
    E = {ch: z[f"E_{ch}"].astype(float) for ch in ("up", "down")}
    nk, nb = E["up"].shape
    eig = np.concatenate([E["up"], E["down"]], axis=1) / S.HARTREE_EV
    ks = "".join(f"<ks_energies><k_point weight=\"1\">{0.01 * k} 0 0</k_point><eigenvalues size=\"{2 * nb}\">"
                 + " ".join(f"{x:.10e}" for x in eig[k]) + "</eigenvalues></ks_energies>" for k in range(nk))
    with open(os.path.join(folder, "qe_bands.xml"), "w") as fh:
        fh.write("<?xml version=\"1.0\"?><qes:espresso xmlns:qes=\"http://www.quantum-espresso.org/ns/qes/qes-1.0\">"
                 "<output><atomic_structure alat=\"23.77\"/><band_structure><lsda>true</lsda>"
                 f"<noncolin>false</noncolin><nbnd_up>{nb}</nbnd_up><nbnd_dw>{nb}</nbnd_dw>"
                 f"<nelec>{float(z['nelec'])}</nelec>{ks}</band_structure></output></qes:espresso>")
    for ch in ("up", "down"):
        W = z[f"W_{ch}"].astype(float)                       # nat x (s, p, d) x nk x nb
        nat = W.shape[0]
        lines = ["", " header", f"{3 * nat:8d}{nk:8d}{nb:8d}", "    F    F"]
        n = 0
        for a in range(nat):
            for l, lab in enumerate(("3S", "3P", "3D")):
                n += 1
                lines.append(f"{n:5d}{a + 1:5d} X    {lab}     {l + 1}    {l}    1")
                lines += [f"{k + 1:8d}{b + 1:8d}{W[a, l, k, b]:20.10f}" for k in range(nk) for b in range(nb)]
        with open(os.path.join(folder, f"qe_projwfc_{ch}"), "w") as fh:
            fh.write("\n".join(lines) + "\n")
    with open(os.path.join(folder, "qe_scf.out"), "w") as fh:
        fh.write(f"     Program PWSCF v.7.5 starts\n{z['fermi_line']}\n     JOB DONE.\n")
    with open(os.path.join(TOY_VAC, f"{name}.json"), encoding="utf-8") as fh:
        return json.load(fh), int(z["first_band"])


def toy_states(name):
    """defect_states of a synthetic fixture: (recipe, states, the run's number of its first band)."""
    with tempfile.TemporaryDirectory() as tmp:
        recipe, first = write_toy(tmp, name)
        return recipe, S.defect_states(tmp, recipe), first


class ToyVacancy(unittest.TestCase):
    """Anion vacancies in a toy rock-salt crystal (synthetic bands and projections, spin-polarised). The recipes have
    "shells": []: the region must still be the cations around the vacancies, the bands judged by their enrichment on
    it, and the band edges those of the host bands."""

    def states(self, name):
        recipe, st, first = toy_states(name)
        self.assertEqual(recipe["defect"]["shells"], [])
        ef = st["fermi_eV"]
        for lv in st["levels"]:
            lv["run_band"] = lv["band"] + first - 1
        return recipe, st, ef, first

    def test_3pct_one_vacancy(self):
        recipe, st, ef, first = self.states("toy_v3")
        self.assertAlmostEqual(ef, 6.1234, places=4)
        reg = st["region"]
        self.assertEqual((reg["defect"], reg["shell1"]), ([], [1, 2, 3, 7, 10, 17]))       # the six K at a / 2
        norm, _ = Q.normalize(recipe)
        cell, frac = __import__("prayoga_dft.qe_edit", fromlist=["x"])._cell_and_frac(norm)
        d = Q.image_distances(cell, frac, np.array([0.25, 0.0, 0.0]))
        self.assertTrue(np.allclose(d[np.array(reg["shell1"]) - 1], 3.145, atol=1e-3))
        self.assertEqual((st["localised_by"], st["enrichment_above"], st["shell_elements"]), ("enrichment", 1.4, ["K"]))
        self.assertAlmostEqual(st["shell_fraction"], 6 / 32)
        self.assertFalse(any("weak" in n for n in st["notes"]))
        for ch in ("up", "down"):
            lv = {x["run_band"]: x for x in st["levels"] if x["channel"] == ch}
            # one occupied level at -1.54 eV (up): band 159, 0.80 of it on the six K, enriched about 4.9 x
            occ = [b for b, x in lv.items() if x["occupation"] > 0.5]
            self.assertEqual(occ, [159])
            self.assertAlmostEqual(lv[159]["min_eV"] - ef, -1.535, delta=0.01)
            self.assertAlmostEqual(lv[159]["localisation"], 0.80, delta=0.01)
            self.assertAlmostEqual(lv[159]["enrichment"], 4.90, delta=0.05)
            # two empty levels from +0.58 eV: bands 160-161 on the same six K
            self.assertAlmostEqual(lv[160]["min_eV"] - ef, 0.585, delta=0.01)
            self.assertAlmostEqual(lv[161]["min_eV"] - ef, 0.705, delta=0.01)
            for b in (160, 161):
                self.assertEqual(lv[b]["occupation"], 0.0)
                self.assertGreater(lv[b]["localisation"], 0.65)
                self.assertGreater(lv[b]["enrichment"], 4.0)
            # band 162 (+0.74...+1.41 eV, 0.47 on the shell, 3.8 x) is listed too; the host bands are not
            self.assertEqual(sorted(lv), [159, 160, 161, 162])
            self.assertTrue(all(e < 1.2 for e in st["bands"][ch]["enrich"][:159 - first]))
        # the edges from the host bands: valence top -2.61 eV (not the vacancy band), conduction band +0.91 eV (band 163)
        self.assertAlmostEqual(st["edges"]["vbm_eV"] - ef, -2.61, delta=0.01)
        self.assertAlmostEqual(st["edges"]["cbm_eV"] - ef, 0.91, delta=0.01)
        fr = st["frontier"]                                          # the vacancy band to the empty levels
        self.assertAlmostEqual(fr["homo_eV"] - ef, -1.35, delta=0.01)
        self.assertAlmostEqual(fr["lumo_eV"] - ef, 0.58, delta=0.01)
        self.assertAlmostEqual(fr["gap_eV"], 1.93, delta=0.01)
        json.dumps(st)

    def test_10pct_six_vacancies(self):
        recipe, st, ef, first = self.states("toy_v10")
        self.assertAlmostEqual(ef, 5.4321, places=4)
        self.assertEqual(len(st["region"]["shell1"]), 36)                  # 6 vacancies x 6 K, 56% of the K
        self.assertAlmostEqual(st["shell_fraction"], 36 / 64)
        self.assertTrue(any("localisation is weak at this concentration" in n for n in st["notes"]))
        for ch in ("up", "down"):
            occ = [x for x in st["levels"] if x["channel"] == ch and x["occupation"] > 0.5]
            # the six occupied vacancy bands per spin (311-316), -1.75 ... -0.80 eV, enriched about 1.6 x
            self.assertEqual([x["run_band"] for x in occ], list(range(311, 317)))
            self.assertAlmostEqual(min(x["min_eV"] for x in occ) - ef, -1.75, delta=0.01)
            self.assertAlmostEqual(max(x["max_eV"] for x in occ) - ef, -0.80, delta=0.01)
            self.assertTrue(all(1.55 < x["enrichment"] < 1.8 for x in occ))
            host = st["bands"][ch]["enrich"][:311 - first]                 # the host valence bands below: about 1
            self.assertTrue(all(0.9 < e < 1.1 for e in host), host)
        self.assertAlmostEqual(st["edges"]["vbm_eV"] - ef, -2.47, delta=0.01)
        # beside the host edges (-2.47 / +1.25 eV): the highest occupied and lowest empty states, any character
        self.assertAlmostEqual(st["edges"]["cbm_eV"] - ef, 1.25, delta=0.01)
        fr = st["frontier"]
        self.assertAlmostEqual(fr["homo_eV"] - ef, -0.80, delta=0.01)
        self.assertAlmostEqual(fr["lumo_eV"] - ef, 0.70, delta=0.01)
        self.assertAlmostEqual(fr["gap_eV"], 1.50, delta=0.01)
        self.assertEqual((fr["homo"]["band"] + first - 1, fr["lumo"]["band"] + first - 1), (316, 317))
        a = S.align_levels(st)                                       # against the cell's own host-like edges
        self.assertAlmostEqual(a["frontier"]["homo_eV"], 2.47 - 0.80, delta=0.01)
        self.assertAlmostEqual(a["frontier"]["gap_eV"], 1.50, delta=0.01)
        self.assertAlmostEqual(a["gap_eV"], 3.72, delta=0.01)

    def test_10pct_without_u(self):
        """The same six vacancies, the top filled vacancy band (316) just below E_F along the whole path: cold smearing
        of 0.136 eV leaves it at 0.72, and it is filled."""
        recipe, st, ef, first = self.states("toy_v10_nou")
        self.assertEqual(recipe["defect"]["label"], "V_Cl\u00d76")
        self.assertEqual(len(recipe["defect"]["vacancies"]), 6)
        self.assertEqual(len(st["region"]["shell1"]), 36)
        self.assertEqual(st["localised_by"], "enrichment")
        for ch in ("up", "down"):
            b = st["bands"][ch]
            self.assertGreater(max(b["loc"]), 0.6)
            occ = [x["run_band"] for x in st["levels"] if x["channel"] == ch and x["occupation"] > 0.5]
            self.assertIn(316, occ)
        fr = st["frontier"]
        self.assertNotIn("no_gap", fr)
        self.assertEqual((fr["homo"]["band"] + first - 1, fr["lumo"]["band"] + first - 1), (316, 317))
        self.assertAlmostEqual(fr["homo_eV"] - ef, -0.025, delta=0.002)
        self.assertAlmostEqual(fr["gap_eV"], 0.309, delta=0.002)
        self.assertEqual(sorted((x["band"] + first - 1, x["channel"]) for x in fr["smeared"]),
                         [(316, "down"), (316, "up")])


class States(Fixture):
    def test_projwfc(self):
        folder = os.path.join(self.tmp.name, "d")
        write_run(folder, self.nat, {"all": energies(1.5)}, self.localised(), fermi=0.8, nelec=10)
        p = S.read_projwfc(os.path.join(folder, "qe_projwfc_up"), self.nat)
        self.assertEqual((p["nks"], p["nbnd"], p["nstates"]), (NK, NB, 2 * self.nat))
        self.assertAlmostEqual(float(p["atom"][self.shell[0] - 1, 0, 5]), 0.8 * 0.9 / 3, places=5)
        self.assertAlmostEqual(float(p["atom_l"][0, 1, 0, 0]), 0.7 * 0.9 / self.nat, places=5)

    def test_level_in_gap_and_alignment(self):
        d, h = os.path.join(self.tmp.name, "d"), os.path.join(self.tmp.name, "h")
        write_run(d, self.nat, {"all": energies(1.5)}, self.localised(), fermi=0.8, nelec=10)
        nh = len(self.ref["structure"]["atoms"])
        write_run(h, nh, {"all": energies(None, shift=0.3)}, {"all": uniform(nh)}, fermi=2.3, nelec=10)
        st = S.defect_states(d, self.defect)
        self.assertEqual(st["label"], "V_N")
        self.assertEqual(st["edges"]["vbm_eV"], 0.0)
        self.assertEqual(st["edges"]["cbm_eV"], 4.5)          # band 5 is localised: not a conduction band edge
        self.assertEqual(st["bottom_eV"], -15.0)
        [lv] = st["levels"]
        self.assertEqual((lv["band"], lv["channel"]), (6, "all"))
        self.assertAlmostEqual(lv["localisation"], 0.8, places=3)
        self.assertEqual(lv["occupation"], 0.0)
        self.assertEqual(lv["character"][0], {"element": "B", "l": "p", "share": 0.62})   # 0.7 of the shell and of the other B
        self.assertEqual({a["atom"] for a in lv["atoms"]}, set(self.shell))
        self.assertTrue(st["projected"])
        json.dumps(st)

        hs = S.defect_states(h, self.ref)
        self.assertTrue(hs["reference"])
        self.assertEqual(hs["levels"], [])
        self.assertEqual((hs["edges"]["vbm_eV"], hs["edges"]["cbm_eV"]), (0.3, 4.3))
        a = S.align_levels(st, hs)
        self.assertEqual(a["shift_eV"], 0.3)
        self.assertEqual(a["gap_eV"], 4.0)
        self.assertEqual(a["edges_from"], "host reference")
        [lv] = a["levels"]
        self.assertAlmostEqual(lv["energy_eV"], 1.515, places=3)
        self.assertEqual(lv["where"], "gap")
        self.assertEqual(a["in_gap"], 1)
        self.assertAlmostEqual(a["fermi"]["fermi"], 0.8, places=3)
        self.assertTrue(any(r["localised"] for r in a["states"]["all"]))
        self.assertEqual(a["warnings"], [])
        own = S.align_levels(st)                                 # without the host: the cell's own edges
        self.assertEqual(own["edges_from"], "the defect cell's own bulk-like bands")
        self.assertAlmostEqual(own["levels"][0]["energy_eV"], 1.515, places=3)
        with self.assertRaises(S.StatesError):
            S.align_levels(st, st)                               # not a host reference
        bad = dict(hs, supercell=[[2, 0, 0], [0, 2, 0], [0, 0, 1]])
        with self.assertRaises(S.StatesError):
            S.align_levels(st, bad)

    def test_spin_levels_and_moments(self):
        d = os.path.join(self.tmp.name, "s")
        moments = [0.0] * self.nat
        for a in self.shell:
            moments[a - 1] = 0.3
        write_run(d, self.nat, {"up": energies(1.0), "down": energies(2.0)},
                  self.localised(channels=("up", "down")), fermi=(1.6, 1.4), nelec=11, moments=moments)
        rec = copy.deepcopy(self.defect)
        rec["spin"] = "collinear"
        st = S.defect_states(d, rec)
        self.assertTrue(st["spin"])
        self.assertEqual((st["fermi_up_eV"], st["fermi_down_eV"]), (1.6, 1.4))
        up = [x for x in st["levels"] if x["channel"] == "up"]
        dn = [x for x in st["levels"] if x["channel"] == "down"]
        self.assertEqual(up[0]["occupation"], 1.0)
        self.assertEqual(up[0]["electrons"], 1.0)
        self.assertEqual(dn[0]["occupation"], 0.0)
        m = st["moments"]
        self.assertEqual(m["total"], 0.9)
        # no projwfc.x on the SCF: the moments from the band path - the filled spin-up level, 0.8 x 0.9 on the shell
        self.assertEqual(m["method"], "band path")
        self.assertAlmostEqual(m["region"], 0.72, places=3)
        self.assertAlmostEqual(m["per_atom_sum"], 0.9, places=3)
        self.assertAlmostEqual(m["region_spheres"], 0.9, places=4)          # pw.x's own spheres, kept beside
        self.assertEqual({x["atom"] for x in m["sites"][:3]}, set(self.shell))
        self.assertEqual(m["sites"][0]["where"], "shell 1")
        self.assertEqual(m["sites"][0]["sphere"], 0.3)
        # with projwfc.x's Lowdin charges on the SCF (the runner's moments step): those
        lines = ["     Lowdin Charges: ", ""]
        for i in range(self.nat):
            pol = 0.25 if i + 1 in self.shell else 0.01
            lines += [f"     Atom # {i + 1:3d}: total charge =   3.0000, s =  1.0000, ",
                      f"               spin up      =   {1.5 + pol / 2:.4f}, s =  0.5000, ",
                      f"               spin down    =   {1.5 - pol / 2:.4f}, s =  0.5000, ",
                      f"               polarization =   {pol:.4f}, s =  0.0000, "]
        lines.append("     Spilling Parameter:   0.0050")
        with open(os.path.join(d, S.MOMENTS_OUT), "w") as fh:
            fh.write("\n".join(lines) + "\n")
        m = S.defect_states(d, rec)["moments"]
        self.assertEqual(m["method"], "lowdin")
        self.assertAlmostEqual(m["region"], 0.75, places=4)
        self.assertAlmostEqual(m["per_atom_sum"], 0.75 + 0.01 * (self.nat - 3), places=3)
        self.assertEqual(m["sites"][0]["moment"], 0.25)

    def test_lowdin_parser(self):
        text = """
     Lowdin Charges:

     Atom #   1: total charge =   3.1000, s =  1.0000, p =  2.1000,
               spin up      =   1.8000, s =  0.5000, p =  1.3000,
               spin down    =   1.3000, s =  0.5000, p =  0.8000,
               polarization =   0.5000, s =  0.0000, p =  0.5000,
     Atom #   2: total charge =   5.0000, s =  1.5000, p =  3.5000,
               spin up      =   2.4000, s =  0.7500, p =  1.6500,
               spin down    =   2.6000, s =  0.7500, p =  1.8500,
     Spilling Parameter:   0.0042
"""
        self.assertEqual(S.lowdin_moments(text), [0.5, -0.2])        # atom 2: from spin up - spin down
        self.assertEqual(S.lowdin_moments("no charges here"), [])

    def test_mismatched_projections(self):
        d = os.path.join(self.tmp.name, "m")
        write_run(d, 5, {"all": energies(1.5)}, {"all": uniform(5)}, fermi=0.8, nelec=10)
        st = S.defect_states(d, self.defect)
        self.assertFalse(st["projected"])
        self.assertEqual(st["levels"], [])
        self.assertTrue(any("no localisation" in n for n in st["notes"]))


class Alignment(Fixture):
    def test_far_atoms_not_the_bottom(self):
        """A deep state of the defect below the host's valence bottom (C 2s under hBN's N 2s, D-2 pilot) must not
        move the alignment: the far atoms' occupied states set it."""
        d, h = os.path.join(self.tmp.name, "d"), os.path.join(self.tmp.name, "h")
        host = np.tile([-15.0, -9, -6, -3, 4.0, 4.5, 6, 7, 8, 9], (NK, 1)) + 0.3      # 4 valence bands
        e = np.tile([-16.0, -15, -9, -6, -3, 1.5, 4.0, 4.5, 6, 7], (NK, 1))          # + a deep and a gap level
        w = self.localised(band=5)
        w["all"][:, :, 0] = 0.0                       # the deep one: on the two shells only (no tail on the far atoms)
        for a in self.shell:
            w["all"][a - 1, :, 0] = 0.6 / len(self.shell)
        for a in self.info["shells"][1]:
            w["all"][a - 1, :, 0] = 0.3 / len(self.info["shells"][1])
        write_run(d, self.nat, {"all": e}, w, fermi=0.8, nelec=10)
        nh = len(self.ref["structure"]["atoms"])
        write_run(h, nh, {"all": host}, {"all": uniform(nh)}, fermi=2.3, nelec=8)
        st, hs = S.defect_states(d, self.defect), S.defect_states(h, self.ref)
        self.assertEqual(st["version"], S.VERSION)
        self.assertEqual(len(st["far"]["atoms"]), self.nat - 9)              # not the 3 + 6 of the two shells
        self.assertEqual(len(hs["far"]["atoms"]), nh)
        a = S.align_levels(st, hs)
        self.assertAlmostEqual(a["shift_eV"], 0.3, places=3)
        self.assertEqual(a["alignment"]["method"], "the occupied states of the atoms far from the defect")
        self.assertLess(max(abs(v) for v in a["alignment"]["edge_check_eV"].values()), 0.1)
        self.assertEqual(a["warnings"], [])
        old = {k: v for k, v in st.items() if k != "far"}                 # a version 1 file: the bottoms
        b = S.align_levels(old, {k: v for k, v in hs.items() if k != "far"})
        self.assertTrue(any("bottom of the valence bands" in w for w in b["warnings"]))

    def test_bands_in_the_host_gap(self):
        """With a host reference, a band of the defect cell wholly inside the host's gap is a level even when it is
        not localised on the region (the second criterion); a localised one says both."""
        d, d2, h = (os.path.join(self.tmp.name, x) for x in ("d", "d2", "h"))
        nh = len(self.ref["structure"]["atoms"])
        write_run(h, nh, {"all": energies(None)}, {"all": uniform(nh)}, fermi=2.0, nelec=10)
        hs = S.defect_states(h, self.ref)
        write_run(d, self.nat, {"all": energies(1.5)}, {"all": uniform(self.nat)}, fermi=0.8, nelec=10)
        st = S.defect_states(d, self.defect)                  # band 6 at 1.5 eV, spread evenly: not localised
        self.assertEqual(st["levels"], [])
        self.assertEqual(st["localised_by"], "enrichment")    # V_N: a vacancy, its shell the three B
        self.assertAlmostEqual(st["bands"]["all"]["enrich"][5], 1.0, places=3)
        a = S.align_levels(st, hs)
        [lv] = a["levels"]
        self.assertEqual((lv["band"], lv["criteria"], lv["where"]), (6, ["host gap"], "gap"))
        row = next(r for r in a["states"]["all"] if r["band"] == 6)
        self.assertTrue(row["in_host_gap"] and not row["localised"])
        self.assertEqual(S.align_levels(st)["levels"], [])    # without the host: localisation only
        write_run(d2, self.nat, {"all": energies(1.5)}, self.localised(), fermi=0.8, nelec=10)
        st2 = S.defect_states(d2, self.defect)
        [lv] = S.align_levels(st2, hs)["levels"]
        self.assertEqual(lv["criteria"], ["localised", "host gap"])
        self.assertGreater(lv["enrichment"], 1.4)
        json.dumps(st2)

    def test_edge_check(self):
        d, h = os.path.join(self.tmp.name, "d"), os.path.join(self.tmp.name, "h")
        e = energies(1.5)
        e[:, 4] -= 0.4                                    # the valence top 0.4 eV lower in the defect cell
        write_run(d, self.nat, {"all": e}, self.localised(), fermi=0.8, nelec=10)
        nh = len(self.ref["structure"]["atoms"])
        write_run(h, nh, {"all": energies(None)}, {"all": uniform(nh)}, fermi=2.0, nelec=10)
        a = S.align_levels(S.defect_states(d, self.defect), S.defect_states(h, self.ref))
        self.assertEqual(a["warnings"], [])
        self.assertTrue(any("valence top is -0.3" in n for n in a["notes"]))      # a note, not a warning


class Frontier(unittest.TestCase):
    """The highest occupied / lowest empty state: a partly filled band means no gap (silicon vacancy, q = 0, in the
    64-atom example: band 126 with 1.38 of 2 electrons over 0.79 eV gave "highest occupied +0.56, lowest empty +0.20,
    gap -0.35 eV" before)."""
    def test_insulator(self):
        bands = {"up": {"min": [-3.0, -1.2, 0.7], "max": [-2.0, -1.0, 1.1], "occ": [1.0, 0.99, 0.0]}}
        fr = S.frontier(bands)
        self.assertEqual((fr["homo_eV"], fr["lumo_eV"], fr["gap_eV"]), (-1.0, 0.7, 1.7))
        self.assertEqual((fr["homo"]["band"], fr["lumo"]["band"]), (2, 3))
        self.assertNotIn("no_gap", fr)
        self.assertNotIn("partly_filled", fr)

    def test_partly_filled_band(self):
        # bands 125 (filled), 126 (0.69: partly filled, wide), 127 and 128 (empty) - the Si V numbers, from the VBM
        bands = {"none": {"min": [-1.0, -0.23, 0.20, 0.35], "max": [0.0, 0.56, 0.56, 0.60],
                          "occ": [1.0, 0.69, 0.0, 0.0]}}
        fr = S.frontier(bands)
        self.assertTrue(fr["no_gap"])
        self.assertEqual(fr["gap_eV"], 0.0)
        self.assertEqual(fr["partly_filled"], [{"band": 2, "channel": "none", "occupation": 0.69}])
        self.assertEqual((fr["homo"]["band"], fr["lumo"]["band"]), (1, 3))     # the partly filled band sets neither
        self.assertLessEqual(fr["homo_eV"], fr["lumo_eV"])

    def test_overlapping_bands(self):
        fr = S.frontier({"up": {"min": [-1.0, 0.1], "max": [0.3, 0.9], "occ": [1.0, 0.0]}})
        self.assertTrue(fr["no_gap"])
        self.assertEqual(fr["gap_eV"], 0.0)


    def test_band_below_fermi_smeared(self):
        # a vacancy band (spin up, eV from E_F) 0.025 eV below E_F along the whole path: cold smearing of 0.136 eV
        # leaves it partly occupied; it is filled, and the path gap is 0.31 eV
        bands = {"up": {"min": [-0.48, -0.13, 0.285], "max": [-0.30, -0.025, 0.40], "occ": [0.99, 0.719, 0.0]},
                 "down": {"min": [-0.48, -0.13, 0.285], "max": [-0.30, -0.025, 0.40], "occ": [0.99, 0.718, 0.0]}}
        fr = S.frontier(bands, {"fermi": 0.0})
        self.assertNotIn("no_gap", fr)
        self.assertNotIn("partly_filled", fr)
        self.assertEqual((fr["homo_eV"], fr["lumo_eV"], fr["gap_eV"]), (-0.025, 0.285, 0.31))
        self.assertEqual(fr["homo"]["band"], 2)
        self.assertEqual([(x["band"], x["channel"], x["side"]) for x in fr["smeared"]], [(2, "up", "below"),
                                                                                         (2, "down", "below")])
        self.assertTrue(S.frontier(bands)["no_gap"])                    # without E_F: the occupations alone
        # per channel E_F: above the up band's top, below the down band's
        fr = S.frontier(bands, {"up": 0.0, "down": -0.05})
        self.assertEqual(fr["partly_filled"], [{"band": 2, "channel": "down", "occupation": 0.718}])

    def test_band_above_fermi_smeared(self):
        fr = S.frontier({"none": {"min": [-1.0, 0.01], "max": [-0.2, 0.4], "occ": [1.0, 0.2]}}, 0.0)
        self.assertEqual((fr["gap_eV"], fr["lumo"]["band"]), (0.21, 2))
        self.assertEqual(fr["smeared"], [{"band": 2, "channel": "none", "occupation": 0.2, "side": "above"}])

    def test_si_vacancy_band_crosses_fermi(self):
        # the Si V example (q = 0): band 126 runs from 0.44 eV below E_F to 0.36 above - still partly filled
        st = os.path.join(ROOT, "examples", "dft", "dft-def-si-v", "qe_defect_states.json")
        if not os.path.isfile(st):
            self.skipTest("no Si V example")
        d = json.load(open(st))
        fr = S.frontier(d["bands"], {"fermi": d["fermi_eV"]})
        self.assertTrue(fr["no_gap"])
        self.assertEqual([x["band"] for x in fr["partly_filled"]], [126])

    def test_10pct_without_u_states_file(self):
        # the frontier from qe_defect_states.json as written (the bands' JSON, numbered within the fixture's window)
        _, st, _ = toy_states("toy_v10_nou")
        d = json.loads(json.dumps(st))
        fr = S.frontier(d["bands"], {"fermi": d["fermi_eV"]})
        self.assertNotIn("no_gap", fr)
        self.assertEqual(fr["homo"]["band"], 16)
        self.assertEqual(fr["lumo"]["band"], 17)
        self.assertAlmostEqual(fr["gap_eV"], 0.309, places=3)
        self.assertEqual({x["band"] for x in fr["smeared"]}, {16})


class Smearing(unittest.TestCase):
    def test_functions(self):
        e = np.array([-1.0, 0.0, 1.0])
        for kind in ("mv", "gaussian", "mp", "fd"):
            o = S._occupation(e, 0.0, 0.1, kind)
            self.assertGreater(o[0], 0.99, kind)
            self.assertLess(o[2], 0.01, kind)
        self.assertAlmostEqual(float(S._occupation(np.array([0.0]), 0.0, 0.1, "gaussian")[0]), 0.5)
        # cold smearing of 0.27 eV (0.02 Ry): a level 0.25 eV below E_F is full (D-2 pilot, hBN C_B spin up)
        self.assertGreater(float(S._occupation(np.array([-0.252]), 0.0, 0.02 * S.RY_EV, "mv")[0]), 0.99)
        self.assertLess(float(S._occupation(np.array([0.62]), 0.0, 0.02 * S.RY_EV, "mv")[0]), 0.001)


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class MomentsStep(unittest.TestCase):
    """The runner's projwfc.x on the SCF for a spin-polarised defect (stand-in programs; the hBN example's files,
    with its projections used for both spins)."""
    def setUp(self):
        import shutil
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lib = PseudoLibrary([make_library(os.path.join(self.tmp.name, "pseudo"))])
        self.data = os.path.join(self.tmp.name, "data")
        shutil.copytree(HBN, self.data)
        shutil.copyfile(os.path.join(self.data, "qe_projwfc_up"), os.path.join(self.data, "qe_projwfc_down"))
        r = copy.deepcopy(Q.load_template("hbn"))
        r["spin"] = "collinear"
        r["species"] = {k: dict(v, starting_magnetization=0.3) if isinstance(v, dict) else v
                        for k, v in (r["species"].items() if isinstance(r["species"], dict) else [])} or r["species"]
        r["defect"] = {"label": "test", "atoms": [1], "shells": [], "vacancies": []}
        r["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
        self.recipe = r

    def run_it(self, mode="", **kw):
        env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=self.data, FAKE_QE_DELAY="0.002")
        return R.run_recipe(self.recipe, os.path.join(self.tmp.name, "job" + mode), self.lib, programs=PROGRAMS,
                            env=env, launcher=[], poll_s=0.02, prefix="hbn", **kw)

    def test_lowdin_moments(self):
        n, _ = Q.normalize(self.recipe)
        self.assertTrue(R.wants_moments(n))
        self.assertFalse(R.wants_moments(dict(n, spin="none")))
        self.assertFalse(R.wants_moments(dict(n, defect={"reference": True})))
        res = self.run_it()
        self.assertEqual(list(res.summary["steps"])[:3], ["scf", "moments", "bands"])
        st = json.load(open(res.files[R.DEFECT_FILE]))
        self.assertEqual(st["moments"]["method"], "lowdin")
        self.assertEqual(st["moments"]["sites"][0], {"atom": 1, "element": "B", "where": "defect", "moment": 0.6})
        self.assertEqual(st["moments"]["region"], 0.6)
        inp = open(os.path.join(res.workdir, R.MOMENTS_STEP[2])).read()
        self.assertIn("filproj = 'qe_momproj'", inp)
        self.assertIn("filpdos = 'qe_mompdos'", inp)
        self.assertFalse([f for f in os.listdir(res.workdir) if f.startswith(("qe_momproj.", "qe_mompdos."))])

    def test_failure_is_not_fatal(self):
        res = self.run_it("momfail")
        self.assertTrue(any(w.startswith("moments per atom: projwfc.x on the SCF failed") for w in res.summary["warnings"]))
        st = json.load(open(res.files[R.DEFECT_FILE]))
        self.assertNotEqual(st["moments"].get("method"), "lowdin")       # (the stand-in's bands have one spin)

    def test_a_stalled_moments_step_is_not_fatal(self):
        res = self.run_it("momstall", stall_s=2.0)                     # Si V+ 215 atoms: projwfc.x hung once
        self.assertTrue(any("stopped making progress" in w and "went on without it" in w
                            for w in res.summary["warnings"]))
        self.assertIn("bands", res.summary["steps"])


class DosGroups(unittest.TestCase):
    def test_groups(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        e = np.linspace(-5, 5, 11)
        with open(os.path.join(tmp.name, "qe_dos.pdos_tot"), "w") as fh:
            fh.write("#  E (eV)  dos(E)  pdos(E)\n" + "\n".join(f"{x:.3f} 1.0 1.0" for x in e))
        for a, val in ((1, 0.5), (2, 0.25), (3, 0.125)):
            with open(os.path.join(tmp.name, f"qe_dos.pdos_atm#{a}(B)_wfc#1(s)"), "w") as fh:
                fh.write("#  E (eV)  ldos(E)  pdos(E)\n" + "\n".join(f"{x:.3f} {val} {val}" for x in e))
        dos = QR.read_pdos(tmp.name, "qe_dos", groups={"defect": [1], "shell 1": [2, 3], "none": []})
        g = {x["name"]: x for x in dos["groups"]}
        self.assertEqual(set(g), {"defect", "shell 1"})
        self.assertEqual(g["shell 1"]["dos"][0], 0.375)
        self.assertEqual(g["defect"]["atoms"], [1])
        self.assertNotIn("groups", QR.read_pdos(tmp.name, "qe_dos"))


@unittest.skipUnless(os.path.isfile(os.path.join(HBN, "qe_bands.xml")), "needs examples/skfitter/hbn-valley")
class Run(unittest.TestCase):
    def test_run_writes_states(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
        r = copy.deepcopy(Q.load_template("hbn"))
        r["defect"] = {"label": "test", "atoms": [1], "shells": [[2]], "vacancies": []}
        r["dos"] = True
        env = dict(os.environ, FAKE_QE="", FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.002")
        res = R.run_recipe(r, os.path.join(tmp.name, "job"), lib, programs=PROGRAMS, env=env, launcher=[],
                           poll_s=0.02, prefix="hbn")
        self.assertIn(R.DEFECT_FILE, res.files)
        st = json.load(open(res.files[R.DEFECT_FILE]))
        self.assertEqual(st["format"], S.FORMAT)
        self.assertEqual(res.summary["defect_states"]["label"], "test")
        self.assertEqual(st["region"]["shell1"], [2])
        dos = json.load(open(res.files[R.DOS_FILE]))
        self.assertEqual([g["name"] for g in dos["groups"]], ["defect", "shell 1"])


if __name__ == "__main__":
    unittest.main()
