# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The Wannier engine (prayoga_wannier, W1): recipe and checks, the .win and the k-mesh against Wannier90's tutorial
inputs, the nscf / pw2wannier90 inputs, interface-file headers, the .wout reader, the quality report - and, where the
programs are installed, route B (wannier90.x on the tutorial's interface files, against its benchmark), a restart
from the .chk, and route A (Quantum ESPRESSO + Wannier90 end to end; PRAYOGA_WANNIER_PSEUDO: a folder with
Si.pbe-n-van.UPF, e.g. Wannier90's pseudo/).

Data: tests/data/wannier90_examples (Wannier90 3.1.0 examples and test-suite, GPL-2.0; README there).
"""
import gzip
import os
import shutil

import numpy as np
import pytest

import _paths  # noqa: F401

from prayoga_wannier import files as F
from prayoga_wannier import kmesh as K
from prayoga_wannier import qe as QI
from prayoga_wannier import recipe as RC
from prayoga_wannier.quality import band_error, centre_offsets, locality, shortest_bond
from prayoga_wannier.win import parse_win_block, parse_win_keywords, write_win

DATA = os.path.join(_paths.ROOT, "tests", "data", "wannier90_examples")
BOHR = 0.529177210903


def text(name):
    p = os.path.join(DATA, name)
    if name.endswith(".gz"):
        return gzip.open(p, "rt").read()
    return open(p, encoding="utf-8").read()


def fnum(s: str) -> float:
    return float(str(s).lower().replace("d", "e"))


def recipe(**kw):
    r = {"format": RC.FORMAT, "version": 1, "seed": "si", "source": {"upload": True}, "mesh": [4, 4, 4],
         "projections": {"Si": ["sp3"]}, "num_bands": 12, "windows": {"outer": [-15.0, 17.0], "frozen": [-15.0, 6.4]}}
    r.update(kw)
    return r


def structure_from_win(win_text):
    from prayoga_tb.wannier90 import parse_win
    g = parse_win(win_text)
    frac = g["cart"] @ np.linalg.inv(g["lattice"])
    return {"lattice": g["lattice"], "species": g["species"], "frac": frac, "cart": g["cart"]}


# == k-mesh ========================================================================================================
def test_mesh_is_kmesh_pl_order():
    k = K.full_mesh([4, 4, 4])
    assert k.shape == (64, 3) and np.allclose(k[1], [0, 0, 0.25]) and np.allclose(k[4], [0, 0.25, 0])
    nscf = text("ex11_silicon.nscf")
    rows = nscf.split("K_POINTS")[1].splitlines()[2:66]
    ref = np.array([[float(x) for x in r.split()[:4]] for r in rows])
    assert np.allclose(ref[:, :3], k) and np.allclose(ref[:, 3], 1 / 64)
    ours = K.nscf_kpoints([4, 4, 4]).splitlines()
    assert ours[0] == "K_POINTS crystal" and ours[1] == "64" and len(ours) == 66
    assert np.allclose([float(x) for x in ours[3].split()], [0, 0, 0.25, 0.015625])
    blk = parse_win_block(text("si11.win"), "kpoints")                  # the tutorial's .win block, kmesh.pl 'wan'
    assert np.allclose(np.array([[float(x) for x in r.split()] for r in blk]), k)
    with pytest.raises(ValueError):
        K.full_mesh([0, 1, 1])


# == recipe ========================================================================================================
def test_recipe_defaults_and_counting():
    norm, issues = RC.normalize(recipe())
    assert not RC.errors(issues)
    assert norm["iterations"] == {"disentangle": 500, "localise": 200}
    assert norm["options"] == {"use_ws_distance": True, "guiding_centres": False}
    assert RC.count_projections({"Si": ["sp3"]}, ["Si", "Si"]) == 8
    assert RC.count_projections({"Fe": ["s", "p", "d"]}, ["Fe"]) == 9
    assert RC.count_projections({"Fe": ["s", "p", "d"]}, ["Fe"], spin="spinor") == 18
    assert RC.count_projections({"C": ["pz"]}, ["C", "C"]) == 2
    assert RC.count_projections({"expert": ["f=0,0,0:s"]}, ["Si"]) is None
    assert RC.parse_band_list("1-5, 9") == [1, 2, 3, 4, 5, 9] and RC.band_list_text([1, 2, 3, 7]) == "1-3, 7"
    text_yaml = RC.dump_recipe(recipe())
    assert RC.load_recipe(text_yaml)["projections"] == {"Si": ["sp3"]}


@pytest.mark.parametrize("change, code", [
    ({"projections": {"Si": ["s*"]}}, "projections.s_star"),
    ({"projections": {"Si": ["sp7"]}}, "projections.unknown"),
    ({"projections": {"si": ["s"]}}, "projections.element"),
    ({"num_wann": 6}, "num_wann.projections"),
    ({"num_bands": 6}, "num_bands.too_few"),
    ({"windows": None}, "windows.needed"),
    ({"windows": {"outer": [-5, 5], "frozen": [-6, 1]}}, "windows.frozen_outside"),
    ({"windows": {"frozen": [-6, 1]}}, "windows.outer"),
    ({"windows": {"outer": [5, -5]}}, "windows.outer"),
    ({"mesh": [4, 4]}, "mesh"),
    ({"spin": "both"}, "spin"),
    ({"seed": "a b"}, "seed"),
    ({"source": {"zip": 1}}, "source"),
    ({"extra": {"num_wann": 3}}, "extra.own"),
    ({"extra": {"write_everything": True}}, "extra.unknown"),
    ({"iterations": {"localise": -1}}, "iterations"),
    ({"projections": {"expert": ["f=0,0,0:s"]}, "num_wann": "auto"}, "num_wann.expert"),
    ({"windos": {"outer": [-5, 5]}}, "unknown_field"),          # a misspelt field is refused, not left out
])
def test_recipe_errors(change, code):
    issues = RC.check_recipe(recipe(**change), structure={"species": ["Si", "Si"]})
    assert code in {i.code for i in RC.errors(issues)}, [i.code for i in issues]


def test_limits_and_structure():
    lim = {"wannier.max_kpoints": 216, "wannier.max_wann": 16, "wannier.max_bands": 40, "wannier.max_iterations": 1000}
    codes = {i.code for i in RC.errors(RC.check_recipe(recipe(mesh=[8, 8, 8]), structure={"species": ["Si", "Si"]},
                                                       limits=lim))}
    assert codes == {"limit.max_kpoints"}
    issues = RC.check_recipe(recipe(projections={"Si": ["sp3"], "O": ["p"]}), structure={"species": ["Si", "Si"]})
    assert "projections.no_atoms" in {i.code for i in RC.errors(issues)}
    notes = RC.check_recipe(recipe(), structure={"species": ["Si", "Si", "H"]})
    assert "projections.unused_elements" in {i.code for i in notes}
    assert not RC.errors(RC.check_recipe(recipe(spin="spinor", num_wann="auto", num_bands=24),
                                         structure={"species": ["Si", "Si"]}))


def test_window_rules_on_bands():
    ef = 6.0
    E = np.array([[-6.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 5.5, 7.0, 8.0, 9.0, 10.0]] * 4) + 0.0   # 12 bands, 4 k
    E[1, 8] = 6.395                                                     # a band right at the frozen top (6.4 abs)
    st = {"species": ["Si", "Si"]}
    r = recipe(windows={"outer": [-15.0, 11.0], "frozen": [-15.0, 0.4]})
    issues = RC.check_recipe(r, structure=st, bands={"energies": E, "efermi": ef})
    codes = {i.code for i in issues}
    assert "windows.frozen_too_many" in codes                           # 9 bands below 6.4 at k #2 > num_wann = 8
    assert "windows.frozen_cuts_band" in codes
    r = recipe(windows={"outer": [-15.0, -2.0]})
    assert "windows.outer_too_few" in {i.code for i in RC.errors(RC.check_recipe(r, structure=st,
                                                                                 bands={"energies": E, "efermi": ef}))}
    r = recipe(windows={"outer": [-15.0, 11.0], "frozen": [-15.0, -1.0]})
    assert "windows.frozen_no_fermi" in {i.code for i in RC.check_recipe(r, structure=st,
                                                                        bands={"energies": E, "efermi": ef})}
    # exclude_bands removes the lowest band from every rule
    r = recipe(exclude_bands=[1], num_bands=11, windows={"outer": [-15.0, 11.0], "frozen": [-15.0, 0.0]})
    assert not RC.errors(RC.check_recipe(r, structure=st, bands={"energies": E, "efermi": ef}))


def test_outer_window_with_bands_the_nscf_adds():
    """num_bands above the DFT run's bands (after exclude_bands): the bands the nscf adds lie above the run's highest
    band, so an outer window reaching above it is short only on what the run computed - a warning
    (windows.outer_unverified), not windows.outer_too_few. Still an error when the window ends below the computed
    bands, or when even the added bands cannot make up the shortfall."""
    ef = 6.0
    E = np.array([[0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 5.5]] * 4)          # 7 bands, 4 k; num_wann = 8 (two Si, sp3)
    st = {"species": ["Si", "Si"]}

    def codes(**kw):
        issues = RC.check_recipe(recipe(**kw), structure=st, bands={"energies": E, "efermi": ef})
        return {i.code for i in RC.errors(issues)}, {i.code for i in issues}
    # num_bands 9: two added bands; the outer window (up to 12 abs) holds all 7 computed ones and reaches above them
    err, all_ = codes(num_bands=9, windows={"outer": [-15.0, 6.0]})
    assert not err and {"windows.outer_unverified", "bands.too_few"} <= all_
    # the window ends below the highest computed band: the added bands lie above it - an error
    err, _ = codes(num_bands=9, windows={"outer": [-15.0, -1.2]})
    assert "windows.outer_too_few" in err
    # the window leaves out the two lowest bands: 5 inside, one band added - still short: an error
    err, all_ = codes(num_bands=8, windows={"outer": [-4.5, 6.0]})
    assert "windows.outer_too_few" in err and "windows.outer_unverified" not in all_
    # enough computed bands (two more above): neither
    E = np.hstack([E, np.array([[7.0, 8.0]] * 4)])
    err, all_ = codes(num_bands=9, windows={"outer": [-15.0, 6.0]})
    assert not err and "windows.outer_unverified" not in all_ and "bands.too_few" not in all_


def test_frozen_window_with_bands_the_nscf_adds():
    """A frozen top above the DFT run's highest band, with bands the nscf adds: they may land in the frozen window and
    take it past num_wann, which frozen_too_many cannot see - a warning (windows.frozen_unverified). None when the
    frozen top stays below the run's highest band, when no bands are added, or when even all added bands keep the
    frozen window within num_wann."""
    ef = 6.0
    E = np.array([[0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 5.5]] * 4)          # 7 bands, 4 k; num_wann = 8
    st = {"species": ["Si", "Si"]}

    def codes(E, **kw):
        issues = RC.check_recipe(recipe(**kw), structure=st, bands={"energies": E, "efermi": ef})
        return {i.code for i in RC.errors(issues)}, {i.code for i in issues}
    # 7 bands frozen (top 12 abs, above 5.5), 3 added: up to 10 > 8 - the warning, no error
    err, all_ = codes(E, num_bands=10, windows={"outer": [-15.0, 6.0], "frozen": [-15.0, 6.0]})
    assert not err and "windows.frozen_unverified" in all_
    # one band added: at most 8 frozen - no warning
    err, all_ = codes(E, num_bands=8, windows={"outer": [-15.0, 6.0], "frozen": [-15.0, 6.0]})
    assert "windows.frozen_unverified" not in all_
    # frozen top below the run's highest band (5.2 abs < 5.5): the added bands lie above it - no warning
    err, all_ = codes(E, num_bands=10, windows={"outer": [-15.0, 6.0], "frozen": [-15.0, -0.8]})
    assert "windows.frozen_unverified" not in all_
    # no bands added: no warning, the computed bands decide as before
    E10 = np.hstack([E, np.array([[7.0, 8.0, 9.0]] * 4)])
    err, all_ = codes(E10, num_bands=10, windows={"outer": [-15.0, 6.0], "frozen": [-15.0, 0.0]})
    assert "windows.frozen_unverified" not in all_ and "windows.frozen_too_many" not in err


def test_suggest_windows():
    E = np.array([[-5, -1, 0.5, 3.0], [-4.5, -0.8, 0.7, 2.5]], float)
    P = np.array([[0.99, 0.95, 0.5, 0.05], [0.98, 0.96, 0.4, 0.02]])
    w = RC.suggest_windows(E, P, efermi=0.0)
    assert w["outer"] == [-5.1, 0.8] and w["frozen"] == [-5.1, 0.49]
    assert RC.suggest_windows(E, np.zeros_like(P)) is None


# == the .win against the tutorial's =================================================================================
def _compare(ours: str, ref: str, keys):
    a, b = parse_win_keywords(ours), parse_win_keywords(ref)
    for k in keys:
        va, vb = a[k], b[k]
        try:
            assert np.allclose([fnum(x) for x in va.replace(",", " ").split()],
                               [fnum(x) for x in vb.replace(",", " ").split()]), k
        except ValueError:
            assert va.lower() == vb.lower(), k


def test_win_silicon_like_example03():
    ref = text("ex03_silicon.win")
    st = structure_from_win(ref)
    norm, _ = RC.normalize(recipe(iterations={"disentangle": 120, "localise": 50}, extra={"dis_mix_ratio": 1.0},
                                  windows={"outer": [-20.0, 17.0], "frozen": [-20.0, 6.4]}))
    ours = write_win(norm, st, efermi=0.0)
    _compare(ours, ref, ["num_bands", "num_wann", "dis_win_max", "dis_froz_max", "dis_num_iter", "num_iter",
                         "dis_mix_ratio", "mp_grid"])
    assert parse_win_block(ours, "projections") == ["Si:sp3"]
    o, r = structure_from_win(ours), st
    assert np.allclose(o["lattice"], r["lattice"], atol=1e-6) and np.allclose(o["cart"], r["cart"], atol=1e-6)
    kw = parse_win_keywords(ours)
    assert kw["write_hr"] == kw["write_tb"] == kw["write_xyz"] == "true" and kw["use_ws_distance"] == "true"
    assert np.allclose(np.array([[float(x) for x in r_.split()] for r_ in parse_win_block(ours, "kpoints")]),
                       K.full_mesh([4, 4, 4]))
    path = [("L", [0.5, 0.5, 0.5], "G", [0, 0, 0]), ("G", [0, 0, 0], "X", [0.5, 0, 0.5])]
    with_path = write_win(norm, st, path=path)
    assert parse_win_keywords(with_path)["bands_plot"] == "true"
    assert parse_win_block(with_path, "kpoint_path")[0].split()[0] == "L"


def test_win_copper_and_iron():
    ref = text("ex04_copper.win")                                   # Cu d + two interstitial s: expert projections
    st = structure_from_win(ref)
    norm, issues = RC.normalize({"format": RC.FORMAT, "seed": "copper", "source": {"upload": True}, "mesh": [4, 4, 4],
                                 "projections": {"expert": ["Cu:d", "f=0.25,0.25,0.25:s", "f=-0.25,-0.25,-0.25:s"]},
                                 "num_wann": 7, "num_bands": 12, "iterations": {"disentangle": 60, "localise": 200},
                                 "windows": {"outer": [-10.0, 38.0], "frozen": [-10.0, 13.0]},
                                 "extra": {"dis_mix_ratio": 1.0}})
    assert not RC.errors(issues)
    ours = write_win(norm, st)
    _compare(ours, ref, ["num_bands", "num_wann", "num_iter", "dis_win_max", "dis_froz_max", "dis_num_iter",
                         "dis_mix_ratio", "mp_grid"])
    assert parse_win_block(ours, "projections") == parse_win_block(ref, "projections")
    ref = text("ex08_iron_up.win")                                  # bcc Fe s p d (one spin channel)
    st = structure_from_win(ref)
    norm, _ = RC.normalize({"format": RC.FORMAT, "seed": "iron", "source": {"upload": True}, "mesh": [8, 8, 8],
                            "projections": {"Fe": ["s", "p", "d"]}, "num_bands": 14,
                            "iterations": {"disentangle": 500, "localise": 400},
                            "windows": {"outer": [-30.0, 70.0], "frozen": [-30.0, 30.0]},
                            "extra": {"dis_mix_ratio": 1.0}})
    ours = write_win(norm, st)
    _compare(ours, ref, ["num_bands", "num_wann", "num_iter", "dis_win_max", "dis_froz_max", "dis_num_iter",
                         "mp_grid"])
    assert parse_win_block(ours, "projections") == ["Fe:s;p;d"]
    assert np.allclose(np.array([[float(x) for x in r.split()] for r in parse_win_block(ours, "kpoints")]),
                       np.array([[float(x) for x in r.split()] for r in parse_win_block(ref, "kpoints")]))


# == QE inputs =======================================================================================================
def _scf_text():
    import prayoga_dft.qe as Q
    qrec = {"format": "prayog-qe-recipe", "version": 1, "name": "Si",
            "structure": {"lattice": {"ibrav": 0, "vectors": [[0, 2.7155, 2.7155], [2.7155, 0, 2.7155],
                                                              [2.7155, 2.7155, 0]]},
                          "positions": "crystal", "atoms": [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]]},
            "species": {"Si": {"pseudo": "Si.pbe-n-van.UPF"}}, "spin": "none",
            "cutoffs": {"ecutwfc": 25, "ecutrho": 200}, "occupations": {"kind": "fixed"}, "scf": {"kmesh": [6, 6, 6]},
            "bands": {"nbnd": 12, "path": {"units": "crystal_b", "points": [[0, 0, 0, 10, "G"], [0.5, 0, 0.5, 1, "X"]]}}}
    return Q.render_inputs(qrec, prefix="pwscf", outdir="./qe_scratch", pseudo_dir="./qe_pseudo")["scf.in"], qrec


def test_nscf_and_pw2wannier90_inputs():
    scf, qrec = _scf_text()
    n = QI.nscf_input(scf, [4, 4, 4], 12)
    assert "calculation = 'nscf'" in n and "'scf'" not in n
    for line in ("nbnd = 12", "nosym = .true.", "noinv = .true.", "diago_full_acc = .true."):
        assert line in n
    assert n.count("nbnd") == 1 and "automatic" not in n and "K_POINTS crystal\n64\n" in n
    k_lines = n.split("K_POINTS crystal\n64\n")[1].strip().splitlines()
    assert len(k_lines) == 64 and np.isclose(float(k_lines[-1].split()[3]), 1 / 64)
    assert "ATOMIC_POSITIONS" in n and n.index("ATOMIC_POSITIONS") < n.index("K_POINTS")
    assert QI.scf_settings(scf) == {"prefix": "pwscf", "outdir": "./qe_scratch"}
    p = QI.pw2wannier90_input("fe_dn", "pwscf", "dft/qe_scratch", spin_component="down")
    assert "spin_component = 'down'" in p and "seedname = 'fe_dn'" in p and "write_unk = .false." in p
    assert QI.seeds_for("fe", "collinear") == ["fe_up", "fe_dn"] and QI.seeds_for("si", "none") == ["si"]
    from prayoga_wannier.runner import qe_path, qe_structure
    st = qe_structure(qrec)
    assert st["species"] == ["Si", "Si"] and np.allclose(st["frac"][1], [0.25] * 3)
    assert qe_path(qrec) == [("G", [0.0, 0.0, 0.0], "X", [0.5, 0.0, 0.5])]


# == interface files and the .wout ===================================================================================
def test_interface_headers(tmp_path):
    files = {k: os.path.join(DATA, f"si11.{k}.gz") for k in ("amn", "mmn", "eig")}
    assert F.read_header(files["mmn"]) == {"num_bands": 12, "num_kpts": 64, "nntot": 8}
    assert F.read_header(files["amn"])["num_wann"] == 12 and F.read_header(files["eig"]) == {"num_bands": 12,
                                                                                            "num_kpts": 64}
    win = text("si11.win")
    assert F.check_interface(win, files) == []                      # select_projections: 12 projections, 4 kept
    bad = win.replace("mp_grid  =  4 4 4", "mp_grid = 4 4 2")
    assert "4 4 2" in bad and {i.code for i in F.check_interface(bad, files)} >= {"files.mmn.num_kpts"}
    no_sel = win.replace("select_projections", "! select_projections")
    assert "files.amn.num_wann" in {i.code for i in F.check_interface(no_sel, files)}
    assert "files.eig" in {i.code for i in F.check_interface(win, {"amn": files["amn"], "mmn": files["mmn"]})}


def test_wout_summary_and_progress(tmp_path):
    wout = text("si11_benchmark.wout.gz")
    s = F.parse_wout_summary(wout)
    assert s["version"] == "2.1.0" and s["finished"]          # the benchmark was made with Wannier90 2.1 and s["length_unit"] == "Bohr"
    assert np.isclose(s["omega"]["Total"], 22.738496505) and len(s["wannier"]) == 4
    assert s["converged"] and s["dis_converged"] in (True, False)
    assert s["localisation"][-1]["omega"] == pytest.approx(22.738496505, abs=1e-6)
    from prayoga_tb.wannier90 import parse_wout
    g = parse_wout(wout)                                             # bohr -> Å
    assert np.allclose(g["lattice"][0], np.array([-5.1, 0, 5.1]) * BOHR)
    assert np.allclose(np.linalg.norm(g["cart"][0]), np.linalg.norm([2.55] * 3) * BOHR)
    # progress while the file grows
    part = tmp_path / "si.wout"
    lines = wout.splitlines(keepends=True)
    cut = [i for i, ln in enumerate(lines) if "<-- CONV" in ln and ln.strip()[0].isdigit()][5] + 1
    part.write_text("".join(lines[:cut]))
    w = F.WoutWatch(str(part), 0, 100)
    f, msg = w.update()
    assert 0 < f < 0.99 and msg.startswith("localisation: iteration")


# == quality measures ================================================================================================
def test_quality_measures():
    em = np.array([[0.0, 1.0], [0.5, 1.5]])
    ed = np.array([[0.001, 1.0, 5.0], [0.5, 1.6, 6.0]])
    e = band_error(em, ed, [-1, 2])
    assert e["states"] == 4 and np.isclose(e["max"], 0.1) and band_error(em, ed, [10, 11])["max"] is None
    lat = np.array([[0, 2.7155, 2.7155], [2.7155, 0, 2.7155], [2.7155, 2.7155, 0]])
    cart = np.array([[0, 0, 0], [1.357750] * 3])
    assert np.isclose(shortest_bond(lat, cart), 2.3517, atol=1e-3)
    assert np.allclose(centre_offsets(lat, cart, [[0.678875] * 3]), 1.17585, atol=1e-4)
    tb = os.path.join(_paths.ROOT, "tests", "data", "wannier90")    # TBmodels' real Si _hr.dat (NEGF's test data)
    read = lambda n: gzip.open(os.path.join(tb, n + ".gz"), "rt").read() if n.endswith(".dat") else \
        open(os.path.join(tb, n), encoding="utf-8").read()  # noqa: E731
    hr, ws = read("silicon_hr.dat"), read("silicon_wsvec.dat")
    from prayoga_tb.wannier90 import parse_win
    loc = locality(hr, parse_win(read("silicon.win"))["lattice"], ws)
    assert loc["num_wann"] == 8 and loc["imag_fraction"] < 1e-4 and 0 < loc["range_for_cutoff"] < 30
    assert loc["distance"] == sorted(loc["distance"])


# == route B, restart, route A (programs needed) ====================================================================
needs_w90 = pytest.mark.skipif(shutil.which("wannier90.x") is None, reason="wannier90.x not on PATH")


@needs_w90
def test_route_b_reproduces_the_benchmark(tmp_path):
    import prayoga_wannier as W
    files = {k: os.path.join(DATA, f"si11.{k}.gz") for k in ("amn", "mmn", "eig")}
    seen = []
    r = W.run_files(text("si11.win"), files, str(tmp_path / "b"), seed="si", efermi=6.5,
                    progress=lambda f, m: seen.append((f, m)))
    s = r.summary
    assert s["route"] == "B" and s["wannier90_version"] == "3.1.0"
    assert np.isclose(s["wout"]["si"]["omega"]["Total"], 22.738496505, atol=1e-6)        # bohr² (length_unit)
    q = s["quality"]["si"]
    assert np.isclose(q["spreads"]["Total"], 22.738496505 * BOHR ** 2, atol=1e-6)        # Å²
    assert q["band_error_mesh"]["max"] < 1e-4 and q["band_error_mesh"]["states"] == 256   # the model = the .eig
    assert all(abs(x - q["shortest_bond"] / 2) < 0.01 for x in q["centre_offsets"])       # on the bond centres
    m = r.model()
    assert m.kind == "wannier" and sum(m.norbs(i) for i in range(m.n_sites)) == 4
    assert os.path.exists(r.files["summary"]) and r.files["si_hr.dat"].endswith("si_hr.dat")
    assert seen[-1][0] == 1.0 and any("localisation" in m_ for _, m_ in seen)
    # restart from the .chk with more iterations: no interface files needed, the spread does not grow
    for suf in (".amn", ".mmn"):
        os.remove(os.path.join(r.workdir, "si" + suf))
    r2 = W.restart(r.workdir, more_iterations={"localise": 20})
    assert r2.summary["restarted"] and r2.summary["wout"]["si"]["omega"]["Total"] <= 22.738496505 + 1e-6
    # a header that does not fit: refused before running
    bad = text("si11.win").replace("mp_grid  =  4 4 4", "mp_grid = 4 4 2")
    with pytest.raises(Exception, match="k-points"):
        W.run_files(bad, files, str(tmp_path / "bad"), seed="si")


SLOW_A = pytest.mark.skipif(not (shutil.which("wannier90.x") and shutil.which("pw.x") and shutil.which("pw2wannier90.x")
                                 and os.environ.get("PRAYOGA_WANNIER_PSEUDO")),
                            reason="route A needs pw.x, pw2wannier90.x, wannier90.x and PRAYOGA_WANNIER_PSEUDO")


@SLOW_A
def test_route_a_silicon_end_to_end(tmp_path):
    import prayoga_wannier as W
    from prayoga_dft.qe_library import PseudoLibrary
    _, qrec = _scf_text()
    qrec["bands"]["path"]["points"] = [[0.5, 0.5, 0.5, 20, "L"], [0, 0, 0, 20, "G"], [0.5, 0, 0.5, 1, "X"]]
    rec = {"format": RC.FORMAT, "version": 1, "seed": "si", "source": {"qe_recipe": qrec}, "mesh": [4, 4, 4],
           "projections": {"Si": ["sp3"]}, "num_bands": 12, "windows": {"outer": [-15.0, 12.0], "frozen": [-15.0, 1.0]}}
    logs = []
    r = W.run(rec, str(tmp_path / "a"), library=PseudoLibrary([os.environ["PRAYOGA_WANNIER_PSEUDO"]]),
              nprocs=int(os.environ.get("PRAYOGA_QE_NP", "1")), keep_interface=True, log=logs.append)
    s, q = r.summary, r.summary["quality"]["si"]
    assert s["route"] == "A"
    if os.environ.get("PRAYOGA_EXPECT_W90_MPI"):          # the QE worker image: its wannier90.x is the parallel build
        assert any("wannier90.x with mpirun" in m for m in logs), [m for m in logs if "[w90]" in m]
        assert not any("again on one process" in w for w in s["warnings"]), s["warnings"]
    # converged: Wannier90's own flags, or (another QE version, e.g. 7.5 in the worker image, can leave Wannier90
    # still creeping at the last iterations) a spread that no longer moves
    w = s["wout"]["si"]
    dis, loc = w["disentanglement"], w["localisation"]
    seen = (f"dis_converged={w['dis_converged']} after {len(dis)} iterations (last Ω_I changes "
            f"{[d['delta'] for d in dis[-3:]]}); converged={w['converged']} after {len(loc)} iterations (last spreads "
            f"{[x['omega'] for x in loc[-3:]]}, changes {[x['delta'] for x in loc[-3:]]})")
    assert w["dis_converged"] or (dis and max(abs(d["delta"]) for d in dis[-10:]) < 1e-6), seen
    assert w["converged"] or (len(loc) > 10 and abs(loc[-1]["omega"] - loc[-11]["omega"]) < 1e-3), seen
    assert 13.5 < q["spreads"]["Total"] < 15.0                                  # Å² (Wannier90 example 03: 14.50)
    assert all(abs(x - 1.77) < 0.1 for x in q["spreads"]["each"])               # eight equal sp3 functions
    # the model is exact on the mesh inside the frozen window, and equals Wannier90's own interpolation
    from prayoga_wannier.quality import model_bands
    from prayoga_wannier.runner import _eig_on_mesh
    m = r.model()
    mb = _eig_on_mesh(os.path.join(r.workdir, "si.eig"), parse_win_keywords(open(os.path.join(r.workdir, "si.win")).read()))
    assert band_error(model_bands(m, mb["k_frac"]), mb["energies"] - s["efermi_eV"], [-15, 1])["max"] < 1e-4
    kpt = np.loadtxt(os.path.join(r.workdir, "si_band.kpt"), skiprows=1)[:, :3]
    bd = np.loadtxt(os.path.join(r.workdir, "si_band.dat"))
    W90 = bd[:, 1].reshape(-1, len(kpt)).T - s["efermi_eV"]
    assert np.abs(np.sort(model_bands(m, kpt), 1) - np.sort(W90, 1)).max() < 1e-4
    # 4x4x4 is coarse: the report says so (band error along the path, hoppings at the supercell edge)
    codes = {w["code"] for w in q["warnings"]}
    assert "locality.edge" in codes and q["band_error_path"]["states"] > 100
    # the band plot (wannier_bands.json): the model along the DFT path, the DFT bands next to it; a restart keeps
    # the path and recomputes the model (it needs the .eig, which is kept: disentanglement)
    from prayoga_wannier.bands import load_band_plot
    p = load_band_plot(r.files["bands"])
    assert len(p["model"]["si"]) == 8 and len(p["dft"]["x"]) == 41 and [t[1] for t in p["dft"]["ticks"]] == ["L", "Γ", "X"]
    assert abs(min(min(b) for b in p["dft"]["energies"]) - min(min(b) for b in p["model"]["si"])) < 0.3
    for suf in (".amn", ".mmn"):
        os.remove(os.path.join(r.workdir, "si" + suf))
    r2 = W.restart(r.workdir, more_iterations={"localise": 20})
    p2 = load_band_plot(r2.files["bands"])
    assert p2["dft"] == p["dft"] and len(p2["model"]["si"]) == 8


def test_path_labels_for_wannier90():
    from prayoga_wannier.runner import _w90_label
    assert [_w90_label(x, 3) for x in ("Γ", "K'", "\\Gamma", "", "X 1", "M/2")] == ["G", "Kp", "G", "K3", "X1", "M2"]


def test_projections_by_element_on_labelled_sublattices():
    """An antiferromagnet's two Ni sublattices are labelled Ni1 / Ni2 in atoms_frac; projections given for the element
    (Ni: d) become a line per label - Wannier90 matches sites to the atoms_frac names exactly and stopped with
    "param_get_projection: Atom site not recognised ni". A label given itself, and plain elements, stay as they are."""
    from prayoga_wannier.win import projection_lines
    a = 4.177 / 2
    st = {"lattice": [[-a, a, 0.0], [0.0, -a, a], [a, a, 2 * a]], "species": ["Ni", "Ni", "O", "O"],
          "labels": ["Ni1", "Ni2", "O", "O"], "frac": [[0, 0, 0], [0.5, 0, 0.5], [0.25, 0.5, 0.25], [0.75, 0.5, 0.75]]}
    norm, issues = RC.normalize({"format": RC.FORMAT, "seed": "nio_u", "source": {"upload": True}, "mesh": [4, 4, 4],
                                 "spin": "collinear", "projections": {"Ni": ["d"], "O": ["p"]}, "num_bands": 28,
                                 "exclude_bands": "1-10", "windows": {"outer": [-9.5, 10.0], "frozen": [-9.5, 0.6]}})
    assert not RC.errors(issues)
    win = write_win(norm, st)
    assert parse_win_block(win, "projections") == ["Ni1:d", "Ni2:d", "O:p"]
    assert parse_win_keywords(win)["num_wann"] == "16"                     # 2 x 5 d + 2 x 3 p
    assert [ln.split()[0] for ln in parse_win_block(win, "atoms_frac")] == ["Ni1", "Ni2", "O", "O"]
    assert projection_lines({"Ni1": ["d"], "O": ["p"]}, ["Ni1", "Ni2", "O"]) == ["Ni1:d", "O:p"]
    assert projection_lines({"Co": ["d"], "C": ["p"]}, ["Co1", "C"]) == ["Co1:d", "C:p"]
    assert projection_lines({"Si": ["sp3"]}) == ["Si:sp3"]


def test_every_field_of_a_normalised_recipe_is_known():
    """normalize writes exactly the fields it accepts: a recipe exported by PRAYOGA reads back without errors."""
    norm, issues = RC.normalize(recipe())
    assert tuple(norm) == RC.FIELDS
    assert not [i for i in RC.normalize(norm)[1] if i.code == "unknown_field"]
