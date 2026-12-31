# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Disentanglement before wannier90.x and the automatic projections (phase W4b): prayoga_wannier.disentangle,
prayoga_wannier.projectability, the recipe fields windows.projectability and scdm.

* The interface readers and Omega_I: Wannier90's example 11 (silicon, 12 bands, the 4 valence bands frozen) gives
  the benchmark's Omega_I = 20.717106 bohr² from the subspace alone (b vectors and weights found from the .mmn).
* The subspace: with energy windows, the subspace found here is Wannier90's own (Omega_I and the projector), and the
  files rotated into it give Wannier90's spread and bands with num_bands = num_wann (wannier90.x needed).
* Projectability: projwfc.x's filproj read back; hybrids stand for their orbitals (sp3 -> s, p), single orbitals for
  themselves, spin-orbit states by l; the states frozen above max and left out below min.
* The recipe: projectability and SCDM fields checked; the .win of SCDM has auto_projections and no projections block,
  the .win after disentanglement num_bands = num_wann and no windows; pw2wannier90's SCDM keywords.
* With the programs (PRAYOGA_WANNIER_PSEUDO): silicon by projectability disentanglement (route A, 6³) - more
  localised than with the energy windows (Ω 14.5 against 17.4 Å²), valence bands as good - and SCDM for the four
  valence bands (isolated).
"""
import gzip
import os
import shutil

import numpy as np
import pytest

import _paths

from prayoga_wannier import disentangle as DS
from prayoga_wannier import projectability as PJ
from prayoga_wannier import recipe as RC

DATA = os.path.join(_paths.ROOT, "tests", "data", "wannier90_examples")
BOHR = 0.529177210903
needs_w90 = pytest.mark.skipif(shutil.which("wannier90.x") is None, reason="wannier90.x not on PATH")


def si11(tmp_path, keep_win=False):
    """The example's interface files unpacked into tmp_path as si.*, the k-points and the reciprocal lattice."""
    from prayoga_tb.wannier90 import parse_win
    from prayoga_wannier.win import parse_win_block
    for k in ("amn", "mmn", "eig"):
        with gzip.open(os.path.join(DATA, f"si11.{k}.gz"), "rb") as src, open(tmp_path / f"si.{k}", "wb") as dst:
            shutil.copyfileobj(src, dst)
    win = open(os.path.join(DATA, "si11.win"), encoding="utf-8").read()
    kpt = np.array([[float(x) for x in ln.split()[:3]] for ln in parse_win_block(win, "kpoints")])
    lat = parse_win(win)["lattice"]
    return win, kpt, 2 * np.pi * np.linalg.inv(lat).T


def test_readers_and_omega_i_of_the_benchmark(tmp_path):
    win, kpt, recip = si11(tmp_path)
    I = DS.read_interface(str(tmp_path / "si"), kpt_frac=kpt)
    assert I["amn"].shape == (64, 12, 12) and I["M"].shape == (64, 8, 12, 12) and I["eig"].shape == (64, 12)
    b, w = DS.bvector_weights(kpt, I["kb"], I["G"], recip)
    assert np.allclose(np.einsum("j,jp,jq->pq", w, b[0], b[0]), np.eye(3), atol=1e-8)
    I["amn"] = I["amn"][:, :, :4]                             # select_projections 1-4
    fr, keep = DS.state_masks(I["eig"], None, outer=[-1e3, 6.5], frozen=[-1e3, 6.5])
    assert (fr.sum(1) == 4).all() and (keep.sum(1) == 4).all()
    D = DS.disentangle(I, 4, frozen=fr, keep=keep, recip=recip)
    assert D["converged"] and abs(D["omega_i"] / BOHR ** 2 - 20.717105998) < 1e-5


def test_disentangle_with_free_states_lowers_omega_i(tmp_path):
    """Eight functions from 12 bands, valence frozen, the rest free: Omega_I goes down from the projected start and
    the frozen states stay in the subspace exactly."""
    win, kpt, recip = si11(tmp_path)
    I = DS.read_interface(str(tmp_path / "si"), kpt_frac=kpt)
    I["amn"] = I["amn"][:, :, 4:]                             # select_projections 5-12: atom-centred sp3
    fr, keep = DS.state_masks(I["eig"], None, outer=[-1e3, 17.0], frozen=[-1e3, 6.5])
    D = DS.disentangle(I, 8, frozen=fr, keep=keep, recip=recip, iterations=300)
    assert D["converged"] and D["history"][-1] < D["history"][0]
    for k in range(64):
        P = D["U"][k] @ D["U"][k].conj().T
        for n in np.where(fr[k])[0]:
            assert abs(P[n, n] - 1.0) < 1e-10                # frozen states inside the subspace
        if (~keep[k]).any():
            assert np.abs(P[~keep[k]][:, ~keep[k]]).max() < 1e-12      # states left out never enter
    R = DS.rotate(I, D)
    for k in (0, 17):                                        # the frozen energies are eigenvalues in the subspace
        for e in I["eig"][k][fr[k]]:
            assert np.abs(R["eig"][k] - e).min() < 1e-8
    with pytest.raises(ValueError, match="fewer than num_wann"):
        DS.disentangle(I, 8, frozen=fr, keep=fr, recip=recip)


@needs_w90
def test_same_subspace_and_model_as_wannier90(tmp_path):
    import prayoga_wannier as W
    win, kpt, recip = si11(tmp_path)
    w2 = win.replace("num_wann        =   4", "num_wann = 8").replace("select_projections 1 2 3 4",
                                                                       "select_projections 5-12")
    w2 = w2.replace("dis_win_max     =   6.5", "dis_win_max = 17.0")
    files = {k: str(tmp_path / f"si.{k}") for k in ("amn", "mmn", "eig")}
    r = W.run_files(w2, files, str(tmp_path / "w90"), seed="si", efermi=6.5)
    from prayoga_wannier.spin import gauge, read_chk
    chk = read_chk(os.path.join(r.workdir, "si.chk"))
    full = DS.read_interface(str(tmp_path / "si"), kpt_frac=kpt)
    I = dict(full, amn=full["amn"][:, :, 4:])               # the selected projections start the subspace
    fr, keep = DS.state_masks(I["eig"], None, outer=[-1e3, 17.0], frozen=[-1e3, 6.5])
    D = DS.disentangle(I, 8, frozen=fr, keep=keep, recip=recip, iterations=1000)
    assert abs(D["omega_i"] - chk["omega_invariant"]) < 1e-6 * D["omega_i"]          # the .chk keeps Å²
    V = gauge(chk)
    assert max(np.abs(V[k] @ V[k].conj().T - D["U"][k] @ D["U"][k].conj().T).max() for k in range(64)) < 1e-3
    # the rotated files: wannier90.x without disentanglement gives the same spread
    rot = tmp_path / "rot"
    rot.mkdir()
    DS.write_rotated(str(rot / "si"), DS.rotate(full, D))           # all 12 projections (select_projections)
    w3 = "\n".join(ln for ln in w2.splitlines() if not ln.strip().lower().startswith(("dis_", "num_bands")))
    w3 = "num_bands = 8\n" + w3
    r3 = W.run_files(w3, {k: str(rot / f"si.{k}") for k in ("amn", "mmn", "eig")}, str(tmp_path / "w90r"), seed="si",
                     efermi=6.5)
    o1, o2 = r.summary["wout"]["si"]["omega"]["Total"], r3.summary["wout"]["si"]["omega"]["Total"]
    assert abs(o1 - o2) < 1e-4 * o1
    kf = np.array([[0.1, 0.2, 0.3], [0.5, 0.0, 0.25]])
    from prayoga_wannier.quality import model_bands
    assert np.abs(model_bands(r.model(), kf) - model_bands(r3.model(), kf)).max() < 1e-3


# == projectability ===================================================================================================
def filproj(states, proj):
    """A projwfc.x filproj text: states [(atom, element, l, m)], proj (ns, nk, nb)."""
    ns, nk, nb = proj.shape
    lines = ["", "  header lines", f"{ns:8d}{nk:8d}{nb:8d}", "     F     F"]
    for s, (atom, el, l, m) in enumerate(states):
        lines.append(f"{s + 1:5d}{atom + 1:5d}  {el:<3s} 1S    1   {l}   {m}")
        for k in range(nk):
            for b in range(nb):
                lines.append(f"{k + 1:5d}{b + 1:5d}{proj[s, k, b]:14.10f}")
    return "\n".join(lines) + "\n"


def test_projectability_from_filproj(tmp_path):
    # one Si (s, pz, px, py) and one C (s): two k-points, three bands
    st = [(0, "Si", 0, 1), (0, "Si", 1, 1), (0, "Si", 1, 2), (0, "Si", 1, 3), (1, "C", 0, 1)]
    proj = np.zeros((5, 2, 3))
    proj[0, :, 0] = 0.5
    proj[1, :, 0] = 0.3
    proj[2, :, 1] = 0.6
    proj[3, :, 1] = 0.3
    proj[4, :, 2] = 0.9
    (tmp_path / "x.projwfc_up").write_text(filproj(st, proj))
    pj = PJ.read_filproj(str(tmp_path / "x.projwfc_up"))
    assert pj["states"][1] == (0, 1, 1) and pj["proj"].shape == (5, 2, 3)
    sp = ["Si", "C"]
    assert np.allclose(PJ.projectability(pj, sp, {"Si": ["sp3"]})[0], [0.8, 0.9, 0.0])
    assert np.allclose(PJ.projectability(pj, sp, {"Si": ["px"]})[0], [0.0, 0.6, 0.0])
    assert np.allclose(PJ.projectability(pj, sp, {"Si": ["sp2"]})[0], [0.5, 0.9, 0.0])   # s, px, py
    assert np.allclose(PJ.projectability(pj, sp, {"Si": ["s"], "C": ["s"]})[1], [0.5, 0.0, 0.9])
    assert np.allclose(PJ.projectability(pj, sp, {"C": ["s"]}, exclude_bands=[1]), [[0.0, 0.9]] * 2)
    with pytest.raises(ValueError, match="expert"):
        PJ.projectability(pj, sp, {"expert": ["f=0,0,0:s"]})
    # spin-orbit (j, mj) states carry no m: an orbital stands for its l
    pj_so = {"states": [(0, 1, None)], "proj": proj[2:3] + proj[3:4]}
    assert np.allclose(PJ.projectability(pj_so, sp, {"Si": ["pz"]})[0], [0.0, 0.9, 0.0])


def test_state_masks():
    E = np.array([[-5.0, 0.0, 3.0, 8.0]])
    p = np.array([[0.99, 0.5, 0.005, 0.97]])
    fr, keep = DS.state_masks(E, p, p_min=0.01, p_max=0.95)
    assert fr.tolist() == [[True, False, False, True]] and keep.tolist() == [[True, True, False, True]]
    fr, keep = DS.state_masks(E, p, p_min=0.01, p_max=0.95, frozen=[-1.0, 1.0], outer=[-10.0, 5.0])
    assert fr.tolist() == [[True, True, False, False]] and keep.tolist() == [[True, True, False, False]]


# == the recipe and the inputs ========================================================================================
def recipe(**kw):
    r = {"format": RC.FORMAT, "version": 1, "seed": "si", "source": {"dft_run": "d1"}, "mesh": [4, 4, 4],
         "projections": {"Si": ["sp3"]}, "num_bands": 12}
    r.update(kw)
    return r


SI = {"species": ["Si", "Si"], "lattice": [[0, 2.7155, 2.7155], [2.7155, 0, 2.7155], [2.7155, 2.7155, 0]],
      "frac": [[0, 0, 0], [0.25, 0.25, 0.25]]}


def codes(rec):
    return {i.code for i in RC.check_recipe(rec, structure=SI) if i.level == "error"}


def test_recipe_projectability_and_scdm():
    norm, _ = RC.normalize(recipe(windows={"projectability": {}}))
    assert norm["windows"] == {"projectability": {"min": 0.01, "max": 0.95}}
    assert not codes(recipe(windows={"projectability": {"min": 0.02, "max": 0.9}}))
    assert not codes(recipe(windows={"projectability": {}, "frozen": [-15, 1]}))
    assert "windows.projectability" in codes(recipe(windows={"projectability": {"min": 0.9, "max": 0.5}}))
    assert "windows.projectability_route" in codes(recipe(source={"upload": True}, windows={"projectability": {}}))
    assert "windows.projectability_projections" in codes(recipe(projections={"expert": ["f=0,0,0:s"]}, num_wann=1,
                                                               windows={"projectability": {}}))
    assert "windows.outer" in codes(recipe(windows={"frozen": [-1, 1]}))          # energies alone: outer needed
    s = recipe(projections=None, num_wann=4, num_bands=4, scdm={"entanglement": "isolated"})
    s.pop("projections")
    assert not codes(s)
    assert "scdm.num_wann" in codes({**s, "num_wann": "auto"})
    assert "scdm.isolated_bands" in codes({**s, "num_bands": 12})
    assert "scdm.mu" in codes({**s, "num_bands": 12, "num_wann": 8, "scdm": {"entanglement": "erfc", "sigma": 2},
                               "windows": {"outer": [-15, 17]}})
    assert "scdm.projections" in codes({**s, "projections": {"Si": ["sp3"]}})
    assert "scdm.route" in codes({**s, "source": {"upload": True}})


def test_win_and_pw2wannier90_for_scdm_and_the_subspace():
    from prayoga_wannier.qe import projwfc_input, pw2wannier90_input
    from prayoga_wannier.win import parse_win_keywords, write_win
    s = recipe(num_wann=8, scdm={"entanglement": "erfc", "mu": 1.0, "sigma": 2.0},
               windows={"outer": [-15.0, 17.0], "frozen": [-15.0, 1.0]})
    s.pop("projections")
    norm, issues = RC.normalize(s)
    assert not RC.errors(issues)
    st = {**SI, "cart": np.array(SI["frac"]) @ np.array(SI["lattice"])}
    w = write_win(norm, st, efermi=6.0)
    kw = parse_win_keywords(w)
    assert kw["auto_projections"].lower().startswith((".t", "t")) and "begin projections" not in w
    assert float(kw["dis_froz_max"]) == 7.0
    p2w = pw2wannier90_input("si", "pwscf", "./x", scdm=norm["scdm"], efermi=6.0)
    assert "scdm_proj = .true." in p2w and "scdm_entanglement = 'erfc'" in p2w and "scdm_mu = 7.0" in p2w
    pd, _ = RC.normalize(recipe(windows={"projectability": {}}, exclude_bands=[1]))
    w = write_win(pd, st, efermi=6.0)
    assert "dis_" not in w and parse_win_keywords(w)["num_bands"] == "12" and "exclude_bands" in w
    w = write_win(pd, st, efermi=6.0, subspace=True)
    kw = parse_win_keywords(w)
    assert kw["num_bands"] == "8" and "exclude_bands" not in w and "dis_" not in w and "precond" in kw
    assert "filproj = 'wannier_proj'" in projwfc_input("pwscf", "./x")


# == route A (programs needed) ========================================================================================
SLOW_A = pytest.mark.skipif(not (shutil.which("wannier90.x") and shutil.which("pw.x") and shutil.which("pw2wannier90.x")
                                 and shutil.which("projwfc.x") and os.environ.get("PRAYOGA_WANNIER_PSEUDO")),
                            reason="route A needs QE, Wannier90 and PRAYOGA_WANNIER_PSEUDO")


def _si_route_a(tmp_path, name, **rec):
    import prayoga_wannier as W
    from prayoga_dft.qe_library import PseudoLibrary
    from test_wannier_engine import _scf_text
    _, qrec = _scf_text()
    qrec["bands"]["nbnd"] = 16
    qrec["bands"]["path"]["points"] = [[0.5, 0.5, 0.5, 10, "L"], [0, 0, 0, 10, "G"], [0.5, 0, 0.5, 1, "X"]]
    r = {"format": RC.FORMAT, "version": 1, "seed": "si", "source": {"qe_recipe": qrec}, "mesh": [6, 6, 6],
         "projections": {"Si": ["sp3"]}, "num_bands": 12}
    r.update(rec)
    r = {k: v for k, v in r.items() if v is not None}
    return W.run(r, str(tmp_path / name), library=PseudoLibrary([os.environ["PRAYOGA_WANNIER_PSEUDO"]]),
                 nprocs=int(os.environ.get("PRAYOGA_QE_NP", "1")))


@SLOW_A
def test_route_a_projectability_disentanglement(tmp_path):
    r = _si_route_a(tmp_path, "pd", windows={"projectability": {"min": 0.01, "max": 0.95}})
    s = r.summary
    d = s["disentanglement"]
    assert d["method"] == "projectability" and d["seeds"]["si"]["converged"]
    assert d["seeds"]["si"]["frozen_per_k"][1] == 8                 # at Γ all eight sp3 states are frozen
    q = s["quality"]["si"]
    assert 14.0 < q["spreads"]["Total"] < 15.0                         # the windows give 17.4 Å² on 6³
    assert q["band_error_path"]["rms"] < 0.02                          # valence (up to E_F)
    assert os.path.exists(os.path.join(r.workdir, "si_dft.eig"))
    assert r.model().n_sites >= 2
    r2 = __import__("prayoga_wannier").restart(r.workdir, more_iterations={"localise": 10})
    assert r2.summary["wout"]["si"]["omega"]["Total"] <= s["wout"]["si"]["omega"]["Total"] + 1e-6


@SLOW_A
def test_route_a_scdm_valence(tmp_path):
    r = _si_route_a(tmp_path, "scdm", projections=None, num_wann=4, num_bands=4,
                    scdm={"entanglement": "isolated"})
    s = r.summary
    assert s["disentanglement"]["method"] == "scdm" and s["num_wann"] == 4
    q = s["quality"]["si"]
    assert q["band_error_mesh"]["max"] < 1e-3
    assert q["spreads"]["Total"] < 12.0                                # four bond-like functions
