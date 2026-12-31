# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phonons by DFPT (P3, claude/dft-phonons-plan.md), the recipe part: the ``phonons`` block and its defaults (D3), what
QE 7.5's ph.x cannot do (refused one by one with the reason, D5 / D8), the inputs of ph.x, q2r.x and matdyn.x, the
size (q-points after symmetry, perturbations) and the split into parts of whole q-points (D2)."""
import copy
import json
import os
import sys
import tempfile

import pytest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
import prayoga_dft.qe_phonons as PH
from prayoga_dft.qe_library import PseudoLibrary

PAW = "C.pbe-n-kjpaw_psl.1.0.0.UPF"
NC = "C.pbe-nc-nowfc.UPF"


@pytest.fixture(scope="module")
def lib():
    tmp = tempfile.TemporaryDirectory()
    yield PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
    tmp.cleanup()


def diamond(pseudo=PAW, **ph):
    return {"format": "prayoga-qe-recipe", "version": 1, "name": "Diamond",
            "structure": {"lattice": {"ibrav": 2, "celldm": {1: 6.74}}, "positions": "crystal",
                          "atoms": [["C", 0, 0, 0], ["C", 0.25, 0.25, 0.25]]},
            "species": {"C": {"pseudo": pseudo}}, "cutoffs": {"ecutwfc": 40, "ecutrho": 326},
            "occupations": {"kind": "fixed"}, "electrons": {"conv_thr": 1e-12}, "relax": {"forc_conv_thr": 1e-5},
            "bands": {"nbnd": 8, "path": {"units": "crystal_b", "points": [[0, 0, 0, 20, "G"], [0.5, 0, 0.5, 10, "X"],
                                                                            [0.5, 0.5, 0.5, 1, "L"]]}},
            "phonons": ph or True}


def codes(recipe, lib, level=None):
    return {i.code: i for i in Q.check_recipe(recipe, lib) if level is None or i.level == level}


def test_defaults_and_the_qmesh_from_qspacing(lib):
    n, issues = Q.normalize(diamond())
    assert not Q.errors(issues)
    assert n["phonons"] == {"method": "dfpt", "qmesh": None, "qspacing": 0.5, "tr2_ph": 1e-14, "asr": "crystal",
                            "dielectric": "auto", "path": "bands", "dos": {"mesh": None, "deltaE": 1.0},
                            "alpha_mix": None}
    assert PH.dos_mesh(n) == [20, 20, 20]                         # the DOS is on by default; 1 along vacuum (below)
    assert Q.normalize(diamond(dos=False))[0]["phonons"]["dos"] is None
    q = PH.qmesh_of(n)
    assert all(isinstance(x, int) and x >= 1 for x in q)
    notes = codes(diamond(), lib, "note")
    assert f"q-mesh {q[0]} x {q[1]} x {q[2]} (from qspacing 0.5" in notes["phonons.qmesh"].message
    assert not codes(diamond(), lib, "error") and "phonons.conv_thr" not in codes(diamond(), lib)
    assert Q.normalize({**diamond(), "phonons": False})[0]["phonons"] is None


def test_estimate_and_parts(lib):
    n, _ = Q.normalize(diamond(qmesh=[4, 4, 4]))
    est = PH.estimate(n, lib)
    assert est["q_irreducible"] == 8                        # fcc, 4x4x4 with time reversal (ph.x: 8 q-points)
    assert est["perturbations"] == 8 * 6 + 3 and est["dielectric"] is True      # fixed occupations: epsilon, Z*
    assert PH.seconds(n, diamond(qmesh=[4, 4, 4]), lib, nprocs=2) > 0
    assert PH.parts(8, 100.0, 1000.0) == [(1, 8)]
    assert PH.parts(8, 100.0, 350.0) == [(1, 3), (4, 6), (7, 8)]
    assert PH.parts(8, 100.0, 50.0) is None                 # one q-point does not fit: refused at Check
    assert PH.parts(8, None, 50.0) == [(1, 8)]


def test_inputs(lib):
    n, _ = Q.normalize(diamond(qmesh=[4, 4, 4], tr2_ph=1e-16, alpha_mix=0.5, dos={"mesh": [12, 12, 12], "deltaE": 2}))
    f = PH.render(n, prefix="dia", outdir="./qe_scratch", start_q=2, last_q=4, max_seconds=3000)
    ph = f[PH.PH_INPUT]
    for s in ("prefix = 'dia'", "fildyn = 'dia.dyn'", "ldisp = .true.", "nq1 = 4", "epsil = .true.", "zeu = .true.",
              "start_q = 2", "last_q = 4", "alpha_mix(1)"):
        assert s in ph, s
    assert "1.0d-16" in ph or "1d-16" in ph or "1e-16" in ph
    assert "zasr = 'crystal'" in f[PH.Q2R_INPUT] and "flfrc = 'dia.fc'" in f[PH.Q2R_INPUT]
    md = f[PH.MATDYN_PATH_INPUT]
    assert "q_in_band_form = .true." in md and "q_in_cryst_coord = .true." in md
    assert md.strip().splitlines()[-4] == "3" and md.strip().splitlines()[-1].split()[-1] == "1"
    assert "dos = .true." in f[PH.MATDYN_DOS_INPUT] and "nk1 = 12" in f[PH.MATDYN_DOS_INPUT]
    metal = diamond(qmesh=[2, 2, 2])
    metal["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
    n2, _ = Q.normalize(metal)
    assert "epsil" not in PH.render(n2, prefix="m", outdir=".")[PH.PH_INPUT]          # auto: no field with smearing


@pytest.mark.parametrize("change, code, words", [
    (lambda r: r.setdefault("extra", {}).setdefault("system", {}).update(input_dft="pbe0"), "phonons.hybrid", "hybrid"),
    (lambda r: r.setdefault("extra", {}).setdefault("system", {}).update(vdw_corr="ts"), "phonons.vdw_ts", "Tkatchenko"),
    (lambda r: r.setdefault("extra", {}).setdefault("system", {}).update(vdw_corr="dft-d3"), "phonons.vdw_d3", "DFT-D3"),
    (lambda r: r.update(hubbard={"projector": "ortho-atomic", "u": {"C-2p": 2.0}}), "phonons.hubbard_projector",
     "finite_displacement"),
    (lambda r: r.setdefault("extra", {}).setdefault("electrons", {}).update(tqr=True), "phonons.tqr", "tqr"),
    (lambda r: r.setdefault("extra", {}).setdefault("control", {}).update(tefield=True), "phonons.field", "electric field"),
    (lambda r: r.setdefault("extra", {}).setdefault("system", {}).update(assume_isolated="mt"), "phonons.isolated", "2D"),
    (lambda r: r["phonons"].update(method="finite_displacement"), "phonons.method_field", "qmesh is for method dfpt"),
])
def test_what_ph_x_cannot_do_is_refused_with_the_reason(lib, change, code, words):
    r = diamond(qmesh=[2, 2, 2])
    change(r)
    c = codes(r, lib, "error")
    assert code in c, sorted(c)
    assert words in c[code].message


def test_dielectric_needs_an_insulator_and_noncollinear_magnets(lib):
    r = diamond(qmesh=[2, 2, 2], dielectric=True)
    r["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
    assert "no electric field with metals" in codes(r, lib, "error")["phonons.dielectric"].message
    mag = diamond(NC, qmesh=[2, 2, 2])
    mag["spin"] = "noncollinear"
    mag["species"]["C"]["starting_magnetization"] = 0.5
    mag["occupations"] = {"kind": "smearing", "smearing": "mv", "degauss": 0.01}
    assert "phonons.paw_noncollinear" not in codes(mag, lib)              # norm-conserving: allowed
    n, _ = Q.normalize(mag)
    assert PH.dielectric_on(n) is False
    paw = copy.deepcopy(mag)
    paw["species"]["C"]["pseudo"] = PAW
    assert "PAW" in codes(paw, lib, "error")["phonons.paw_noncollinear"].message


def test_warnings_loose_scf_and_relaxation(lib):
    r = diamond(qmesh=[2, 2, 2])
    r["electrons"]["conv_thr"] = 1e-9
    r["relax"] = {"forc_conv_thr": 1e-3}
    w = codes(r, lib, "warning")
    assert "Phonon-grade" in w["phonons.conv_thr"].message and "soft and imaginary" in w["phonons.relax"].message
    r.pop("relax")
    assert "used as given" in codes(r, lib, "note")["phonons.structure"].message


def test_form_errors():
    for bad, code in (({"qmesh": [4, 4]}, "phonons.qmesh"), ({"qmesh": [4, 4, 4], "qspacing": 0.5}, "phonons.qmesh"),
                      ({"tr2_ph": 1e-3}, "phonons.tr2_ph"), ({"asr": "full"}, "phonons.asr"),
                      ({"dielectric": "yes"}, "phonons.dielectric"), ({"path": [[0, 0, 0]]}, "phonons.path"),
                      ({"nq": 4}, "phonons.unknown_field"), ({"dos": {"mesh": [0, 1, 1]}}, "phonons.dos")):
        _, issues = Q.normalize(diamond(**bad))
        assert code in {i.code for i in Q.errors(issues)}, bad


# ------------------------------------------------------------------------------------------------ the runner (part 2)
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {p + ".x": [sys.executable, FAKE, p] for p in ("pw", "projwfc", "ph", "q2r", "matdyn")}
needs_hbn = pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")),
                               reason="needs examples/skfitter/hbn-valley")


def hbn(**ph):
    r = copy.deepcopy(Q.load_template("hbn"))
    r["electrons"]["conv_thr"] = 1e-12
    r["phonons"] = dict({"qmesh": [2, 2, 1]}, **ph)
    return r


def run(recipe, work, lib, mode="", nq=2, **kw):
    import prayoga_dft.qe_run as R
    env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.002", FAKE_QE_NQ=str(nq))
    return R.run_recipe(recipe, str(work), lib, programs=PROGRAMS, env=env, launcher=[], poll_s=0.05, prefix="hbn",
                        **kw)


def test_a_jump_of_the_path_and_the_dos_mesh():
    """K|U (a node with count 1): no distance between K and U, one label, a break; Gamma read at the right point."""
    gp = "".join(f" {x:.4f} {f:.2f}\n" for x, f in ((0, -0.0), (0.5, 10), (1.0, 20), (1.7, 30), (2.2, 40), (2.7, 50)))
    pts = [[0, 0, 0, 2, "G"], [0.5, 0, 0.5, 1, "K"], [0.6, 0, 0.5, 2, "U"], [0.5, 0.5, 0.5, 1, "L"]]
    d = PH.read_dispersion(gp, pts)
    assert d["breaks"] == [3] and d["x"][2] == d["x"][3] == 1.0 and d["x"][4] == pytest.approx(1.5)
    assert [t["label"] for t in d["ticks"]] == ["G", "K|U", "L"] and d["branches"][0][0] == 0.0
    assert str(d["branches"][0][0]) == "0.0"                                          # not -0.0
    n, _ = Q.normalize(hbn())
    assert PH.dos_mesh(n) == [20, 20, 1]                                               # a layer: 1 along the vacuum


def test_readers():
    gp = ("  0.0  0.0  0.0  0.0\n  0.25  -5.0  5.0  10.0\n  0.5  -30.0  10.0  20.0\n  0.75  -20.0  7.0  25.0\n"
          "  1.0  -40.0  5.0  30.0\n")
    d = PH.read_dispersion(gp, [[0, 0, 0, 2, "G"], [0.5, 0, 0, 2, "X"], [0, 0, 0, 1, "G"]])
    assert d["x"] == [0.0, 0.25, 0.5, 0.75, 1.0] and len(d["branches"]) == 3 and d["breaks"] == []
    assert [t["label"] for t in d["ticks"]] == ["G", "X", "G"]
    assert PH.imaginary_modes(d) == {"min_cm1": -30.0, "x": 0.5}          # -40 lies on the Gamma tick at x = 1
    g = PH.gamma_after_asr({"frequencies_cm1": [-14.0, -14.0, -14.0, 514.0, 514.0, 514.0]}, d)
    assert g["asr_applied"] and g["frequencies_cm1"] == [0.0, 0.0, 0.0] and g["raw_frequencies_cm1"][0] == -14.0
    nog = PH.gamma_after_asr({"frequencies_cm1": [-14.0]}, {"x": [0.0], "branches": [[1.0]], "ticks": [{"x": 0.0,
                                                                                                         "label": "X"}]})
    assert not nog["asr_applied"] and nog["frequencies_cm1"] == [-14.0]               # no Gamma on the path: raw kept
    dos = PH.read_dos("# f DOS\n 0.0 0.0 0.0 0.0\n 1.0 0.5 0.2 0.3\n")
    assert dos["total"] == [0.0, 0.5] and len(dos["atoms"]) == 2


@needs_hbn
def test_run_whole_mesh(lib, tmp_path):
    import prayoga_dft.qe_run as R
    msgs = []
    res = run(hbn(dos={"mesh": [8, 8, 1], "deltaE": 50}), tmp_path / "w", lib, progress=lambda f, m: msgs.append(m))
    steps = list(res.summary["steps"])
    assert steps[:5] == ["scf", "phonons", "q2r", "matdyn", "matdyn_dos"] and steps[5] == "bands"   # before the bands
    assert any(m.startswith("phonons: q-point") for m in msgs)
    with open(res.files[R.PH_FILE]) as fh:
        ph = json.load(fh)
    assert ph["format"] == PH.FORMAT_RESULT and ph["qmesh"] == [2, 2, 1]
    assert ph["gamma"]["epsilon"][0][0] == 4.5 and ph["gamma"]["born"][0]["Z"][0][0] == 2.7      # fixed occupations
    # Gamma with the sum rule (matdyn.x's first path point); ph.x's own acoustic -14 cm-1 kept as raw (Si, 21 Dec)
    assert ph["gamma"]["asr_applied"] and ph["gamma"]["raw_frequencies_cm1"][:3] == [-14.37] * 3
    assert ph["gamma"]["frequencies_cm1"] == [0.0, 0.0, 0.0, 400.0, 420.0, 1300.0]
    assert len(ph["dispersion"]["branches"]) == 6 and [t["label"] for t in ph["dispersion"]["ticks"]][:2] == ["G", "K"]
    assert ph["dos"]["total"] and ph["imaginary"] is None
    s = res.summary["phonons"]
    assert s["gamma_cm1"][:3] == [0.0] * 3 and s["gamma_raw_cm1"][0] == -14.37
    assert s["q_done"] == [1, 2] and s["epsilon_inf"] == round((4.5 + 4.5 + 1.2) / 3, 4) and s["max_cm1"] == 1300.0
    import zipfile
    assert set(zipfile.ZipFile(res.files[R.PH_DYN_ZIP]).namelist()) == {"hbn.dyn0", "hbn.dyn1", "hbn.dyn2", "hbn.fc"}
    assert R.DOS_FILE not in res.files and "qe_bands.xml" in res.files                       # the rest of the run


@needs_hbn
def test_parts(lib, tmp_path):
    """D2: a part that is not the last runs the SCF and its q-points only; the last adds the earlier parts' files."""
    import prayoga_dft.qe_run as R
    one = run(hbn(), tmp_path / "a", lib, nq=3, phonon_part={"start_q": 1, "last_q": 2, "final": False})
    assert list(one.files) == [R.PH_DYN_ZIP] and list(one.summary["steps"]) == ["scf", "phonons"]
    assert one.summary["phonons"]["q_done"] == [1, 2]
    two = run(hbn(), tmp_path / "b", lib, nq=3, phonon_part={"start_q": 3, "last_q": 3, "final": True,
                                                            "dyn_zip": one.files[R.PH_DYN_ZIP]})
    with open(two.files[R.PH_FILE]) as fh:
        ph = json.load(fh)
    assert ph["gamma"]["epsilon"]                                   # Gamma came from the first part
    assert two.summary["phonons"]["q_done"] == [1, 2, 3]
    # the last part without the earlier ones: q2r.x misses a q-point
    with pytest.raises(R.QERunError) as e:
        run(hbn(), tmp_path / "c", lib, nq=3, phonon_part={"start_q": 3, "last_q": 3, "final": True})
    assert e.value.step == "q2r"


@needs_hbn
def test_failures_and_warnings(lib, tmp_path):
    import prayoga_dft.qe_run as R
    with pytest.raises(R.QERunError) as e:
        run(hbn(), tmp_path / "a", lib, mode="phnoconv")
    assert e.value.step == "phonons" and "did not converge" in str(e.value)
    with pytest.raises(R.QERunError) as e:
        run(hbn(), tmp_path / "b", lib, mode="phfail")
    assert e.value.step == "phonons"
    res = run(hbn(), tmp_path / "c", lib, mode="imag")
    assert any("imaginary modes away from Gamma (down to -50.0" in w for w in res.summary["warnings"])
    with pytest.raises(ValueError, match="phonon_part without a phonons block"):
        r = hbn()
        r.pop("phonons")
        run(r, tmp_path / "d", lib, phonon_part={"start_q": 1, "last_q": 1, "final": False})


@pytest.fixture(scope="module")
def si_lib():
    """The library with a stand-in of dft-si's file (US, 4 valence electrons): the SCF's bands as the Check counts them."""
    from _qe_fixtures import upf_text
    tmp = tempfile.TemporaryDirectory()
    with open(os.path.join(tmp.name, "Si.pbe-n-rrkjus_psl.1.0.0.UPF"), "w") as fh:
        fh.write(upf_text("Si", "US", "scalar", 4.0, 30.0, 240.0, [("3S", 0), ("3P", 1)]))
    yield PseudoLibrary([tmp.name])
    tmp.cleanup()


def si(qmesh):
    """The stack's Si calibration runs (21 Dec 2026): dft-si's recipe - 30 / 240 Ry, an 11^3 SCF mesh, smearing."""
    return {"format": "prayoga-qe-recipe", "version": 1, "name": "Si",
            "structure": {"lattice": {"ibrav": 2, "a": 5.43}, "positions": "crystal",
                          "atoms": [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]]},
            "species": {"Si": {"pseudo": "Si.pbe-n-rrkjus_psl.1.0.0.UPF"}}, "cutoffs": {"ecutwfc": 30, "ecutrho": 240},
            "scf": {"kmesh": [11, 11, 11]}, "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01},
            "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": [[0, 0, 0, 20, "G"], [0.5, 0, 0.5, 1, "X"]]}},
            "phonons": {"qmesh": qmesh}}


def test_ph_x_work_per_q_follows_the_k_points_of_its_small_group(si_lib):
    """ph.x's k-points per q, as ph.out lists them (Si, 11^3: 56 at Gamma, 252 to 1452 elsewhere), and the time model
    fitted to the two stack runs (4 processes: q 2x2x2 37.6 s, q 4x4x4 296.6 s)."""
    n2, _ = Q.normalize(si([2, 2, 2]))
    n4, _ = Q.normalize(si([4, 4, 4]))
    w2, w4 = PH.q_work(n2), PH.q_work(n4)
    assert [x["k_points"] for x in w2] == [56, 292, 252] and all(x["modes"] == 6 for x in w2)
    # ph.x's own order (ph.out of the stack runs, 21 Dec 2026): Gamma, then 572 (0.177,0.177,-0.177), 292 L, 462,
    # 1452, 792, 252 X, 402 W - the order the parts of a run are cut in
    assert [x["k_points"] for x in w4] == [56, 572, 292, 462, 1452, 792, 252, 402]
    assert w4[0]["q"] == [0.0, 0.0, 0.0] and len(w4) == PH.estimate(n4)["q_irreducible"]
    # with the library's file, as the Check estimates it (the SCF's bands: the 4 occupied ones)
    assert Q.estimate_size(si([2, 2, 2]), si_lib)["bands_scf"] == 4
    t2, t4 = PH.seconds(n2, si([2, 2, 2]), si_lib, nprocs=4), PH.seconds(n4, si([4, 4, 4]), si_lib, nprocs=4)
    assert t2 == pytest.approx(37.6, rel=0.15) and t4 == pytest.approx(296.6, rel=0.05)
    per = PH.seconds_per_q(n4, si([4, 4, 4]), si_lib, nprocs=4)
    assert max(per) / min(per) == pytest.approx(1452 / 56)                       # each q by its own k-points
    assert PH.parts(8, per, 120.0) and all(sum(per[a - 1:b]) <= 120.0 for a, b in PH.parts(8, per, 120.0))
    assert PH.parts(8, per, max(per) * 0.9) is None                               # the largest q does not fit


def test_born_charges_with_charge_neutrality():
    """ph.x's raw Z* (Si on 8^3: up to 0.09 where symmetry gives 0) with the sum rule: zero for Si, unchanged MgO."""
    si = [{"atom": 1, "Z": [[0.089, 0, 0], [0, 0.089, 0], [0, 0, 0.089]]},
          {"atom": 2, "Z": [[0.089, 0, 0], [0, 0.089, 0], [0, 0, 0.089]]}]
    out = PH.born_asr(si)
    assert all(abs(v) < 1e-12 for b in out for row in b["Z"] for v in row)
    mgo = [{"atom": 1, "Z": [[2.02, 0, 0], [0, 2.02, 0], [0, 0, 2.02]]}, {"atom": 2, "Z": [[-1.98, 0, 0], [0, -1.98, 0], [0, 0, -1.98]]}]
    assert [b["Z"][0][0] for b in PH.born_asr(mgo)] == pytest.approx([2.0, -2.0])
    g = PH.gamma_after_asr({"frequencies_cm1": [0.0] * 6, "born": si, "epsilon": None}, {})
    assert g["born_raw"] == si and g["born"][0]["Z"][0][0] == 0.0


def test_ph_x_takes_longer_with_the_moment():
    """ph.x on a magnet (stack, 21-22 Dec 2026, 4 processes): x1.75 from 2 Bohr magnetons per magnetic atom (the SCF's
    absolute magnetisation) - bcc Fe (2.32) 4812 s; none below - fcc Ni (0.75) 185 s, hcp Co (1.84) 2149 s; Cu (no spin)
    none (1.45 x long against its 95 s). Without an earlier SCF a magnet gets the factor: an upper bound."""
    from _qe_fixtures import upf_text
    sys.path.insert(0, os.path.join(_paths.ROOT, "tools", "dft_pilot"))
    import run_phonon_examples as RP
    with tempfile.TemporaryDirectory() as d:
        for name, spec in {"Fe.pbe-spn-kjpaw_psl.0.2.1.UPF": ("Fe", "PAW", "scalar", 16.0, 90.0, 1080.0,
                                                              [("3S", 0), ("3P", 1), ("4S", 0), ("3D", 2)]),
                           "Cu.paw.z_11.ld1.psl.v1.0.0-low.upf": ("Cu", "PAW", "scalar", 11.0, 90.0, 720.0,
                                                                  [("3D", 2), ("4S", 0), ("4P", 1)]),
                           "ni_pbe_v1.4.uspp.F.UPF": ("Ni", "US", "scalar", 18.0, 40.0, 320.0,
                                                      [("3S", 0), ("3P", 1), ("4S", 0), ("3D", 2)]),
                           "Co_pbe_v1.2.uspp.F.UPF": ("Co", "US", "scalar", 17.0, 45.0, 360.0,
                                                      [("3S", 0), ("3P", 1), ("4S", 0), ("3D", 2)])}.items():
            with open(os.path.join(d, name), "w") as fh:
                fh.write(upf_text(*spec))
        lib = PseudoLibrary([d])
        fe = RP.recipes()["ph_fe"][1]
        n, _ = Q.normalize(fe)
        up = PH.time_factor(n)
        assert up["source"] == "upper bound" and up["factor"] == PH.MAGNET_FACTOR == 1.75
        assert "an upper bound until a finished SCF of this structure" in up["note"]
        assert PH.seconds(n, fe, lib, nprocs=4) == pytest.approx(4812, rel=0.10)
        own = PH.time_factor(n, {"moment": 2.32, "run": "j1", "name": "Fe"})
        assert own["factor"] == 1.75 and "2.32 Bohr magnetons per magnetic atom (run Fe's SCF" in own["note"]
        _t, ni = RP.calibration_recipes()["ph_ni"]
        nn, _ = Q.normalize(ni)
        ev = {"moment": 0.75, "run": "j2", "name": "Ni"}
        assert PH.time_factor(nn, ev) == {"factor": 1.0, "moment": 0.75, "source": "earlier run", "run": "j2",
                                          "note": None}
        assert PH.seconds(nn, ni, lib, nprocs=4, evidence=ev) == pytest.approx(185, rel=0.25)
        _t, co = RP.calibration_recipes()["ph_co"]
        nco, _ = Q.normalize(co)
        ev = {"moment": 1.84, "run": "j3", "name": "Co"}
        assert PH.time_factor(nco, ev)["factor"] == 1.0
        assert PH.seconds(nco, co, lib, nprocs=4, evidence=ev) == pytest.approx(2149, rel=0.15)   # base 2022 s
        a = 1.8075
        cu = {"format": "prayoga-qe-recipe", "version": 1, "name": "Cu (fcc)",
              "structure": {"lattice": {"ibrav": 0, "vectors": [[0, a, a], [a, 0, a], [a, a, 0]]}, "positions": "crystal",
                            "atoms": [["Cu", 0, 0, 0]]},
              "species": {"Cu": {"pseudo": "Cu.paw.z_11.ld1.psl.v1.0.0-low.upf"}}, "spin": "none",
              "cutoffs": {"ecutwfc": 90, "ecutrho": 720},
              "occupations": {"kind": "smearing", "smearing": "mv", "degauss": 0.01}, "scf": {"kmesh": [16, 16, 16]},
              "bands": {"nbnd": "auto", "path": {"units": "crystal_b", "points": [[0, 0, 0, 20, "G"], [0.5, 0, 0.5, 1, "X"]]}},
              "phonons": {"qmesh": [2, 2, 2]}}
        nc, _ = Q.normalize(cu)
        assert PH.time_factor(nc) == {"factor": 1.0, "moment": None, "source": None, "note": None}
        assert 95 <= PH.seconds(nc, cu, lib, nprocs=4) <= 95 * 2.0          # long, not short (1.45 x on the stack)
    zero = copy.deepcopy(fe)
    zero["species"]["Fe"]["starting_magnetization"] = 0.0          # spin-polarised but no moment to start from
    assert not PH.magnetic(Q.normalize(zero)[0])


def test_same_structure_within_two_percent():
    """An earlier run counts for the same structure: the same atoms and spin, the cell within 2 % (relaxed or not),
    positions within 0.02."""
    import copy
    a = Q.normalize(si([2, 2, 2]))[0]

    def scaled(f):
        r = copy.deepcopy(si([2, 2, 2]))
        r["structure"]["lattice"]["a"] *= f
        return Q.normalize(r)[0]
    assert PH.same_structure(a, a) and PH.same_structure(a, scaled(1.015)) and not PH.same_structure(a, scaled(1.03))
    moved = copy.deepcopy(si([2, 2, 2]))
    moved["structure"]["atoms"][1] = ["Si", 0.3, 0.3, 0.3]
    assert not PH.same_structure(a, Q.normalize(moved)[0])
    spin = dict(copy.deepcopy(si([2, 2, 2])), spin="collinear")
    assert not PH.same_structure(a, Q.normalize(spin)[0])


def test_scf_edges_from_pw_x_output():
    """The gap on the SCF mesh from pw.x's band list (verbosity high): an insulator with smearing, a metal, two spins,
    and fixed occupations' own line."""
    import prayoga_dft.qe_run as R

    def out(blocks, ef, spins=False):
        def ks(rows):
            return "".join(f"\n          k = 0.0000 0.0000 0.{i:04d} (  100 PWs)   bands (ev):\n\n"
                           + " ".join(f"{e:9.4f}" for e in r) + "\n\n     occupation numbers \n     1.0\n"
                           for i, r in enumerate(rows))
        body = ("\n ------ SPIN UP ------------\n" + ks(blocks[0]) + "\n ------ SPIN DOWN ----------\n" + ks(blocks[1])
                if spins else ks(blocks))
        return "     End of self-consistent calculation\n" + body + f"\n     the Fermi energy is    {ef:.4f} ev\n"
    ins = R.scf_edges(out([[-5.0, 1.0, 6.2], [-4.0, 2.0, 6.0]], 3.0))
    assert ins == {"gap_eV": 4.0, "band_overlap": False, "kpoints": 2}
    metal = R.scf_edges(out([[-5.0, 1.0, 6.2], [-4.0, 3.5, 6.0]], 3.0))
    assert metal["band_overlap"] and metal["gap_eV"] == 0.0
    lsda = R.scf_edges(out([[[-5.0, 1.0], [-4.0, 2.0]], [[-5.0, 2.5], [-4.0, 3.5]]], 3.0, spins=True))
    assert lsda["band_overlap"] and lsda["kpoints"] == 2
    fixed = "     highest occupied, lowest unoccupied level (ev):     6.2024    6.8000\n"
    assert R.scf_edges(fixed)["gap_eV"] == pytest.approx(0.5976)
    assert R.scf_edges("     highest occupied level (ev):     6.2024\n") is None
