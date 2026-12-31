# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phonons by finite displacements (P4 part 1, claude/dft-phonons-plan.md), the recipe part: the phonons block with
method finite_displacement, the supercell (given, or the smallest whose atoms are supercell_min_length from their
images), phonopy's displacements (with the magnetic moments), the displaced supercells' recipes, the LO-TO term
(decision D6: auto / off / given), the checks and the size."""
import copy
import math
import os
import sys
import tempfile

import pytest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_phonopy as FD
from prayoga_dft.qe_library import PseudoLibrary

pytest.importorskip("phonopy")
sys.path.insert(0, os.path.join(_paths.ROOT, "tools", "dft_pilot"))
import run_phonon_examples as RP  # noqa: E402
import run_uv_examples as RU  # noqa: E402

A_SI = 2.7155


def si(**ph):
    r = copy.deepcopy(RP.recipes()["ph_si"][1])                 # fixed occupations, SCF 8^3, conv_thr 1e-12
    r["phonons"] = {"method": "finite_displacement", **ph}
    return r


def codes(recipe, lib=None, level=None):
    return {i.code: i for i in Q.check_recipe(recipe, lib) if level is None or i.level == level}


@pytest.fixture(scope="module")
def lib():
    from _qe_fixtures import upf_text
    tmp = tempfile.TemporaryDirectory()
    d = make_library(os.path.join(tmp.name, "pseudo"))
    with open(os.path.join(d, "Si.pbe-n-rrkjus_psl.1.0.0.UPF"), "w") as fh:           # dft-si's file (a stand-in)
        fh.write(upf_text("Si", "US", "scalar", 4.0, 30.0, 240.0, [("3S", 0), ("3P", 1)]))
    yield PseudoLibrary([d])
    tmp.cleanup()


def test_the_block_and_its_defaults():
    n, issues = Q.normalize(si())
    assert not Q.errors(issues)
    ph = n["phonons"]
    assert ph["method"] == "finite_displacement" and ph["supercell"] is None and ph["supercell_min_length"] == 10.0
    assert ph["displacement"] == 0.01 and ph["nac"] == {"mode": "auto", "epsilon": None, "born": None}
    assert ph["qmesh"] is None and ph["tr2_ph"] is None and ph["dos"] == {"mesh": None, "deltaE": 1.0}
    assert Q.normalize(si(supercell=[2, 2, 2]))[0]["phonons"]["supercell"] == [[2, 0, 0], [0, 2, 0], [0, 0, 2]]
    m = [[-1, 1, 1], [1, -1, 1], [1, 1, -1]]
    assert Q.normalize(si(supercell=m))[0]["phonons"]["supercell"] == m
    given = {"epsilon": [[13.6, 0, 0], [0, 13.6, 0], [0, 0, 13.6]], "born": [[[0, 0, 0]] * 3, [[0, 0, 0]] * 3]}
    assert Q.normalize(si(nac=given))[0]["phonons"]["nac"]["mode"] == "given"
    assert Q.normalize(si(nac="off"))[0]["phonons"]["nac"]["mode"] == "off"


@pytest.mark.parametrize("ph, code, words", [
    ({"supercell": [[1, 0, 0], [0, 1, 0], [1, 0, 0]]}, "phonons.supercell", "determinant 0"),
    ({"supercell": [2, 2]}, "phonons.supercell", "three whole numbers"),
    ({"supercell": [2, 2, 2], "supercell_min_length": 12}, "phonons.supercell", "not both"),
    ({"supercell_min_length": 1}, "phonons.supercell_min_length", "from 3 to 40"),
    ({"displacement": 0.2}, "phonons.displacement", "from 0.002 to 0.05"),
    ({"nac": {"epsilon": [[1, 0], [0, 1]]}}, "phonons.nac.epsilon", "3 x 3"),
    ({"nac": "maybe"}, "phonons.nac", "auto, off"),
    ({"qmesh": [2, 2, 2]}, "phonons.method_field", "qmesh is for method dfpt"),
    ({"tr2_ph": 1e-14}, "phonons.method_field", "tr2_ph is for method dfpt"),
])
def test_what_the_block_refuses(ph, code, words):
    issues = Q.errors(Q.normalize(si(**ph))[1])
    hit = [i for i in issues if i.code == code]
    assert hit and words in hit[0].message, [(i.code, i.message) for i in issues]


def test_a_dfpt_block_refuses_the_displacement_fields():
    r = si()
    r["phonons"] = {"method": "dfpt", "supercell": [2, 2, 2]}
    assert "supercell is for method finite_displacement" in Q.errors(Q.normalize(r)[1])[0].message


def test_the_supercell_is_the_smallest_with_atoms_10_angstrom_from_their_images():
    """Among the supercells within 25 % of the smallest that reaches 10 Angstrom, the one with the most labelled points
    of the path on its q-grid. fcc Si: 3 x 3 x 3 (54 atoms, 11.5 Angstrom) has neither X nor L on its grid (fd_si on
    the stack: X TA 12 % low); 2 x 2 x 2 of the cubic cell (64 atoms, 10.9) has G, X, W and L. MgO 4 x 4 x 4 (128;
    3 x 3 x 3: 8.9 Angstrom); bcc Fe 4 x 4 x 4 of the cubic cell (128 atoms: G, H, N, P; 5 x 5 x 5 of the cell, 125,
    has none but G); a 2D layer: 1 along vacuum. supercell_min_length 7: Si's cubic cell (8 atoms, 5.4) is too short,
    2 x 2 x 2 (16, 7.7) fits."""
    n = Q.normalize(si())[0]
    conv = [[-1, 1, 1], [1, -1, 1], [1, 1, -1]]
    assert FD.conventional_matrix(n) == conv
    assert FD.supercell_matrix(n) == [[2 * x for x in r] for r in conv]
    labels = FD.labelled_points(n)
    assert FD.exact_points([[3, 0, 0], [0, 3, 0], [0, 0, 3]], labels) == ["G"]
    assert FD.exact_points(FD.supercell_matrix(n), labels) == ["G", "X", "W", "L"]
    assert FD.describe_matrix(n, FD.supercell_matrix(n)) == "2 x 2 x 2 of the conventional cell"
    assert FD.shortest_image(Q.cell_vectors(n["structure"]["lattice"]) * 3) == pytest.approx(3 * A_SI * math.sqrt(2))
    for seed, want in (("ph_mgo", [[4, 0, 0], [0, 4, 0], [0, 0, 4]]), ("ph_fe", [[0, 4, 4], [4, 0, 4], [4, 4, 0]])):
        r = copy.deepcopy(RP.recipes()[seed][1])
        r["phonons"] = {"method": "finite_displacement"}
        assert FD.supercell_matrix(Q.normalize(r)[0]) == want, seed
    assert FD.supercell_matrix(Q.normalize(si(supercell_min_length=7))[0]) == [[2, 0, 0], [0, 2, 0], [0, 0, 2]]
    h = copy.deepcopy(Q.load_template("hbn"))
    h["phonons"] = {"method": "finite_displacement"}
    m = FD.supercell_matrix(Q.normalize(h)[0])
    assert m[2] == [0, 0, 1] and m[0][0] == m[1][1] >= 4


def test_displacements_and_their_supercells():
    """Si 3 x 3 x 3: one displacement (symmetry gives the rest); each supercell a recipe of its own - the atoms
    repeated with one moved by 0.01 Angstrom, k-mesh 3 x 3 x 3 for the cell's 8 x 8 x 8, conv_thr x 27, forces on."""
    r = si(supercell=[3, 3, 3])
    n = Q.normalize(r)[0]
    d = FD.displacements(n)
    assert d["atoms"] == 54 and d["cells"] == 27 and len(d["displacements"]) == 1
    v = d["displacements"][0]["vector"]
    assert math.sqrt(sum(x * x for x in v)) == pytest.approx(0.01)
    rows = FD.supercell_recipes(r, n)
    assert len(rows) == 1 and rows[0]["index"] == 1
    sc = rows[0]["recipe"]
    ns, issues = Q.normalize(sc)
    assert not Q.errors(issues), [i.message for i in Q.errors(issues)]
    assert len(ns["structure"]["atoms"]) == 54 and sc["scf"]["kmesh"] == [3, 3, 3]
    assert sc["electrons"]["conv_thr"] == pytest.approx(27e-12) and sc["extra"]["control"]["tprnfor"] is True
    assert "phonons" not in sc and "relax" not in sc and sc["name"].endswith("supercell 1 of 1")
    ideal = FD.phonopy_object(n).supercell.positions             # the supercell without the displacement
    for j, at in enumerate(sc["structure"]["atoms"]):
        want = [p + (v[k] if j == rows[0]["atom"] else 0.0) for k, p in enumerate(ideal[j])]
        assert at[1:] == pytest.approx(want, abs=1e-8), j        # one atom moved, by the displacement
    assert not Q.errors(Q.check_recipe(sc))


def test_a_magnet_keeps_its_labels_and_moments():
    """NiO with U+V (the AFM cell, Ni1 up and Ni2 down; ph.x refuses U+V): the moments go to phonopy; every supercell
    atom keeps its label, so the spin and U go with it."""
    r = copy.deepcopy(RU.recipes()["nio_u"][1])
    r.pop("relax", None)
    r["phonons"] = {"method": "finite_displacement", "supercell": [2, 2, 2]}
    n = Q.normalize(r)[0]
    assert FD.magnetic_moments(n) == [0.5, -0.5, 0.0, 0.0]
    rows = FD.supercell_recipes(r, n)
    labels = [a[0] for a in rows[0]["recipe"]["structure"]["atoms"]]
    assert labels.count("Ni1") == labels.count("Ni2") == 8 and len(labels) == 32
    assert rows[0]["recipe"]["hubbard"] == r["hubbard"] and rows[0]["recipe"]["spin"] == "collinear"
    dfpt = copy.deepcopy(r)
    dfpt["phonons"] = {"method": "dfpt", "qmesh": [2, 2, 2]}
    assert "phonons.hubbard_projector" in codes(dfpt, level="error")             # ph.x refuses it
    assert "phonons.hubbard_projector" not in codes(r, level="error")            # finite displacements take it


def test_the_lo_to_term(lib):
    """D6: auto - a DFPT run at Gamma for an insulator ph.x can do; off for a metal; off with a warning when ph.x
    cannot do the insulator's Gamma point; given."""
    n = Q.normalize(si())[0]
    assert FD.nac_plan(n, lib)["mode"] == "dfpt"
    metal = si()
    metal["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
    assert FD.nac_plan(Q.normalize(metal)[0])["mode"] == "off"
    hyb = si()
    hyb["extra"] = {"system": {"input_dft": "pbe0"}}
    plan = FD.nac_plan(Q.normalize(hyb)[0])
    assert plan["mode"] == "off" and "ph.x cannot do this recipe's Gamma point" in plan["reason"]
    assert "no LO-TO splitting" in codes(hyb, level="warning")["phonons.nac_missing"].message
    given = si(nac={"epsilon": [[13.6, 0, 0], [0, 13.6, 0], [0, 0, 13.6]],
                    "born": [[[0.2, 0, 0], [0, 0.2, 0], [0, 0, 0.2]]] * 2})
    assert FD.nac_plan(Q.normalize(given)[0])["mode"] == "given"
    assert "add up to 0.40" in codes(given, level="warning")["phonons.nac.neutrality"].message
    wrong = si(nac={"epsilon": [[13.6, 0, 0], [0, 13.6, 0], [0, 0, 13.6]], "born": [[[0, 0, 0]] * 3]})
    assert "one per atom (2)" in codes(wrong, level="error")["phonons.nac.born"].message


def test_the_checks_and_the_size(lib, monkeypatch):
    c = codes(si(), lib)
    assert ("supercell 2 x 2 x 2 of the conventional cell: 64 atoms, 10.9 Angstrom to the nearest image; on its q-grid: "
            "G, X, W, L, interpolated: K, U; 1 displaced supercell(s)") in c["phonons.supercell"].message
    assert not codes(si(), lib, "error")
    monkeypatch.setattr(FD, "RUNS", False)                      # runs switched off: refused at Check time
    assert "phonons.fd_runs" in codes(si(), lib, "error")
    assert "phonons.supercell_short" in codes(si(supercell=[1, 1, 1]), lib, "warning")
    rel = si()
    rel["relax"] = {"forc_conv_thr": 1e-5}
    assert "phonons.relax_fd" in codes(rel, lib, "error")
    loose = si()
    loose["electrons"]["conv_thr"] = 1e-9
    assert "per atom" in codes(loose, lib, "warning")["phonons.conv_thr"].message
    h = copy.deepcopy(Q.load_template("hbn"))
    h["phonons"] = {"method": "finite_displacement", "supercell": [2, 2, 2]}
    assert "along axis 3, which has vacuum" in codes(h, lib, "error")["phonons.supercell_vacuum"].message
    s3 = si(supercell=[3, 3, 3])                                # fd_si on the stack: 279.8 s on 4 processes
    est = FD.estimate(Q.normalize(s3)[0], s3, lib, nprocs=4)
    assert est["atoms"] == 54 and est["displacements"] == 1 and est["kmesh"] == [3, 3, 3]
    assert est["seconds_each"] == pytest.approx(279.8, rel=0.10) and est["seconds"] == pytest.approx(est["seconds_each"])


def test_without_phonopy_the_check_says_so(monkeypatch):
    import builtins
    real = builtins.__import__

    def no_phonopy(name, *a, **k):
        if name == "phonopy" or name.startswith("phonopy."):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_phonopy)
    assert "phonopy is not installed here" in codes(si(), level="error")["phonons.phonopy"].message


def nio_fd(**ph):
    r = copy.deepcopy(RU.recipes()["nio_uv"][1])                # dft-nio-uv: the 4-atom AFM cell, U+V, smearing
    r.pop("relax", None)
    r["phonons"] = {"method": "finite_displacement", **ph}
    return r


def test_an_afm_cell_gets_the_crystals_cubic_supercell():
    """NiO's AFM cell (4 atoms): 2 x 2 x 2 of it reaches only 5.9 Angstrom; the crystal's cubic cell without the
    magnetic labels, 2 x 2 x 2 (64 atoms, 8.35 Angstrom), keeps the AFM order and has G, X, W, L on its q-grid."""
    import numpy as np
    n = Q.normalize(nio_fd(supercell_min_length=8))[0]
    c = FD.supercell_choice(n)
    assert c["matrix"] == RP.NIO_CUBIC_222 and not c["given"]
    assert FD.describe_matrix(n, c["matrix"]) == "2 x 2 x 2 of the conventional cell"
    ph = FD.phonopy_object(n, c["matrix"])                      # rows here, columns in phonopy: the cubic box
    assert len(ph.supercell.numbers) == 64
    assert np.allclose(np.abs(ph.supercell.cell), np.eye(3) * 4 * 2.0885, atol=1e-6)
    cell = Q.cell_vectors(n["structure"]["lattice"])
    assert FD.shortest_image(np.asarray(c["matrix"]) @ cell) == pytest.approx(8.354, abs=1e-3)
    assert FD.exact_points(c["matrix"], FD.labelled_points(n)) == ["G", "X", "W", "L"]
    assert FD.shortest_image(np.asarray([[2, 0, 0], [0, 2, 0], [0, 0, 2]]) @ cell) == pytest.approx(5.907, abs=1e-3)
    from collections import Counter                            # the AFM order kept: both Ni labels, 16 of each
    first = FD.supercell_recipes(nio_fd(supercell=c["matrix"]), n, c["matrix"])[0]["recipe"]
    assert Counter(a[0] if isinstance(a, list) else a["species"] for a in first["structure"]["atoms"]) == \
        {"Ni1": 16, "Ni2": 16, "O": 32}
    rec = RP.comparison_recipes()["fd_nio_uv"][1]               # the example: this supercell and the cited LO-TO term
    assert rec["phonons"]["supercell"] == RP.NIO_CUBIC_222
    nn = Q.normalize(rec)[0]
    assert FD.nac_plan(nn)["mode"] == "given" and nn["phonons"]["nac"]["born"][2][0][0] == -RP.NIO_NAC["z"]


def test_a_smeared_insulator_is_not_a_metal():
    """Smearing with an SCF gap (gap_evidence) is an insulator smeared for its SCF: the LO-TO term is missing because
    of the method (ph.x's electric field needs fixed occupations; no Hubbard V in ph.x), not because it is a metal."""
    n = Q.normalize(nio_fd(supercell_min_length=8))[0]
    plain = FD.nac_plan(n)
    assert plain["mode"] == "off" and "no SCF of this structure showing a gap" in plain["reason"]
    gapped = FD.nac_plan(n, gap={"gap_eV": 3.1, "run": "j1", "name": "dft-nio-uv"})
    assert gapped["mode"] == "off" and gapped["insulator"]
    assert gapped["reason"].startswith("missing because of the method: an insulator (run dft-nio-uv's SCF: a gap of "
                                       "3.10 eV")
    assert "no Hubbard V in ph.x" in gapped["reason"] and "give nac" in gapped["reason"]
    metal = FD.nac_plan(n, gap={"gap_eV": 0.0, "run": "j2"})    # bands crossing the Fermi level: a metal
    assert metal["mode"] == "off" and not metal.get("insulator")
    s = si()
    s["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
    p = FD.nac_plan(Q.normalize(s)[0], gap={"gap_eV": 0.6})
    assert "electric field (epsilon_inf, the Born charges) needs fixed occupations" in p["reason"]
    assert "Hubbard V" not in p["reason"]


def test_the_supercell_factors_go_by_the_pseudopotential_type(lib):
    """Memory and SCF time of a displaced supercell by pseudopotential type: ultrasoft x3.15 / 0.456, PAW x1.5 /
    0.30 (fd_si and fd_mgo on the stack), norm-conserving x2.4 / 0.456; a mix or an unknown file: the largest."""
    assert FD.supercell_factors("US") == {"memory": 3.15, "scf": 0.456, "kind": "US"}
    assert FD.supercell_factors("PAW") == {"memory": 1.5, "scf": 0.30, "kind": "PAW"}
    assert FD.supercell_factors(None) == {"memory": 3.15, "scf": 0.456, "kind": None}
    n = Q.normalize(si())[0]
    assert FD.pseudo_kind(n, lib) == "US" and FD.pseudo_kind(n, None) is None
    size = Q.estimate_size(FD.supercell_recipes(si(), n)[0]["recipe"], lib)
    need = Q.memory_need(size, 4)
    us, paw = FD.supercell_memory(size, 4, "US"), FD.supercell_memory(size, 4, "PAW")
    assert us["arrays_mb"] == pytest.approx(need["arrays_mb"] * 3.15, abs=0.2) and us["factor"] == 3.15
    assert paw["arrays_mb"] == pytest.approx(need["arrays_mb"] * 1.5, abs=0.2)
    # the stack's 64-atom supercells (the real files' arrays): the Check stays above pw.x's own estimate
    for arrays_gb, pw_gb, kind in ((1.40, 4.18, "US"), (1.35, 1.94, "PAW")):
        assert 1.0 < arrays_gb * FD.SUPERCELL_MEMORY_FACTORS[kind] / pw_gb < 1.1


def test_a_hubbard_supercell_over_the_builds_natx():
    """QE's HUBBARD card holds natx atoms (QE's own 50; this image's 256): a U+V supercell over it is refused with
    the largest that fits, and a Hubbard cell over it too."""
    rec = RP.comparison_recipes()["fd_nio_uv"][1]               # 64 atoms
    assert "phonons.natx" not in codes(rec, level="error")      # the image's 256
    errs = {i.code: i for i in Q.check_recipe(rec, None, {"qe_natx": 50}) if i.level == "error"}
    msg = errs["phonons.natx"].message
    assert msg.startswith("the supercell has 64 atoms with a HUBBARD card: this server's Quantum ESPRESSO is compiled "
                          "for at most 50")
    assert "the largest that fits: 2 x 2 x 2 (phonons.supercell: [[2, 0, 0], [0, 2, 0], [0, 0, 2]]), 32 atoms, 5.9" in msg
    big = FD.largest_supercell(Q.normalize(rec)[0], 50)
    assert big["atoms"] == 32 and big["reach"] == pytest.approx(5.907, abs=1e-3)
    assert FD.largest_supercell(Q.normalize(rec)[0], 3) is None
    cell = nio_fd(supercell=[1, 1, 1])
    assert "hubbard.natx" in {i.code for i in Q.check_recipe(cell, None, {"qe_natx": 2}) if i.level == "error"}
    plain = si(supercell=[3, 3, 3])                             # no HUBBARD card: no limit
    assert "phonons.natx" not in {i.code for i in Q.check_recipe(plain, None, {"qe_natx": 50})}


def test_the_runner_reads_the_builds_natx(tmp_path):
    """The runner refuses a recipe over the QE build's natx (qe-limits.json beside pw.x's bin/) before pw.x starts."""
    import json
    import prayoga_dft.qe_run as R
    bindir = tmp_path / "qe" / "bin"
    doc = tmp_path / "qe" / "share" / "doc" / "prayoga"
    bindir.mkdir(parents=True)
    doc.mkdir(parents=True)
    pw = bindir / "pw.x"
    pw.write_text("#!/bin/sh\nexit 1\n")
    pw.chmod(0o755)
    assert R.compiled_limits([str(pw)]) == {}
    (doc / "qe-limits.json").write_text(json.dumps({"natx": 2, "source": "test"}))
    assert R.compiled_limits([str(pw)])["natx"] == 2
    with pytest.raises(Q.RecipeError) as e:
        R.run_recipe(nio_fd(supercell=[1, 1, 1]), str(tmp_path / "run"), None, programs={"pw.x": [str(pw)]})
    assert any(i.code == "hubbard.natx" and "at most 2" in i.message for i in e.value.issues)


def test_pools_and_the_hubbard_time(lib):
    """k-point pools for a displaced supercell's SCF: the largest divisor of the processes up to the k-points with
    at least POOL_MIN_PROCS a pool, within the memory (each pool its own grids and work arrays); a HUBBARD card's SCF
    x SUPERCELL_HUBBARD_FACTOR (fd_nio_uv: 8 h 20 min against 102.5 min)."""
    size = {"kpoints_scf_irr": 24, "memory_parts": {"wavefunctions": 100.0, "projectors": 50.0, "dense_grid": 200.0,
                                                    "all_kpoints": 1000.0, "work_space": 150.0,
                                                    "starting_wavefunctions": 50.0, "augmentation": 400.0,
                                                    "diagonaliser": "david", "david_ndim": 2,
                                                    "paw_or_ultrasoft": True, "tqr": False}}
    one = FD.supercell_memory(size, 24, "US", 1)
    three = FD.supercell_memory(size, 24, "US", 3)
    assert one["arrays_mb"] == pytest.approx(1750 * 3.15, abs=0.1)
    assert three["arrays_mb"] == pytest.approx((3 * 750 + 1000) * 3.15, abs=0.1) and three["pools"] == 3
    assert FD.supercell_pools(size, 24, "US") == 6                     # 24 / 6 = 4 processes a pool
    assert FD.supercell_pools(size, 4, "US") == 1                      # too few processes to split
    assert FD.supercell_pools({**size, "kpoints_scf_irr": 2}, 24, "US") == 2
    cap = FD.supercell_memory(size, 24, "US", 3)["total_mb"] * 1.2 + 1
    assert FD.supercell_pools(size, 24, "US", cap) == 3                # 4 and 6 pools would not fit
    n = Q.normalize(si(supercell=[3, 3, 3]))[0]
    base = FD.estimate(n, si(supercell=[3, 3, 3]), lib, nprocs=4)["seconds_each"]
    hub = copy.deepcopy(n)
    hub["hubbard"] = {"projector": "ortho-atomic", "u": {"Si-3p": 1.0}}
    assert FD.estimate(hub, si(supercell=[3, 3, 3]), lib, nprocs=4)["seconds_each"] == pytest.approx(
        base * FD.SUPERCELL_HUBBARD_FACTOR)
