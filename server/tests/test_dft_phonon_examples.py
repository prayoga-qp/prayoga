# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The phonon illustrative projects' run script (tools/dft_pilot/run_phonon_examples.py, plan P3 part 5): the three
recipes (Si and MgO with fixed occupations, bcc Fe a magnetic metal) are valid, with their q-points as ph.x counts
them; the analysis reads the labelled points of a dispersion and checks them against experiment - here with the
stack's 4 x 4 x 4 Si run of 21 Dec 2026 (smearing; Gamma 514.0, X 140 / 409.5 / 461, L 106.5 / 373 / 413 / 490)."""
import importlib.util
import os
import sys

import pytest

from conftest import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools", "dft_pilot"))
if os.path.join(ROOT, "tests") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "tests"))


def test_the_recipes():
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_phonons as PH
    import run_phonon_examples as RP
    r = RP.recipes()
    assert list(r) == ["ph_si", "ph_mgo", "ph_fe"]
    for seed, (_title, rec) in r.items():
        n, issues = Q.normalize(rec)
        assert not Q.errors(issues), (seed, [i.message for i in Q.errors(issues)])
        assert not Q.errors(Q.check_recipe(rec)), seed
        assert n["phonons"]["qmesh"] == [4, 4, 4] and n["electrons"]["conv_thr"] == 1e-12
        assert n["phonons"]["dos"] is not None                                      # the DOS, on by default
    si, mgo, fe = (Q.normalize(r[s][1])[0] for s in ("ph_si", "ph_mgo", "ph_fe"))
    assert si["occupations"]["kind"] == mgo["occupations"]["kind"] == "fixed"
    assert PH.dielectric_on(si) and PH.dielectric_on(mgo) and not PH.dielectric_on(fe)   # epsilon_inf: insulators only
    assert [x["k_points"] for x in PH.q_work(si)][0] == Q.irreducible_kpoints(si, Q.cell_vectors(si["structure"]["lattice"]),
                                                                              [8, 8, 8])
    assert len(PH.q_work(fe)) == 8 and all(x["modes"] == 3 for x in PH.q_work(fe))
    assert mgo["phonons"]["tr2_ph"] == 1e-16
    cal = RP.calibration_recipes()                             # Ni and Co (magnets, q 2x2x2): ph.x's time only
    assert list(cal) == ["ph_ni", "ph_co"]
    for seed, (_t, rec) in cal.items():
        n, issues = Q.normalize(rec)
        assert not Q.errors(issues) and not Q.errors(Q.check_recipe(rec)), seed
        assert PH.magnetic(n) and n["phonons"]["qmesh"] == [2, 2, 2], seed
    assert len(PH.q_work(Q.normalize(cal["ph_ni"][1])[0])) == 3
    co = Q.normalize(cal["ph_co"][1])[0]
    assert PH.magnetic_atoms(co) == 2 and [x["modes"] for x in PH.q_work(co)] == [6] * len(PH.q_work(co))


def _ph(points, eps=None, born=None):
    """A phonons result with one point per label (x 0, 1, 2, ...) and Gamma's values."""
    labels = list(points)
    xs = list(range(len(labels)))
    nb = len(points[labels[0]])
    return {"dispersion": {"x": xs, "ticks": [{"x": x, "label": lab} for x, lab in zip(xs, labels)],
                           "branches": [[points[lab][b] for lab in labels] for b in range(nb)]},
            "gamma": {"frequencies_cm1": points["G"], "epsilon": eps, "born": born, "asr_applied": True},
            "imaginary": None}


def test_the_analysis_with_the_stack_si_run(monkeypatch):
    import run_phonon_examples as RP
    monkeypatch.setattr(RP, "REGRESSION", {})                   # made-up numbers: validation only
    si = _ph({"G": [0, 0, 0, 514.0, 514.0, 514.0], "X": [140, 140, 409.5, 409.5, 461, 461],
              "L": [106.5, 106.5, 373, 413, 490, 490]},
             eps=[[12.9, 0, 0], [0, 12.9, 0], [0, 0, 12.9]], born=[{"atom": 1, "Z": [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 0.01]]}])
    ok, lines, n = RP.analyse("ph_si", si, {"steps": {"phonons": {"seconds": 297.7}}})
    assert ok, lines
    assert n["points"]["X"] == [140, 140, 409.5, 409.5, 461, 461] and n["epsilon_inf"] == 12.9
    assert any("L 490 cm-1 mode 490.0 against 490.0" in x for x in lines) and n["ph_seconds"] == 297.7
    soft = dict(si, imaginary={"min_cm1": -40.0, "x": 1})                          # an imaginary mode: not OK
    assert not RP.analyse("ph_si", soft, {})[0]


def test_mgo_lo_to_and_born_charges(monkeypatch):
    import run_phonon_examples as RP
    monkeypatch.setattr(RP, "REGRESSION", {})
    ph = _ph({"G": [0, 0, 0, 390.0, 390.0, 390.0], "X": [300, 300, 430, 430, 560, 560]},
             eps=[[3.15, 0, 0], [0, 3.15, 0], [0, 0, 3.15]],
             born=[{"atom": 1, "Z": [[1.97, 0, 0], [0, 1.97, 0], [0, 0, 1.97]]},
                   {"atom": 2, "Z": [[-1.97, 0, 0], [0, -1.97, 0], [0, 0, -1.97]]}])
    # G -> X, then G -> L: a point next to Gamma, and Sangster's q = (0.1, 0.1, 0.1) 2 pi / a a fifth of the way to L
    ph["dispersion"]["x"] = [0, 0.02, 1, 1, 1.1, 1.2, 1.5]
    ph["dispersion"]["ticks"] = [{"x": 0, "label": "G"}, {"x": 1, "label": "X|G"}, {"x": 1.5, "label": "L"}]
    ph["dispersion"]["branches"] = [[0, 5, 300, 0, 50, 90, 200], [0, 5, 300, 0, 50, 90, 200],
                                    [0, 8, 430, 0, 60, 100, 300], [390, 391, 430, 390, 389, 388, 380],
                                    [390, 391, 560, 390, 389, 388, 380], [390, 712.0, 560, 712, 700, 690, 600]]
    ok, lines, n = RP.analyse("ph_mgo", ph, {})
    assert ok, lines
    assert n["lo_near_gamma"] == 712.0 and n["lo_gl_02"] == 700.0 and n["born"][0]["zxx"] == 1.97
    assert any(x.startswith("validation: LO at (0.1, 0.1, 0.1) 2pi/a (Sangster) 700.0 against 724.8") for x in lines)
    assert any(x.startswith("validation: LO at X (Sangster) 560.0 against 554.0") for x in lines)
    assert not any("LO next to Gamma" in x for x in lines)                         # no neutron point at Gamma


def test_the_ni_calibration_against_experiment_and_cu(monkeypatch):
    """Ni's X and L against Birgeneau et al. 1964 (within max(15 cm-1, 8 %)), and the Ni / Cu ratio as a reference."""
    import run_phonon_examples as RP
    ph = _ph({"G": [0, 0, 0], "X": [209.0, 209.0, 285.0], "L": [141.0, 141.0, 296.0]})
    ok, lines, _ = RP.analyse("ph_ni", ph, {})
    assert ok, lines
    assert any("X 285 cm-1 mode 285.0 against 285.2" in x for x in lines), lines
    assert any(x.startswith("reference (not a check): X Ni / Cu 1.21, 1.16") for x in lines), lines
    soft = _ph({"G": [0, 0, 0], "X": [170.0, 170.0, 285.0], "L": [141.0, 141.0, 296.0]})
    assert not RP.analyse("ph_ni", soft, {})[0]                  # X TA 19 % low: outside


def test_fd_si_against_dfpt_and_near_gamma():
    """fd_si: ph_si's recipe by finite displacements, checked against experiment and against ph_si's DFPT run
    (max(5 cm-1, 2 %)); the lowest frequency near Gamma reported (an imaginary acoustic dip flagged)."""
    import prayoga_dft.qe as Q
    import run_phonon_examples as RP
    _t, rec = RP.comparison_recipes()["fd_si"]
    n, issues = Q.normalize(rec)
    assert not Q.errors(issues) and n["phonons"]["method"] == "finite_displacement"
    assert n["phonons"]["nac"]["mode"] == "auto" and n["occupations"]["kind"] == "fixed"
    assert n["structure"] == Q.normalize(RP.recipes()["ph_si"][1])[0]["structure"]
    pts = {"G": [0, 0, 0, 514.5, 514.5, 514.5], "X": [139.0, 139.0, 410.0, 410.0, 461.0, 461.0],
           "L": [106.0, 106.0, 373.0, 413.5, 490.0, 490.0]}
    ph = _ph(pts, eps=[[14.0, 0, 0], [0, 14.0, 0], [0, 0, 14.0]])
    ok, lines, num = RP.analyse("fd_si", ph, {})
    assert ok, lines
    assert any(x.startswith("against DFPT: X 409.5 cm-1 (ph_si, DFPT) 410.0 against 409.5") and x.endswith("OK") for x in lines)
    assert num["near_gamma"]["min_cm1"] == 0.0 and any(x.startswith("near Gamma: lowest frequency 0.00") for x in lines)
    soft = _ph({**pts, "X": [125.0, 125.0, 410.0, 410.0, 461.0, 461.0]})
    assert not RP.analyse("fd_si", soft, {})[0]                  # X TA 10 % below DFPT: outside
    dip = _ph(pts)
    dip["dispersion"]["x"] = [0, 0.05, 1, 2]                      # a point next to Gamma, imaginary
    dip["dispersion"]["ticks"] = [{"x": 0, "label": "G"}, {"x": 1, "label": "X"}, {"x": 2, "label": "L"}]
    dip["dispersion"]["branches"] = [[0, -4.0, 139, 106], [0, -4.0, 139, 106], [0, 3, 410, 373], [514.5, 514, 410, 413.5],
                                     [514.5, 514, 461, 490], [514.5, 514, 461, 490]]
    lines = RP.analyse("fd_si", dip, {})[1]
    assert any("lowest frequency -4.00 cm-1" in x and "imaginary" in x for x in lines), lines


def test_the_finite_displacement_examples_and_their_memory_line():
    """fd_mgo (PAW, LO-TO), fd_nio_uv (U+V: ph.x cannot; a magnet) and fd_fe (expensive): valid recipes on the
    supercells chosen for them; the report's memory line puts the Check's arrays beside pw.x's own estimate."""
    import prayoga_dft.qe as Q
    import prayoga_dft.qe_phonopy as FD
    import run_phonon_examples as RP
    rec = RP.comparison_recipes()
    assert list(rec) == ["fd_si", "fd_mgo", "fd_nio_uv", "fd_fe"]
    for seed, (_t, r) in rec.items():
        n, issues = Q.normalize(r)
        assert not Q.errors(issues), (seed, [i.message for i in Q.errors(issues)])
        assert n["phonons"]["method"] == "finite_displacement" and not n.get("relax"), seed
    mgo = Q.normalize(rec["fd_mgo"][1])[0]
    assert FD.exact_points(FD.supercell_matrix(mgo), FD.labelled_points(mgo)) == ["G", "X", "W", "L"]
    nio = Q.normalize(rec["fd_nio_uv"][1])[0]
    assert nio["hubbard"]["v"] and FD.magnetic_moments(nio)[:2] == [0.5, -0.5]
    line = RP.memory_line({"memory_arrays_mb": 4224.0}, {"pw_memory_mb": 4280.0, "supercell_nprocs": 4})
    assert line == ("memory (a displaced supercell's SCF, the arrays): the Check 4.12 GB, pw.x's own estimate 4.18 GB "
                    "on 4 processes - Check / pw.x 0.99")
    assert RP.memory_line({"memory_arrays_mb": 1.0}, {}) is None


def test_the_script_runs_without_run_uv_examples(monkeypatch):
    """Copied alone into the container, the script still runs; only fd_nio_uv (dft-nio-uv's recipe) needs
    run_uv_examples.py beside it, and says so."""
    import sys
    import run_phonon_examples as RP
    monkeypatch.setitem(sys.modules, "run_uv_examples", None)            # import fails
    rec = RP.comparison_recipes()
    assert rec["fd_nio_uv"] is None and rec["fd_si"] and rec["fd_fe"]
    with pytest.raises(SystemExit, match="copy it into the container"):
        RP.main(["--user", "nobody@example.org", "--only", "fd_nio_uv", "--dry-run"], app=object())


def test_an_earlier_run_is_reused_only_for_the_same_run():
    """The script reuses the project's earlier run of a seed only when it ran the same recipe with the same supercell
    (fd_si: the 54-atom run was reused after the default became the 64-atom one)."""
    import run_phonon_examples as RP
    _t, rec = RP.comparison_recipes()["fd_si"]
    old = {"id": "j1", "params": {"recipe": rec}, "result": {"qe": {"phonons": {"supercell": [[3, 0, 0], [0, 3, 0], [0, 0, 3]]}}}}
    now = [[-2, 2, 2], [2, -2, 2], [2, 2, -2]]
    assert "had the supercell [[3, 0, 0]" in RP.rerun_reason(old, {"recipe": rec, "supercell": now})
    assert RP.rerun_reason(old, {"recipe": rec, "supercell": [[3, 0, 0], [0, 3, 0], [0, 0, 3]]}) is None
    other = dict(rec, name="another")
    assert RP.rerun_reason(old, {"recipe": other, "supercell": None}) == "the recipe changed since run j1"


def test_regression_and_references_from_the_examples():
    """The phonon examples' own files pass the analysis, regression included; Si's epsilon_inf against the DFT
    reference, Fe's soft modes reported against experiment without counting."""
    import json
    import run_phonon_examples as RP
    from prayoga_server import examples as EX
    seen = 0
    for example_id, seed in (("dft-ph-si", "ph_si"), ("dft-ph-mgo", "ph_mgo"), ("dft-ph-fe", "ph_fe")):
        ex = EX.get_example(example_id)
        if ex is None:
            continue
        with EX.unpacked(EX.dft_files(ex)["qe_phonons.json"]) as (path, _):
            with open(path, encoding="utf-8") as fh:
                ph = json.load(fh)
        ok, lines, n = RP.analyse(seed, ph, {})
        assert ok, lines
        assert any(x.startswith("regression:") for x in lines)
        if seed == "ph_si":
            # epsilon_inf: regression only (PBE overestimates it), experiment 11.9 as a reference line
            assert any(x.startswith("reference (not a check): epsilon_inf 14.027, +18 % against experiment 11.9")
                       for x in lines), lines
            assert any(x.startswith("regression: epsilon_inf") and x.endswith("OK") for x in lines), lines
        if seed == "ph_mgo":                            # He et al. 2014, n = 1.736, Z* derived through LO-TO
            assert any("TO at Gamma 396.5 against 396.0" in x for x in lines), lines
            assert any("Z*(Mg) 1.955 against 1.960" in x for x in lines), lines
            assert any("LO at (0.1, 0.1, 0.1) 2pi/a (Sangster) 696.0 against 724.8" in x for x in lines), lines
            assert any("LO at X (Sangster) 550.2 against 554.0" in x for x in lines), lines
            assert any(x.startswith("reference (not a check): LO along (qqq) 2pi/a") and "q 0.40 615.3 against 613.8"
                       in x for x in lines), lines                    # the paper's table row
        if seed == "ph_fe":
            assert sum(x.startswith("reference (not a check)") for x in lines) == 2, lines
        ph_bad = json.loads(json.dumps(ph))
        ph_bad["dispersion"]["branches"] = [[v * 1.05 for v in b] for b in ph_bad["dispersion"]["branches"]]
        assert not RP.analyse(seed, ph_bad, {})[0], seed                  # 5 % stiffer: caught by regression
        seen += 1
    if not seen:
        pytest.skip("examples/dft not in this checkout")


def test_the_dry_run_checks_the_three_on_the_server(env, tmp_path, client, alice, admin, capsys, monkeypatch):
    """The script's dry run through the API (stand-in UPF headers of the four files): every recipe passes the Check,
    with its q-points, ph.x's time and the queue."""
    import json
    import run_phonon_examples as RP
    from _qe_fixtures import make_library, upf_text
    lib = make_library(str(tmp_path / "pseudo"))
    for name, spec in {"Si.pbe-n-rrkjus_psl.1.0.0.UPF": ("Si", "US", "scalar", 4.0, 30.0, 240.0, [("3S", 0), ("3P", 1)]),
                       "Mg.pbe-n-kjpaw_psl.0.3.0.UPF": ("Mg", "PAW", "scalar", 10.0, 45.0, 360.0,
                                                        [("2S", 0), ("2P", 1), ("3S", 0)]),
                       "O.pbe-n-kjpaw_psl.0.1.UPF": ("O", "PAW", "scalar", 6.0, 50.0, 400.0, [("2S", 0), ("2P", 1)]),
                       "Fe.pbe-spn-kjpaw_psl.0.2.1.UPF": ("Fe", "PAW", "scalar", 16.0, 90.0, 1080.0,
                                                          [("3S", 0), ("3P", 1), ("4S", 0), ("3D", 2)]),
                       "ni_pbe_v1.4.uspp.F.UPF": ("Ni", "US", "scalar", 18.0, 40.0, 320.0,
                                                  [("3S", 0), ("3P", 1), ("4S", 0), ("3D", 2)]),
                       "Co_pbe_v1.2.uspp.F.UPF": ("Co", "US", "scalar", 17.0, 45.0, 360.0,
                                                  [("3S", 0), ("3P", 1), ("4S", 0), ("3D", 2)])}.items():
        with open(os.path.join(lib, name), "w") as fh:
            fh.write(upf_text(*spec))
    env(PRAYOGA_QE_AVAILABLE="true", PRAYOGA_QE_PSEUDO_DIRS=json.dumps([lib]), PRAYOGA_QE_NPROCS="4")
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    from prayoga_server.main import app
    assert RP.main(["--user", "alice@example.org", "--dry-run", "--no-save"], app=app) == 0
    out = capsys.readouterr()
    for seed in ("ph_si", "ph_mgo", "ph_fe"):
        assert f"  {seed}: 8 q-points" in out.err, out.err
    assert "| Si: phonons of a covalent crystal | not run (dry run) |" in out.out and "Check passed (dry run)" in out.out
    assert "| 8 q-points | " in out.out and " (ph.x) | " in out.out
    assert "ph_ni" not in out.err                                  # the calibration run: only when asked for
    assert RP.main(["--user", "alice@example.org", "--dry-run", "--no-save", "--only", "ph_ni"], app=app) == 0
    out = capsys.readouterr()
    assert "  ph_ni: 3 q-points" in out.err and "x1.75 for a magnet: an upper bound" in out.err, out.err
    assert RP.main(["--user", "alice@example.org", "--dry-run", "--no-save", "--only", "ph_co"], app=app) == 0
    assert "  ph_co: " in capsys.readouterr().err
    if importlib.util.find_spec("phonopy"):
        assert RP.main(["--user", "alice@example.org", "--dry-run", "--no-save", "--only", "fd_si"], app=app) == 0
        err = capsys.readouterr().err
        assert "  fd_si: supercell [[-2, 2, 2], [2, -2, 2], [2, 2, -2]] (64 atoms), 1 displaced supercell(s)" in err, err
        from prayoga_server import config
        monkeypatch.setattr(config, "container_cpus", lambda: (32, 0))   # NiO's 64-atom supercell: 24 processes
        env(PRAYOGA_QE_NPROCS="24")
        assert RP.main(["--user", "alice@example.org", "--dry-run", "--no-save", "--only", "fd_mgo"], app=app) == 0
        out = capsys.readouterr()
        assert "  fd_mgo: supercell [[-2, 2, 2]" in out.err
        assert "| 2 x 64 atoms | " in out.out and " (pw.x, supercells) | " in out.out, out.out   # not ph.x's column
        # NiO U+V (1.0.x): the Hubbard SCF's time (x4.9, the stack's run) no longer fits a 4 h job per supercell
        with pytest.raises(SystemExit) as e:
            RP.main(["--user", "alice@example.org", "--dry-run", "--no-save", "--only", "fd_nio_uv"], app=app)
        assert "fd_nio_uv: one displaced supercell (about 8." in str(e.value) and "does not fit in one job" in str(e.value)
