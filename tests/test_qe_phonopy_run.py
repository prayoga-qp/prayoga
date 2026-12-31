# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Running phonons by finite displacements (P4 part 2): pw.x's forces (scf_only), the displaced supercells in parts
with their forces file, and the last part's phonons from phonopy - with the stand-in programs of tests/fake_qe.py (an
Einstein solid of springs: every atom pulled back to its place) on hBN."""
import copy
import json
import os
import sys
import tempfile
import zipfile

import pytest

import _paths
from _qe_fixtures import make_library

import prayoga_dft.qe as Q
from prayoga_dft.qe_library import PseudoLibrary

pytest.importorskip("phonopy")
import prayoga_dft.qe_phonopy as FD  # noqa: E402
import prayoga_dft.qe_phonopy_run as FR  # noqa: E402
import prayoga_dft.qe_run as R  # noqa: E402

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_qe.py")
HBN = os.path.join(_paths.ROOT, "examples", "skfitter", "hbn-valley")
PROGRAMS = {p + ".x": [sys.executable, FAKE, p] for p in ("pw", "projwfc", "ph", "q2r", "matdyn")}
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(HBN, "qe_bands.xml")),
                                reason="needs examples/skfitter/hbn-valley")


@pytest.fixture(scope="module")
def lib():
    tmp = tempfile.TemporaryDirectory()
    yield PseudoLibrary([make_library(os.path.join(tmp.name, "pseudo"))])
    tmp.cleanup()


def hbn(**ph):
    r = copy.deepcopy(Q.load_template("hbn"))
    r["electrons"]["conv_thr"] = 1e-12
    r["phonons"] = dict({"method": "finite_displacement", "supercell": [3, 3, 1]}, **ph)
    return r


def kw(mode=""):
    root = _paths.ROOT
    env = dict(os.environ, FAKE_QE=mode, FAKE_QE_DATA=HBN, FAKE_QE_DELAY="0.001",
               PYTHONPATH=os.pathsep.join(os.path.join(root, d) for d in ("dft", "core", "branding")))
    return dict(programs=PROGRAMS, env=env, launcher=[], poll_s=0.02, prefix="hbn")


def test_pw_x_forces_are_read():
    """The totals (Ry/bohr -> eV/Angstrom), not the parts pw.x prints after them; the last block of a run."""
    text = ("     Forces acting on atoms (cartesian axes, Ry/au):\n\n"
            "     atom    1 type  1   force =     0.00100000    0.00000000   -0.00200000\n"
            "     atom    2 type  2   force =    -0.00100000    0.00000000    0.00200000\n"
            "     The non-local contrib.  to forces\n"
            "     atom    1 type  1   force =     9.0    9.0    9.0\n"
            "     atom    2 type  2   force =     9.0    9.0    9.0\n")
    f = R.read_forces(text, 2)
    assert f[0] == pytest.approx([0.025711, 0.0, -0.051422], rel=1e-4) and f[1][0] == pytest.approx(-0.025711, rel=1e-4)
    assert R.read_forces("no forces here", 2) is None and R.read_forces(text, 3) is None


def test_an_scf_on_its_own_gives_its_forces(lib, tmp_path):
    rows = FD.supercell_recipes(hbn())
    res = R.run_recipe(rows[0]["recipe"], str(tmp_path / "s"), lib, scf_only=True, **kw())
    f = res.summary["forces_eV_A"]
    assert len(f) == 18 and list(res.files) == ["qe_scf.out"] and "bands" not in res.summary["steps"]
    moved = rows[0]["atom"]
    v = rows[0]["vector"]
    assert sum(a * b for a, b in zip(f[moved], v)) < 0                      # pulled back towards its place
    assert [sum(x[k] for x in f) for k in range(3)] == pytest.approx([0, 0, 0], abs=1e-6)
    with pytest.raises(R.QERunError, match="printed no forces"):
        R.run_recipe(rows[0]["recipe"], str(tmp_path / "n"), lib, scf_only=True, **kw("noforces"))
    with pytest.raises(ValueError, match="scf_only"):
        R.run_recipe(dict(hbn(), phonons={"qmesh": [2, 2, 1]}), str(tmp_path / "p"), lib, scf_only=True, **kw())


def test_in_two_parts(lib, tmp_path):
    """Part 1: supercell 1's forces in qe_fd_forces.zip; part 2 (the last): supercell 2, the cell's own run and the
    phonons - the same qe_phonons.json as a DFPT run's (dispersion along the path, DOS of 3N modes, Gamma with the
    acoustic modes at 0), phonopy's file and the forces."""
    first = FR.run_part(hbn(), str(tmp_path / "p1"), lib, part={"start": 1, "last": 1, "final": False}, **kw())
    assert list(first.files) == [FR.FORCES_ZIP] and first.summary["phonons"]["done"] == [1]
    with zipfile.ZipFile(first.files[FR.FORCES_ZIP]) as z:
        assert set(z.namelist()) == {"forces.json", "disp_001_scf.out"}
        assert json.loads(z.read("forces.json"))["count"] == 2
    with pytest.raises(FR.FDError, match="supercell\\(s\\) 1 are missing"):
        FR.run_part(hbn(), str(tmp_path / "x"), lib, part={"start": 2, "last": 2, "final": True}, **kw())
    last = FR.run_part(hbn(), str(tmp_path / "p2"), lib,
                       part={"start": 2, "last": 2, "final": True, "forces_zip": first.files[FR.FORCES_ZIP]}, **kw())
    assert {"qe_phonons.json", FR.PHONOPY_FILE, FR.FORCES_ZIP, "qe_bands.xml", "qe_scf.out"} <= set(last.files)
    with zipfile.ZipFile(last.files[FR.FORCES_ZIP]) as z:
        assert {"disp_001_scf.out", "disp_002_scf.out"} <= set(z.namelist())
    res = json.load(open(last.files["qe_phonons.json"]))
    assert res["format"] == "prayoga-qe-phonons" and res["method"] == "finite_displacement"
    assert res["supercell_atoms"] == 18 and res["displacements"] == 2 and res["force_constants"] == "symfc"
    assert res["nac"] == "off" and not res["dielectric"]                    # a layer: no bulk LO-TO term
    d = res["dispersion"]
    assert [t["label"] for t in d["ticks"]][0] == "G" and len(d["branches"]) == 6 and len(d["x"]) > 50
    g = res["gamma"]
    assert g["asr_applied"] and g["frequencies_cm1"][:3] == pytest.approx([0, 0, 0], abs=0.5)
    assert min(g["frequencies_cm1"][3:]) > 100 and res["imaginary"] is None
    dos = res["dos"]
    de = dos["frequencies_cm1"][1] - dos["frequencies_cm1"][0]
    assert sum(dos["total"]) * de == pytest.approx(6.0, rel=0.05) and len(dos["atoms"]) == 2
    s = last.summary["phonons"]
    assert s["method"] == "finite_displacement" and s["done"] == [1, 2] and s["nac"] == "off"
    assert s["supercell_atoms"] == 18                                       # the run card's "supercell 18 atoms"
    steps = last.summary["steps"]                                           # this part's supercell SCFs: a step
    assert list(steps)[0] == "supercells" and steps["supercells"]["seconds"] == pytest.approx(s["seconds_per_supercell"][1])
    assert first.summary["steps"]["supercells"]["seconds"] == pytest.approx(first.summary["phonons"]["seconds_per_supercell"][0])


def test_the_lo_to_term_from_dft_or_given(lib, tmp_path, monkeypatch):
    """nac given: epsilon and the Born charges (charge neutrality applied) split LO from TO at Gamma, approached along
    the path; from DFPT (auto, for a bulk insulator): ph.x at Gamma in the cell's run (the stand-in's values)."""
    eps = [[4.5, 0, 0], [0, 4.5, 0], [0, 0, 2.0]]
    born = [[[2.7, 0, 0], [0, 2.7, 0], [0, 0, 0.8]], [[-2.7, 0, 0], [0, -2.7, 0], [0, 0, -0.8]]]
    res = FR.run_part(hbn(nac={"epsilon": eps, "born": born}), str(tmp_path / "g"), lib, **kw())
    out = json.load(open(res.files["qe_phonons.json"]))
    g = out["gamma"]
    assert out["nac"] == "given" and out["dielectric"] and g["epsilon"] == eps and g["born"][0]["Z"][0][0] == 2.7
    assert max(g["frequencies_cm1"]) > max(g["raw_frequencies_cm1"]) + 10          # LO above TO
    monkeypatch.setattr(FD, "nac_plan", lambda norm, pseudos=None: {"mode": "dfpt", "reason": "test"})
    res = FR.run_part(hbn(), str(tmp_path / "d"), lib, **kw())
    out = json.load(open(res.files["qe_phonons.json"]))
    assert out["nac"] == "dfpt" and out["gamma"]["epsilon"] and out["gamma"]["born"]
    assert "matdyn.freq" not in res.files and "qe_ph_dyn.zip" not in res.files       # ph.x's Gamma-only files left out


def test_forces_in_another_order_are_refused():
    n = Q.normalize(hbn())[0]
    rows = [{"atom": 5, "forces": [[0, 0, 0]] * 18}, {"atom": 0, "forces": [[0, 0, 0]] * 18}]
    with pytest.raises(FR.FDError, match="order"):
        FR.phonons_from_forces(n, rows, None, None, "off")
    with pytest.raises(FR.FDError, match="1 sets of forces for 2"):
        FR.phonons_from_forces(n, rows[:1], None, None, "off")


def test_the_memory_guard_names_its_worker_s_setting():
    """The small QE worker's limit is QE_SMALL_MEMORY: the guard says so (fd_si's 64-atom supercell, 4.18 GB on 4
    processes, against 4 GB)."""
    rep = {"nprocs": 4, "estimate_total_mb": 4280.0, "estimate_static_per_process_mb": 256.4,
           "estimate_max_per_process_mb": 1065.0}
    v = R.memory_check(rep, 4096.0, {}, "QE_SMALL_MEMORY")
    assert v["stop"] and "(4.0 GB, QE_SMALL_MEMORY)" in v["message"]
    assert "(4.0 GB, QE_MEMORY)" in R.memory_check(rep, 4096.0, {})["message"]
