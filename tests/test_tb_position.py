# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Position matrices r(R) of Wannier functions and the uniform electric field (phase W4d).

* The _tb.dat reader: H(R) as in the _hr.dat, r_mn(R) = <m 0 | r | n R> in Å; from_wannier keeps r per site pair and
  cell (TBModel.position_matrices), its on-site diagonal the orbital centres, through the file, supercells, from_model
  and a spin doubling.
* The field ``efield``: + E.(r - origin). On a chain whose second function sits next to the following atom (so the
  model moves it into that atom's cell), H(k) + E.r(k) of the model has the eigenvalues of Wannier90's own
  H(k) + E.r(k) at every k - the translation is only a change of basis. Without position matrices only the orbital
  centres shift (with a warning); along a periodic direction the field is refused.
* With wannier90.x: route B writes the _tb.dat and the model has the position matrices, r(0) diagonal = the .wout
  centres.
"""
import os
import shutil

import numpy as np
import pytest

import _paths

DATA = os.path.join(_paths.ROOT, "tests", "data", "wannier90_examples")
needs_w90 = pytest.mark.skipif(shutil.which("wannier90.x") is None, reason="wannier90.x not on PATH")
A = 3.0
RS = [(-1, 0, 0), (0, 0, 0), (1, 0, 0)]


def chain():
    """H(R), r(R) (Wannier90's basis) of a chain along x with two functions: w1 on the atom (z = 0), w2 at x = 2.9 Å,
    z = 0.4 Å (next to the atom of the following cell)."""
    c = np.array([[0.0, 0.0, 0.0], [2.9, 0.0, 0.4]])
    H = {R: np.zeros((2, 2), complex) for R in RS}
    H[(0, 0, 0)] = np.array([[0.2, -0.7], [-0.7, -0.3]], complex)
    H[(1, 0, 0)] = np.array([[-0.4, 0.15 + 0.05j], [-0.8, 0.1]], complex)
    H[(-1, 0, 0)] = H[(1, 0, 0)].conj().T
    r = {R: np.zeros((3, 2, 2), complex) for R in RS}
    r[(0, 0, 0)][:, 0, 0], r[(0, 0, 0)][:, 1, 1] = c[0], c[1]
    r[(0, 0, 0)][2, 0, 1] = r[(0, 0, 0)][2, 1, 0] = 0.25                    # the interband (Stark) elements
    r[(0, 0, 0)][0, 0, 1] = r[(0, 0, 0)][0, 1, 0] = 0.1
    r[(1, 0, 0)][2] = np.array([[0.0, 0.12], [0.3j, 0.0]])
    r[(-1, 0, 0)] = r[(1, 0, 0)].conj().transpose(0, 2, 1)
    return H, r, c


def files():
    H, r, c = chain()
    hr = ["written by test", f"{2:12d}", f"{3:12d}", "    1    1    1"]
    tb = ["written by test", f"{A:16.10f} 0 0", "0 10 0", "0 0 10", "2", "3", "    1    1    1"]
    for R in RS:
        tb += ["", f"{R[0]:5d}{R[1]:5d}{R[2]:5d}"]
        for n in range(2):
            for m in range(2):
                v = H[R][m, n]
                hr.append(f"{R[0]:5d}{R[1]:5d}{R[2]:5d}{m + 1:5d}{n + 1:5d}{v.real:14.8f}{v.imag:14.8f}")
                tb.append(f"{m + 1:5d}{n + 1:5d}{v.real:16.10f}{v.imag:16.10f}")
    for R in RS:
        tb += ["", f"{R[0]:5d}{R[1]:5d}{R[2]:5d}"]
        for n in range(2):
            for m in range(2):
                v = r[R][:, m, n]
                tb.append(f"{m + 1:5d}{n + 1:5d}" + "".join(f"{x.real:16.10f}{x.imag:16.10f}" for x in v))
    wout = "\n".join([" Lattice Vectors (Ang)", f"   a_1  {A:12.6f}{0:12.6f}{0:12.6f}",
                      f"   a_2  {0:12.6f}{10:12.6f}{0:12.6f}", f"   a_3  {0:12.6f}{0:12.6f}{10:12.6f}", "",
                      " |   Site       Fractional Coordinate          Cartesian Coordinate (Ang)     |",
                      " +----------------------------------------------------------------------------+",
                      " |  C    1      0.00000   0.00000   0.00000   |     0.00000   0.00000   0.00000    |",
                      " *----------------------------------------------------------------------------*", "",
                      " Final State"] +
                     [f"  WF centre and spread{k + 1:5d}  ( {x[0]:10.6f}, {x[1]:10.6f}, {x[2]:10.6f} )     1.000000"
                      for k, x in enumerate(c)] + ["  Sum of centres and spreads ( 0, 0, 0 )   0.0", ""])
    return "\n".join(hr) + "\n", "\n".join(tb) + "\n", wout


def model():
    from prayoga_tb.wannier90 import from_wannier
    hr, tb, wout = files()
    return from_wannier(hr, wout=wout, tb=tb, hop_cutoff=0)


def test_tb_reader_and_model_keep_r():
    from prayoga_tb.wannier90 import parse_hr, parse_tb
    hr, tb, wout = files()
    nw, Rs, deg, H, X = parse_tb(tb)
    _, Rh, _, Hh = parse_hr(hr)
    assert nw == 2 and (Rs == Rh).all() and np.abs(H - Hh).max() < 1e-7
    _, r, c = chain()
    assert np.allclose(X[:, 1], r[(0, 0, 0)]) and np.allclose(X[:, 2], r[(1, 0, 0)])
    m = model()
    pm = m.position_matrices
    assert m.n_sites == 1 and m.norbs(0) == 2
    for i in range(m.n_sites):                              # the on-site diagonal is the orbital centres
        d = np.real(np.diagonal(pm[(i, i, (0, 0, 0))], axis1=1, axis2=2)).T
        assert np.allclose(d, m.orbital_centres(i))
    assert np.allclose(m.orbital_centres(0)[1], [-0.1, 0.0, 0.4])            # w2 moved into the next atom's cell


def raw_eigs(kx, E, origin):
    H, r, c = chain()
    Hk = sum(np.exp(1j * kx * A * R[0]) * H[R] for R in RS)
    rk = sum(np.exp(1j * kx * A * R[0]) * r[R] for R in RS)
    V = sum(E[a] * rk[a] for a in range(3)) - (E @ origin) * np.eye(2)
    return np.linalg.eigvalsh(Hk + V)


@pytest.mark.parametrize("E", [[0, 0, 0.3], [0, 0.2, -0.1]])
def test_efield_with_r_equals_wannier90_basis(E):
    from prayoga_tb import apply
    m = model()
    E = np.array(E, float)
    mm = apply(m, [{"kind": "efield", "E": E.tolist()}])
    assert not mm.warnings
    origin = np.array(mm.provenance[-1]["origin"])
    _, _, c = chain()
    assert np.isclose(origin[2], c[:, 2].mean())
    for kx in (0.0, 0.4, 1.0, np.pi / A):
        assert np.allclose(np.linalg.eigvalsh(mm.bloch(np.array([kx, 0, 0]))), raw_eigs(kx, E, origin), atol=1e-9)
    # without the interband terms (the centres only) the bands differ
    diag = np.linalg.eigvalsh(m.bloch(np.zeros(3)) + np.diag((m.orbital_centres(0) - origin) @ E))
    assert np.abs(diag - raw_eigs(0.0, E, origin)).max() > 1e-3


def test_efield_checks_and_centres_only():
    from prayoga_tb import TBModel, apply
    m = model()
    with pytest.raises(ValueError, match="periodic direction"):
        apply(m, [{"kind": "efield", "E": [0.1, 0, 0]}])
    bare = TBModel.from_dict({**m.to_dict(), "matrices": {}})
    mm = apply(bare, [{"kind": "efield", "E": [0, 0, 0.5]}])
    assert any("orbital centres only" in w for w in mm.warnings)
    c = bare.orbital_centres(0)
    o = c.mean(axis=0)
    assert np.allclose(np.diag(mm.onsite(0)).real - np.diag(bare.onsite(0)).real, (c - o) @ [0, 0, 0.5])
    with pytest.raises(ValueError, match="V/Å"):
        apply(m, [{"kind": "efield", "E": [0, 1]}])


def test_position_matrices_survive(tmp_path):
    from prayoga_tb import TBModel, apply
    m = model()
    m.save(str(tmp_path / "m.json"))
    m2 = TBModel.load(str(tmp_path / "m.json"))
    assert all(np.allclose(m2.position_matrices[k], v, atol=1e-9) for k, v in m.position_matrices.items())
    sc = m.supercell([2, 1, 1])
    for i in range(sc.n_sites):
        d = np.real(np.diagonal(sc.position_matrices[(i, i, (0, 0, 0))], axis1=1, axis2=2)).T
        assert np.allclose(d, sc.orbital_centres(i))
    E = [0, 0, 0.3]
    k = np.array([0.3, 0, 0])                              # the field on the supercell folds the cell's bands
    e_sc = np.linalg.eigvalsh(apply(sc, [{"kind": "efield", "E": E, "origin": [0, 0, 0]}]).bloch(k))
    e1 = np.concatenate([np.linalg.eigvalsh(apply(m, [{"kind": "efield", "E": E, "origin": [0, 0, 0]}]).bloch(
        np.array([q, 0, 0]))) for q in (0.3, 0.3 + np.pi / A)])
    assert np.allclose(np.sort(e_sc), np.sort(e1), atol=1e-9)
    assert TBModel.from_model(m).position_matrices is not None
    # spin doubled (Zeeman first): r is diagonal in spin
    mz = apply(m, [{"kind": "zeeman", "B": [0, 0, 1.0], "orbital": False}, {"kind": "efield", "E": E}])
    assert mz.norbs(0) == 4 and not mz.warnings[1:]
    up = np.linalg.eigvalsh(apply(m, [{"kind": "efield", "E": E}]).bloch(k))
    assert np.allclose(np.linalg.eigvalsh(mz.bloch(k)).reshape(-1, 2).mean(axis=1), up, atol=1e-6)


@needs_w90
def test_route_b_model_has_position_matrices(tmp_path):
    import prayoga_wannier as W
    from prayoga_tb.wannier90 import parse_wout
    files_ = {k: os.path.join(DATA, f"si11.{k}.gz") for k in ("amn", "mmn", "eig")}
    win = open(os.path.join(DATA, "si11.win"), encoding="utf-8").read()
    r = W.run_files(win, files_, str(tmp_path / "b"), seed="si", efermi=6.5)
    assert os.path.exists(os.path.join(r.workdir, "si_tb.dat"))
    m = r.model()
    pm = m.position_matrices
    assert pm and max(np.abs(b).max() for k, b in pm.items() if k[0] != k[1] or any(k[2])) > 1e-3
    C = parse_wout(open(os.path.join(r.workdir, "si.wout")).read())["centres"]
    got = np.vstack([m.orbital_centres(i) for i in range(m.n_sites)])
    for c in C:                                            # every Wannier centre is an orbital centre (up to a cell)
        f = (got - c) @ np.linalg.inv(m.lattice)
        assert np.min(np.abs(f - np.rint(f)).max(axis=1)) < 1e-4


def test_gap_vs_electric_field_analysis():
    """The band-edge analysis "efield" (gap against a field across a 2D material): checked requests, refused for a
    3D model, the field along the layer normal; a monolayer's p_z gap does not open (both atoms in one plane)."""
    from prayoga_tb import load_model
    from prayoga_tb.analysis import analyse, check_request, points
    r = check_request({"analysis": "efield", "sweep": {"E_min": 0, "E_max": 0.2, "n": 3}})
    assert r["sweep"] == {"E_min": 0.0, "E_max": 0.2, "n": 3} and points(r) == 3
    with pytest.raises(ValueError, match="E_max != E_min"):
        check_request({"analysis": "efield", "sweep": {"E_min": 0.1, "E_max": 0.1}})
    with pytest.raises(ValueError, match="5 V/Å"):
        check_request({"analysis": "efield", "sweep": {"E_min": 0, "E_max": 9}})
    g = load_model(os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json"))
    out = analyse(g, {"analysis": "efield", "sweep": {"E_min": 0, "E_max": 0.2, "n": 2}, "mesh": 12,
                      "valleys": {"K": [1 / 3, 1 / 3, 0]}})
    assert out["x"] == "E" and np.allclose(np.abs(out["direction"]), [0, 0, 1])
    assert all(abs(row["gap"]) < 1e-6 for row in out["rows"]) and not out["position_matrices"]
    assert any("orbital centres only" in w for w in out["warnings"]) and any("screening" in w for w in out["warnings"])
    from prayoga_tb.bands import efield_sweep
    with pytest.raises(ValueError, match="2D material"):
        efield_sweep(model(), [0.0, 0.1])                     # the chain: only one periodic direction
