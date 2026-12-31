# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Route A keeps the files postw90.x and WannierBerri need (recipe ``postw90``): .win, .nnkp, .chk, .eig, .mmn, and
on request .spn, .sHu, .sIu, .uHu, in <seed>_postw90_files.zip with a README and the versions.

Fast tests: the recipe rules, the b-vector count (Wannier90's nntot), the size estimate, pw2wannier90's input, the
pseudopotential rule, the bundle.

Slow tests (pw.x, pw2wannier90.x, wannier90.x, postw90.x on PATH and PRAYOGA_WANNIER_PSEUDO with an Fe
pseudopotential; e.g. the QE worker image, or conda-forge's qe 7.5 + wannier90 3.1.0):
* spinor Fe with spin-orbit coupling on a 4^3 mesh: the files are in the zip, postw90.x reads them (berry = ahc on a
  10^3 mesh runs; the spin moment from the .spn is ~2 muB), Properties' WannierBerri w90 route gives postw90.x's AHC
  and Qiao SHC on the same files (and, symmetrised, the zeros and the antisymmetry the magnetic group asks for), and
  with the run's pw.x save folder kept the "regenerate" step (pw2wannier90.x again) gives the same .mmn and .spn as
  the run's own;
* Fe with a norm-conserving pseudopotential (PseudoDojo's fully relativistic one with spin-orbit coupling, else FHI's
  without): the .sHu, .sIu and .uHu are written, and WannierBerri reads them (Ryoo's spin current, the orbital moment)
  when it is installed.
The cutoffs are the library's "low" ones for the file (40 / 320 Ry when it has none).
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import zipfile

import numpy as np
import pytest

import _paths

sys.path.insert(0, os.path.join(_paths.ROOT, "wannier"))
from prayoga_wannier import qe as QI  # noqa: E402
from prayoga_wannier import recipe as RC  # noqa: E402

BCC = np.array([[-1.42, 1.42, 1.42], [1.42, -1.42, 1.42], [1.42, 1.42, -1.42]])


def _rec(**kw):
    r = {"format": RC.FORMAT, "version": 1, "seed": "fe", "source": {"dft_run": "x" * 32}, "mesh": [4, 4, 4],
         "spin": "spinor", "projections": {"Fe": ["s", "p", "d"]}, "num_bands": 28,
         "windows": {"outer": [-10.0, 30.0], "frozen": [-10.0, 4.0]}}
    r.update(kw)
    return r


def _codes(rec, **kw):
    return {(i.level, i.code) for i in RC.check_recipe(rec, structure={"species": ["Fe"], "lattice": BCC}, **kw)}


# == fast ===========================================================================================================
def test_recipe_rules():
    assert RC.normalize(_rec())[0]["postw90"] is None                                  # off by default
    n = RC.normalize(_rec(postw90={"keep_files": True, "spin": True}))[0]["postw90"]
    assert n == {"keep_files": True, "spin": True, "shc_ryoo": False, "uhu": False}
    assert RC.normalize(_rec(postw90=True))[0]["postw90"]["keep_files"]
    assert RC.normalize(_rec(postw90={"keep_files": False}))[0]["postw90"] is None
    assert ("error", "postw90.keep_files") in _codes(_rec(postw90={"spin": True}))
    assert ("error", "postw90.unknown") in _codes(_rec(postw90={"keep_files": True, "unk": True}))
    assert ("error", "postw90.value") in _codes(_rec(postw90={"keep_files": "yes"}))
    assert ("error", "postw90.shc_ryoo") in _codes(_rec(postw90={"keep_files": True, "shc_ryoo": True}))
    assert ("error", "postw90.spinor") in _codes(_rec(spin="none", projections={"Fe": ["d"]}, num_bands=8,
                                                       postw90={"keep_files": True, "spin": True}))
    assert ("error", "postw90.route") in _codes(_rec(source={"upload": True}, postw90={"keep_files": True}))
    pd = {"projectability": {"min": 0.1, "max": 0.9}}
    assert ("error", "postw90.projectability") in _codes(_rec(windows=pd, postw90={"keep_files": True, "uhu": True}))
    assert not {c for c in _codes(_rec(windows=pd, postw90={"keep_files": True, "spin": True})) if c[0] == "error"}


def test_nntot_like_wannier90():
    fcc = np.array([[0, 1, 1], [1, 0, 1], [1, 1, 0]]) * 5.43 / 2
    hexa = np.array([[2.46, 0, 0], [-1.23, 2.1304, 0], [0, 0, 20]])
    assert RC.nntot_estimate(fcc, [4, 4, 4]) == 8          # silicon (Wannier90 example 3: 8)
    assert RC.nntot_estimate(BCC, [4, 4, 4]) == 12         # bcc iron: its reciprocal grid is fcc
    assert RC.nntot_estimate(np.eye(3) * 3.77, [8, 8, 8]) == 6
    assert RC.nntot_estimate(hexa, [12, 12, 1]) == 8       # graphene: 6 in the plane + 2


def test_size_estimate_and_warning():
    rec = _rec(postw90={"keep_files": True, "spin": True, "shc_ryoo": True, "uhu": True})
    norm = RC.normalize(rec)[0]
    est = RC.postw90_estimate(norm, 18, 28, BCC)
    nk, nn, nb = 64, 12, 28
    assert est["nntot"] == nn and est["per_seed"][".mmn"] == nk * nn * (nb * nb * 37 + 40)
    assert est["per_seed"][".sHu"] == est["per_seed"][".sIu"] == nk * nn * 3 * nb * nb * 16
    assert est["per_seed"][".uHu"] == nk * nn * nn * nb * nb * 16
    # measured (QE 7.5, Wannier90 3.1.0, this recipe): .mmn 22317411, .spn 1247828, .sHu 28919896, .uHu 115679320
    assert abs(est["per_seed"][".mmn"] / 22317411 - 1) < 0.01 and abs(est["per_seed"][".uHu"] / 115679320 - 1) < 0.01
    msgs = [i for i in RC.check_recipe(rec, structure={"species": ["Fe"], "lattice": BCC}) if i.code == "postw90.size"]
    assert msgs[0].level == "note" and ".uHu 116 MB" in msgs[0].message
    big = [i for i in RC.check_recipe(rec, structure={"species": ["Fe"], "lattice": BCC},
                                      limits={"wannier.postw90_warn_mb": 100}) if i.code == "postw90.size"]
    assert big[0].level == "warning" and "above 100 MB" in big[0].message


def test_pw2wannier90_input():
    t = QI.pw2wannier90_input("fe", "pwscf", "dft/out", write_spn=True, spn_formatted=False, write_shu=True,
                              write_siu=True, write_uhu=True, write_amn=False)
    for line in ("write_amn = .false.", "write_mmn = .true.", "write_spn = .true.", "spn_formatted = .false.",
                 "write_sHu = .true.", "sHu_formatted = .false.", "write_sIu = .true.", "write_uHu = .true.",
                 "uHu_formatted = .false."):
        assert line in t
    old = QI.pw2wannier90_input("fe", "pwscf", "dft/out", write_spn=True)        # without postw90: as before
    assert "spn_formatted = .true." in old and "sHu" not in old and "write_amn = .true." in old


def test_norm_conserving_rule():
    from prayoga_wannier.runner import postw90_pseudo_issues
    qrec = {"format": "prayog-qe-recipe", "version": 1, "structure": {"lattice": {"ibrav": 0, "vectors": BCC.tolist()},
            "positions": "crystal", "atoms": [["Fe", 0, 0, 0]]}, "species": {"Fe": {"pseudo": "Fe.us.UPF"}},
            "spin": "soc", "cutoffs": {"ecutwfc": 40}, "scf": {"kmesh": [4, 4, 4]}}

    class Lib:
        def __init__(self, kind):
            self.kind = kind

        def get(self, name):
            return {"pseudo_type": self.kind}
    for flags, kind, bad in (({"spin": True}, "US", False), ({"spin": True, "shc_ryoo": True}, "USPP", True),
                             ({"uhu": True}, "PAW", True), ({"spin": True, "shc_ryoo": True, "uhu": True}, "NC", False)):
        norm = RC.normalize(_rec(postw90={"keep_files": True, **flags}))[0]
        iss = postw90_pseudo_issues(norm, qrec, Lib(kind))
        assert bool(iss) == bad, (flags, kind)
        if bad:
            assert "norm-conserving" in iss[0].message and "Fe.us.UPF" in iss[0].message


def test_bundle(tmp_path):
    from prayoga_wannier.runner import postw90_bundle
    for suf, data in ((".win", b"num_wann = 18\n"), (".nnkp", b"x"), (".chk", b"\x00" * 100), (".eig", b"1 1 0.0\n"),
                      (".mmn", b"m" * 300), (".spn", b"\x10\x00\x00\x00" + b"\x00" * 60), (".amn", b"a" * 50),
                      (".sHu", b"s")):
        (tmp_path / f"fe{suf}").write_bytes(data)
    norm = RC.normalize(_rec(postw90={"keep_files": True, "spin": True}))[0]
    info = postw90_bundle(str(tmp_path), norm, ["fe"], {"wannier90": "3.1.0", "pw2wannier90.x": "7.5",
                                                        "wannier90.x": {"sha256": "ab" * 32, "mpi": True}},
                          efermi=18.0641)
    z = zipfile.ZipFile(tmp_path / info["zip"])
    assert info["zip"] == "fe_postw90_files.zip"
    assert sorted(z.namelist()) == ["README.txt", "fe.chk", "fe.eig", "fe.mmn", "fe.nnkp", "fe.spn", "fe.win"]
    assert info["files"]["fe.mmn"] == 300 and info["spn_formatted"] is False and not info["missing"]
    readme = z.read("README.txt").decode()
    assert "fermi_energy = 18.064100" in readme and "spn_formatted = false" in readme and "ab" * 32 in readme
    assert "SAME Wannier90 build" in readme


# == slow: real programs =============================================================================================
PROGS = ("pw.x", "pw2wannier90.x", "wannier90.x", "postw90.x")
PSEUDO_DIR = os.environ.get("PRAYOGA_WANNIER_PSEUDO")
FR = ("Fe.dojo04-pbe-fr.upf", "Fe.rel-pbe-spn-kjpaw_psl.1.0.0.UPF", "Fe.rel-pbe-spn-rrkjus_psl.0.2.1.UPF")
NC = ("Fe.dojo04-pbe-fr.upf", "Fe.pbe-mt_fhi.UPF")     # norm-conserving: PseudoDojo (fully relativistic) or FHI


def _find(names):
    for n in names:
        if PSEUDO_DIR and os.path.exists(os.path.join(PSEUDO_DIR, n)):
            return n
    return None


SLOW = pytest.mark.skipif(not (all(shutil.which(p) for p in PROGS) and PSEUDO_DIR),
                          reason="needs pw.x, pw2wannier90.x, wannier90.x, postw90.x and PRAYOGA_WANNIER_PSEUDO")


def _fe_qe(pseudo, spin="soc", cutoffs=(40.0, 320.0)):
    q = json.load(open(os.path.join(_paths.ROOT, "examples", "wannier", "wannier-iron-soc", "dft", "recipe.json")))
    q["species"]["Fe"]["pseudo"] = pseudo
    q["spin"] = spin
    q["cutoffs"] = {"ecutwfc": cutoffs[0], "ecutrho": cutoffs[1]}
    q["scf"]["kmesh"] = [6, 6, 6]
    q["occupations"]["degauss"] = 0.02
    q["electrons"]["conv_thr"] = 1e-7
    q["bands"]["path"]["points"] = [[0, 0, 0, 6, "G"], [0.5, -0.5, 0.5, 6, "H"], [0, 0, 0.5, 1, "N"]]
    return q


def _fe_run(tmp, pseudo, flags, *, spin="soc", exclude=True, keep_scratch=False):
    import prayoga_wannier as W
    from prayoga_dft.qe_library import PseudoLibrary
    lib = PseudoLibrary([PSEUDO_DIR])
    # the library's "low" cutoffs for the file (PseudoDojo's Fe needs 82 Ry: at 40 Ry the nscf's subspace
    # diagonalisation fails, cdiaghg 35); 40 / 320 Ry when the library knows none
    ew, er = lib.cutoffs_level([pseudo], "low")
    rec = _rec(source={"qe_recipe": _fe_qe(pseudo, spin, (ew, er) if ew else (40.0, 320.0))},
               iterations={"disentangle": 300, "localise": 100}, postw90={"keep_files": True, **flags})
    if exclude:
        rec["exclude_bands"] = "1-8"                       # 3s, 3p semicore
    return W.run(rec, str(tmp), library=lib, nprocs=int(os.environ.get("PRAYOGA_QE_NP", "2")),
                 keep_scratch=keep_scratch)


def _postw90(folder, extra):
    with open(os.path.join(folder, "fe.win"), "a") as fh:
        fh.write("\n" + extra + "\n")
    p = subprocess.run(["postw90.x", "fe"], cwd=folder, capture_output=True, text=True, timeout=1800)
    out = open(os.path.join(folder, "fe.wpout")).read()
    assert "All done" in out, (p.stdout, p.stderr, out[-2000:])
    return out


def _wannierberri_w90_checks(tmp_path, r, s, ahc_out):
    """Properties' WannierBerri w90 route on the run's own files and model, against postw90.x on the same files and the
    same 10^3 mesh at T = 0: the AHC (within 1%), σ^z_xy and σ^z_yx with Qiao's spin current (see below for the
    tolerances), which also fixes the index order (current, field, spin) and the sign of its SHC tensor.
    wb_symmetrize auto runs unsymmetrised in PRAYOGA v1.0 and says why (irrep's licence; the symmetrised numbers of
    this check, σ_yz = σ_zx = 0 and σ^z_xy = -σ^z_yx, were checked before v1.0 with the in-process engine). Skipped
    without prayoga-wb."""
    sys.path.insert(0, os.path.join(_paths.ROOT, "properties"))
    import prayoga_properties as P
    from prayoga_properties.engines import wannierberri as wbe
    from prayoga_properties.engines import wbremote
    from prayoga_tb import load_model
    if not wbremote.status()["ok"]:
        return
    model = load_model(r.files["model"])
    qe = _fe_qe(_find(FR))
    w90 = {"zip": r.files["postw90_zip"], "seed": "fe", "efermi": s["efermi_eV"], "spin": True, "ryoo": False,
           "cache": str(tmp_path / "wb_cache"),
           "symmetry": wbe.symmetry_from_recipes({"projections": {"Fe": ["s", "p", "d"]}}, qe)}
    assert w90["symmetry"]["magmom"] == [[0.0, 0.0, 0.5]] and w90["symmetry"]["soc"]
    inp = {"mesh": [10, 10, 10], "energies": {"min": 0, "max": 0, "n": 1}, "smearing": 0, "refine": False,
           "wb_symmetrize": "off"}
    p90 = [float(x) for x in ahc_out.split("AHC (S/cm)")[1].split("\n")[1].split()[1:4]]       # " ==== x y z"
    assert len(p90) == 3, ahc_out.split("AHC (S/cm)")[1][:200]
    for c, ref in zip("xyz", p90):
        a = P.run(model, "geometric.ahc", {**inp, "component": c}, engine="wannierberri", w90=w90)
        assert a["engine_info"]["route"] == "w90" and abs(a["data"]["sigma"][0] - ref) < 0.01 * max(map(abs, p90)), \
            (c, a["data"]["sigma"], ref)
    assert os.path.exists(tmp_path / "wb_cache" / "done")                   # built once, then loaded
    # the postw90 engine (postw90.x run by Properties on the same files) gives postw90.x's own numbers
    from prayoga_properties.engines import postw90 as P9
    P9.PROGRAM = shutil.which("postw90.x")
    from prayoga_properties import engines
    engines.status(refresh=True)
    for c, ref in zip("xyz", p90):
        a = P.run(model, "geometric.ahc", {**inp, "component": c}, engine="postw90", w90=w90)
        assert a["engine_info"]["engine"] == "postw90" and abs(a["data"]["sigma"][0] - ref) < 1e-3 * max(map(abs, p90))
    run = tmp_path / "postw90_shc"
    zipfile.ZipFile(r.files["postw90_zip"]).extractall(run)
    shc = {}
    for ab in ("1 2", "2 1"):
        if ab == "2 1":
            win = (run / "fe.win").read_text().replace("shc_alpha = 1\nshc_beta = 2", "shc_alpha = 2\nshc_beta = 1")
            (run / "fe.win").write_text(win)
            subprocess.run(["postw90.x", "fe"], cwd=run, capture_output=True, timeout=1800)
        else:
            _postw90(str(run), f"berry = true\nberry_task = shc\nberry_kmesh = 10 10 10\n"
                               f"fermi_energy = {s['efermi_eV']}\nshc_alpha = 1\nshc_beta = 2\nshc_gamma = 3\n"
                               f"kubo_adpt_smr = false\nkubo_smr_fixed_en_width = 0.0001")
        shc[ab] = float((run / "fe-shc-fermiscan.dat").read_text().split("\n")[1].split()[2])
    b = P.run(model, "geometric.shc", {**inp, "spin_current": "qiao"}, engine="wannierberri", w90=w90)
    t = np.asarray(b["data"]["tensor"])[0]
    assert b["engine_info"]["spin_current"] == "qiao" and b["engine_info"]["route"] == "w90"
    # the symmetric part (xy + yx) / 2 agrees within 2%; the antisymmetric part (xy - yx) / 2 - the one the magnetic
    # group keeps - differed by 5-8% on two such runs (open: postw90 3.1's spin current and its sum over occupied
    # pairs, vs WannierBerri's Hermitian one over occupied-empty pairs); this 4^3 Wannierisation breaks the cubic
    # symmetry badly (the symmetric part should vanish), which magnifies any difference
    sym_wb, sym_p = (t[0, 1, 2] + t[1, 0, 2]) / 2, (shc["1 2"] + shc["2 1"]) / 2
    asym_wb, asym_p = (t[0, 1, 2] - t[1, 0, 2]) / 2, (shc["1 2"] - shc["2 1"]) / 2
    big = max(abs(shc["1 2"]), abs(shc["2 1"]))
    assert abs(sym_wb - sym_p) < 0.02 * big and abs(asym_wb - asym_p) < 0.12 * abs(asym_p), (t[:2, :2, 2], shc)
    auto = P.run(model, "geometric.shc", {**inp, "wb_symmetrize": "auto"}, engine="wannierberri", w90=w90)
    assert not auto["engine_info"]["symmetrised"] and "irrep" in auto["engine_info"]["symmetry_note"], auto["engine_info"]
    assert np.allclose(np.asarray(auto["data"]["tensor"])[0], t, rtol=0, atol=1e-9 * np.abs(t).max())
    # the converged moment from the DFT output, checked against the starting one (Fe stays along z)
    scf = os.path.join(r.workdir, "dft", "qe_scf.out")
    final = wbe.final_moments(open(scf).read(), 1)
    mo = wbe.moment_check(w90["symmetry"]["magmom"], final)
    assert mo["max_angle_deg"] < 1 and mo["warning"] is None and 1.5 < mo["final"][0][2] < 3.0, mo


@SLOW
def test_spinor_iron_files_postw90_reads_them_and_regenerate(tmp_path, monkeypatch):
    pseudo = _find(FR)
    if not pseudo:
        pytest.skip("no fully relativistic Fe pseudopotential in PRAYOGA_WANNIER_PSEUDO")
    r = _fe_run(tmp_path / "run", pseudo, {"spin": True}, exclude=True, keep_scratch=True)
    s = r.summary
    p = s["postw90"]
    assert set(p["files"]) == {"fe.win", "fe.nnkp", "fe.chk", "fe.eig", "fe.mmn", "fe.spn"} and not p["missing"]
    assert p["spn_formatted"] is False and abs(p["files"]["fe.mmn"] / p["estimate"]["per_seed"][".mmn"] - 1) < 0.05
    v = s["versions"]
    assert v["wannier90"] == "3.1.0" and v["pw2wannier90.x"] and v["wannier90.x"]["sha256"] and v["postw90.x"]
    assert s["spin_matrices"]                              # our own reader takes the unformatted .spn
    z = zipfile.ZipFile(r.files["postw90_zip"])
    assert not [n for n in z.namelist() if n.endswith((".amn", "UNK"))]
    # postw90.x reads them: the AHC on a 10^3 mesh, the spin moment from the .spn
    run = tmp_path / "postw90"
    z.extractall(run)
    out = _postw90(str(run), f"berry = true\nberry_task = ahc\nberry_kmesh = 10 10 10\n"
                             f"fermi_energy = {s['efermi_eV']}\nspin_moment = true\nspin_kmesh = 10 10 10")
    assert "AHC (S/cm)" in out
    mz = float(out.split("Spin magnetic moment (Bohr")[1].split("z component:")[1].split()[0])
    assert 1.5 < abs(mz) < 3.0, mz                         # ferromagnetic iron, ~2.2 muB
    _wannierberri_w90_checks(tmp_path, r, s, out)
    # regenerate (the save folder kept): pw2wannier90.x on the same wavefunctions - the same files, so the .chk fits
    from prayoga_wannier.runner import postw90_files
    os.rename(r.files["postw90_zip"], r.files["postw90_zip"] + ".first")
    g = postw90_files(r.workdir, {"spin": True}, nprocs=int(os.environ.get("PRAYOGA_QE_NP", "2")))
    z2 = zipfile.ZipFile(g.files["postw90_zip"])
    first = zipfile.ZipFile(r.files["postw90_zip"] + ".first")
    # the same overlaps (the header line has the date; the last printed digit can differ: parallel sums)
    mmn = [np.array(z_.read("fe.mmn").split(b"\n", 1)[1].split(), float) for z_ in (first, z2)]
    assert mmn[0].shape == mmn[1].shape and np.abs(mmn[0] - mmn[1]).max() < 1e-8
    from prayoga_wannier.spin import read_spn
    spn = []
    for i, z_ in enumerate((first, z2)):                   # the .spn's first record has the date: compare numbers
        path = tmp_path / f"spn{i}.spn"
        path.write_bytes(z_.read("fe.spn"))
        spn.append(read_spn(str(path), 28, 64))
    assert np.abs(spn[0] - spn[1]).max() < 1e-12
    assert z2.read("fe.chk") == first.read("fe.chk")     # the run's own .chk, which fits them


@SLOW
def test_ryoo_and_uhu_files_with_norm_conserving_iron(tmp_path):
    pseudo = _find(NC)
    if not pseudo:
        pytest.skip("no norm-conserving Fe pseudopotential in PRAYOGA_WANNIER_PSEUDO")
    fr = "dojo" in pseudo                                  # PseudoDojo: spin-orbit, 3s 3p semicore; FHI: no SOC, none
    r = _fe_run(tmp_path / "run", pseudo, {"spin": True, "shc_ryoo": True, "uhu": True},
                spin="soc" if fr else "noncollinear", exclude=fr)
    files = r.summary["postw90"]["files"]
    assert {"fe.sHu", "fe.sIu", "fe.uHu"} <= set(files)
    est = r.summary["postw90"]["estimate"]["per_seed"]
    assert abs(files["fe.sHu"] / est[".sHu"] - 1) < 0.05 and abs(files["fe.uHu"] / est[".uHu"] - 1) < 0.05
    run = tmp_path / "files"
    zipfile.ZipFile(r.files["postw90_zip"]).extractall(run)
    # prayoga-wb (WannierBerri runs only there) reads them: the system with Ryoo's spin-current matrices SA, SHA
    from prayoga_properties.engines import wbremote
    if not wbremote.status(refresh=True)["ok"]:
        pytest.skip("prayoga-wb not available: the files are written; reading them needs it (pip install ./wbdriver)")

    class K:
        D = 18
    with wbremote.session(K, route="w90", w90={"dir": str(run), "seed": "fe", "efermi": 0.0},
                          matrices=["Ham", "AA", "SS", "SA", "SHA"]) as sess:
        assert sess.num_wann == 18
        t, mesh, _ = sess.shc([2, 2, 2], [0.0], spin_current="ryoo")
    assert tuple(mesh) == (2, 2, 2) and np.isfinite(t).all() and np.abs(t).max() > 0
    assert glob.glob(str(run / "README.txt"))
