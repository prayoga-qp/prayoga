# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Issue 40, with the real programs: the optical conductivity of a collinear run adds its two spin channels, each
run by postw90.x with one electron per state. A spin-degenerate model run as two identical channels must give the
spinless run's σ and JDOS (postw90.x's own default for a spinless run: two electrons per state) - this settles the
spin factor: postw90.x 3.1.0's kubo does NOT scale with num_elec_per_state (its DOS and BoltzWann do), so each
channel's kubo output is halved before the sum (test_postw90s_spin_factor checks that rule).

Slow: needs pw.x, pw2wannier90.x, wannier90.x, postw90.x and PRAYOGA_WANNIER_PSEUDO (a folder with a Si
pseudopotential); silicon sp3 on a 4³ mesh, a few minutes on two cores. The fast tests (a stand-in postw90.x) are in
test_properties_postw90.py."""
import glob
import os
import shutil
import zipfile

import numpy as np
import pytest

import _paths  # noqa: F401

PROGS = ("pw.x", "pw2wannier90.x", "wannier90.x", "postw90.x")
PSEUDO_DIR = os.environ.get("PRAYOGA_WANNIER_PSEUDO")


def _si_pseudo():
    if not PSEUDO_DIR:
        return None
    found = sorted(os.path.basename(p) for p in glob.glob(os.path.join(PSEUDO_DIR, "*"))
                   if os.path.basename(p).lower().startswith("si.") and p.lower().endswith(".upf"))
    return found[0] if found else None


pytestmark = pytest.mark.skipif(not (all(shutil.which(p) for p in PROGS) and _si_pseudo()),
                                reason="needs pw.x, pw2wannier90.x, wannier90.x, postw90.x and a Si pseudopotential "
                                       "in PRAYOGA_WANNIER_PSEUDO")


def _silicon(tmp):
    import prayoga_wannier as W
    from prayoga_dft.qe_library import PseudoLibrary
    from prayoga_wannier import recipe as RC
    lib = PseudoLibrary([PSEUDO_DIR])
    pseudo = _si_pseudo()
    ew, er = lib.cutoffs_level([pseudo], "low")
    qrec = {"format": "prayog-qe-recipe", "version": 1, "name": "Si",
            "structure": {"lattice": {"ibrav": 0, "vectors": [[0, 2.7155, 2.7155], [2.7155, 0, 2.7155],
                                                              [2.7155, 2.7155, 0]]},
                          "positions": "crystal", "atoms": [["Si", 0, 0, 0], ["Si", 0.25, 0.25, 0.25]]},
            "species": {"Si": {"pseudo": pseudo}}, "spin": "none",
            "cutoffs": {"ecutwfc": ew or 30.0, "ecutrho": er or 240.0}, "occupations": {"kind": "fixed"},
            "scf": {"kmesh": [6, 6, 6]},
            "bands": {"nbnd": 12, "path": {"units": "crystal_b", "points": [[0, 0, 0, 6, "G"], [0.5, 0, 0.5, 1, "X"]]}}}
    rec = {"format": RC.FORMAT, "version": 1, "seed": "si", "source": {"qe_recipe": qrec}, "mesh": [4, 4, 4],
           "projections": {"Si": ["sp3"]}, "num_bands": 12, "windows": {"outer": [-15.0, 12.0], "frozen": [-15.0, 1.0]},
           "postw90": {"keep_files": True}}
    return W.run(rec, str(tmp), library=lib, nprocs=int(os.environ.get("PRAYOGA_QE_NP", "2")))


def _as_two_channels(zip_path, out):
    """The spinless run's files as a collinear run's: si_up.* and si_dn.*, the same data in both."""
    with zipfile.ZipFile(zip_path) as src, zipfile.ZipFile(out, "w") as dst:
        for n in src.namelist():
            base = os.path.basename(n)
            if base.startswith("si.") and base.split(".")[-1].lower() in ("win", "chk", "eig", "mmn", "nnkp", "amn"):
                for ch in ("up", "dn"):
                    dst.writestr(base.replace("si.", f"si_{ch}.", 1), src.read(n))
    return out


@pytest.fixture(scope="module")
def silicon(tmp_path_factory):
    from prayoga_properties import engines
    from prayoga_properties.engines import postw90 as P9
    P9.PROGRAM = shutil.which("postw90.x")
    engines.status(refresh=True)
    tmp = tmp_path_factory.mktemp("si")
    r = _silicon(tmp / "run")
    base = {"seed": "si", "efermi": r.summary["efermi_eV"], "spin": False, "ryoo": False}
    two = {**base, "zip": _as_two_channels(r.files["postw90_zip"], str(tmp / "si2.zip")), "collinear": True,
           "seeds": ["si_up", "si_dn"]}
    return r, {**base, "zip": r.files["postw90_zip"]}, two


def test_postw90s_spin_factor(silicon):
    """What the halving in CollinearSession.kubo rests on: with num_elec_per_state 1 instead of 2, postw90.x halves
    its DOS and BoltzWann σ but not its kubo σ or JDOS; the JDOS integrates to 2 x N_occ x N_empty / V (4 x 4 for
    silicon sp3: the spin factor 2 is in). If a postw90 release changes this, this test says so."""
    from prayoga_properties.engines import postw90 as P9
    from prayoga_tb import load_model
    r, one, _ = silicon
    V = abs(np.linalg.det(np.asarray(load_model(r.files["model"]).lattice, float)))
    E, w = np.linspace(-15, 20, 701), np.linspace(0, 40, 401)
    got = {}
    for nes in (1, 2):
        with P9.Postw90Session(one, fixed=[f"num_elec_per_state = {nes}"]) as s:
            dos = np.trapezoid(s.dos([8, 8, 8], E, smearing=0.1), E)
            k = s.kubo([8, 8, 8], w, smearing=0.1)
            b = s.boltzwann([8, 8, 8], np.linspace(-0.5, 0.5, 3), [300.0], tau_fs=10.0)["sigma"][1, 0, 0, 0]
        got[nes] = (dos, np.trapezoid(k["jdos"], w), np.abs(k["S"]["xx"]).max(), b)
    print("num_elec_per_state 1 / 2:", got)
    assert got[2][0] == pytest.approx(16, rel=1e-3) and got[1][0] == pytest.approx(8, rel=1e-3)    # 8 functions
    assert got[1][3] == pytest.approx(got[2][3] / 2, rel=1e-6)
    assert got[1][1] == pytest.approx(got[2][1], rel=1e-9) and got[1][2] == pytest.approx(got[2][2], rel=1e-9)
    assert 0.85 * 32 / V < got[2][1] < 1.15 * 32 / V      # per Å³ with the spin factor 2 (16 / V without; the mesh
    # and the smearing move it by a few %: 0.79-0.86 here against 32 / V = 0.80)


def test_two_identical_channels_equal_the_spinless_run(silicon):
    import prayoga_properties as P
    from prayoga_tb import load_model
    r, one, two = silicon
    model = load_model(r.files["model"])
    inp = {"mesh": [12, 12, 12], "freqs": {"min": 0.0, "max": 8.0, "n": 81}, "smearing": "fixed", "width": 0.1}
    a = P.run(model, "optical.kubo", inp, w90=one)
    b = P.run(model, "optical.kubo", inp, w90=two)
    Sa, Sb = np.array(a["data"]["sigma_S"]["xx"]), np.array(b["data"]["sigma_S"]["xx"])
    ja, jb = np.array(a["data"]["jdos"]), np.array(b["data"]["jdos"])
    scale = np.abs(Sa).max()
    assert scale > 100 and ja.max() > 0                                     # silicon absorbs above its gap
    print(f"two channels / spinless: sigma {float(np.sum(Sb[0] * Sa[0]) / np.sum(Sa[0] ** 2)):.6f}, "
          f"JDOS {float(np.sum(jb * ja) / np.sum(ja ** 2)):.6f}")
    assert np.allclose(Sb, Sa, rtol=1e-6, atol=1e-9 * scale)
    assert np.allclose(jb, ja, rtol=1e-6, atol=1e-9 * ja.max())
    ch = b["data"]["channels"]
    assert np.allclose(np.array(ch["up"]["sigma_S"]["xx"]), Sa / 2, rtol=1e-6, atol=1e-9 * scale)
    assert np.allclose(np.array(ch["down"]["jdos"]), ja / 2, rtol=1e-6, atol=1e-9 * ja.max())
    chk = b["engine_info"]["sigma_A_check"]                                 # no spin-orbit: σ^A only noise
    assert max(chk["up"], chk["down"]) < 1e-3 * chk["scale_S"], chk
    assert not any("σ^A of a spin channel" in x for x in b["warnings"])
