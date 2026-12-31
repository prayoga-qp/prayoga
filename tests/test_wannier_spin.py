# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Spin matrices of spinor Wannier functions (phase W4): sigma(R) = <w_m0 | sigma | w_nR> from Wannier90's checkpoint
and pw2wannier90's .spn (prayoga_wannier.spin), kept with the model (TBModel.matrices["spin"]) and used by the Zeeman
and exchange modifiers.

* The readers: a checkpoint and a .spn written here in Wannier90's / pw2wannier90's layouts read back to the arrays
  they were written from (formatted and unformatted .spn); sigma(R) Fourier-transforms back to V(k)^dagger S(k) V(k)
  on the mesh; the restart route (the saved subspace spin) gives the same sigma(R).
* The model: from_wannier keeps sigma(R) per site pair and cell; the matrices survive the file, supercells,
  from_model and the scissor; a Zeeman field acts as (g muB / 2) B.sigma(k) on every k - also through the sigma
  elements between sites - and an exchange field uses each function's own sigma.
* With the programs installed (PRAYOGA_WANNIER_PSEUDO as for route A): non-collinear silicon, 16 spinor functions on
  4x4x4 - sigma(0) is +-1 along z, the elements between sites vanish, and on a mesh k-point a field splits every
  Kramers pair by g muB B (each level ε goes to ε ± g muB B / 2).
"""
import os
import shutil

import numpy as np
import pytest

import _paths  # noqa: F401

from scipy.io import FortranFile

PAULI = np.array([[[0, 1], [1, 0]], [[0, -1j], [1j, 0]], [[1, 0], [0, -1]]], dtype=complex)
MU_B = 5.7883818060e-5
rng = np.random.default_rng(7)


# == synthetic Wannier90 files ======================================================================================
def mesh(n):
    return np.array([[a / n, b / n, c / n] for a in range(n) for b in range(n) for c in range(n)])


def random_unitary(n):
    q, r = np.linalg.qr(rng.normal(size=(n, n)) + 1j * rng.normal(size=(n, n)))
    return q * (np.diag(r) / abs(np.diag(r)))


def fake_run(nk_side=2, nb=6, nw=4):
    """The arrays of a disentangled run: window flags, U_opt(k) (nb x nw, its rows the window's bands in order),
    U(k), and S(k) (3, nb, nb) Hermitian."""
    kpt = mesh(nk_side)
    nk = len(kpt)
    lwin = np.zeros((nk, nb), bool)
    uopt = np.zeros((nk, nb, nw), complex)
    u = np.zeros((nk, nw, nw), complex)
    S = np.zeros((nk, 3, nb, nb), complex)
    for k in range(nk):
        inside = np.sort(rng.choice(nb, size=nw + (k % 2), replace=False))
        lwin[k, inside] = True
        uopt[k, :len(inside)] = random_unitary(len(inside))[:, :nw]
        u[k] = random_unitary(nw)
        for a in range(3):
            M = rng.normal(size=(nb, nb)) + 1j * rng.normal(size=(nb, nb))
            S[k, a] = 0.5 * (M + M.conj().T)
    return {"kpt": kpt, "lwindow": lwin, "uopt": uopt, "u": u, "S": S, "nb": nb, "nw": nw, "mp": [nk_side] * 3}


def write_chk(path, run):
    nk, nb, nw = len(run["kpt"]), run["nb"], run["nw"]
    lat = np.diag([3.0, 4.0, 5.0])
    with FortranFile(path, "w") as f:
        f.write_record(np.array([b"written by the test".ljust(33)], dtype="S33"))
        f.write_record(np.array([nb], np.int32))
        f.write_record(np.array([0], np.int32))
        f.write_record(np.array([], np.int32))                                   # exclude_bands: none
        f.write_record(lat.reshape(-1, order="F"))
        f.write_record((2 * np.pi * np.linalg.inv(lat).T).reshape(-1, order="F"))
        f.write_record(np.array([nk], np.int32))
        f.write_record(np.array(run["mp"], np.int32))
        f.write_record(run["kpt"].reshape(-1))
        f.write_record(np.array([8], np.int32))
        f.write_record(np.array([nw], np.int32))
        f.write_record(np.array([b"postwann".ljust(20)], dtype="S20"))
        f.write_record(np.array([1], np.int32))                                  # have_disentangled
        f.write_record(np.array([1.25]))
        f.write_record(run["lwindow"].astype(np.int32).reshape(-1))              # lwindow(nb, nk), Fortran order
        f.write_record(run["lwindow"].sum(1).astype(np.int32))
        f.write_record(run["uopt"].transpose(0, 2, 1).reshape(-1))               # u_matrix_opt(nb, nw, nk)
        f.write_record(run["u"].transpose(0, 2, 1).reshape(-1))                  # u_matrix(nw, nw, nk)
        f.write_record(np.zeros(nw * nw * 8 * nk, complex))                      # m_matrix
        f.write_record(rng.normal(size=nw * 3))
        f.write_record(np.ones(nw))


def write_spn(path, S, formatted=True):
    nk, _, nb, _ = S.shape
    tri = [(m, n) for n in range(nb) for m in range(n + 1)]
    if formatted:
        lines = ["Created on the test", f"{nb:12d}{nk:12d}"]
        for k in range(nk):
            for m, n in tri:
                for a in range(3):
                    v = S[k, a, m, n]
                    lines.append(f"{v.real:26.16e}{v.imag:26.16e}")
        open(path, "w").write("\n".join(lines) + "\n")
    else:
        with FortranFile(path, "w") as f:
            f.write_record(np.array([b"Created on the test".ljust(60)], dtype="S60"))
            f.write_record(np.array([nb, nk], np.int32))
            for k in range(nk):
                f.write_record(np.array([[S[k, a, m, n] for a in range(3)] for m, n in tri]).reshape(-1))


def full_V(run):
    nk = len(run["kpt"])
    V = np.zeros((nk, run["nb"], run["nw"]), complex)
    for k in range(nk):
        P = np.zeros((run["nb"], run["nw"]), complex)
        inside = np.where(run["lwindow"][k])[0]
        P[inside] = run["uopt"][k, :len(inside)]
        V[k] = P @ run["u"][k]
    return V


# == the readers ======================================================================================================
@pytest.mark.parametrize("formatted", [True, False])
def test_chk_and_spn_read_back(tmp_path, formatted):
    from prayoga_wannier import spin as SP
    run = fake_run()
    write_chk(tmp_path / "x.chk", run)
    write_spn(tmp_path / "x.spn", run["S"], formatted)
    chk = SP.read_chk(str(tmp_path / "x.chk"))
    assert chk["num_bands"] == 6 and chk["num_wann"] == 4 and chk["num_kpts"] == 8 and chk["have_disentangled"]
    assert chk["checkpoint"] == "postwann" and chk["mp_grid"] == [2, 2, 2] and chk["exclude_bands"] == []
    assert np.allclose(chk["real_lattice"], np.diag([3.0, 4.0, 5.0]))
    assert (chk["lwindow"] == run["lwindow"]).all() and np.allclose(chk["u_matrix"], run["u"])
    assert np.allclose(SP.gauge(chk), full_V(run))
    S = SP.read_spn(str(tmp_path / "x.spn"), 6, 8)
    assert np.allclose(S, run["S"], atol=1e-12)
    with pytest.raises(ValueError, match="bands"):
        SP.read_spn(str(tmp_path / "x.spn"), 7, 8)


def test_sigma_R_transforms_back_on_the_mesh(tmp_path):
    """On the mesh's own R vectors (one per class), sum_R exp(2 pi i k.R) sigma(R) = V(k)^dagger S(k) V(k)."""
    from prayoga_wannier import spin as SP
    run = fake_run()
    write_chk(tmp_path / "x.chk", run)
    write_spn(tmp_path / "x.spn", run["S"])
    Rs = mesh(2) * 2                                                             # 0 / 1 along each axis
    sig = SP.spin_R_from_files(str(tmp_path / "x.chk"), Rs, spn_path=str(tmp_path / "x.spn"),
                               save_subspace=str(tmp_path / "x_spin_subspace.npz"))
    assert sig.shape == (3, 8, 4, 4)
    V = full_V(run)
    for k, kf in enumerate(run["kpt"]):
        back = np.einsum("r,armn->amn", np.exp(2j * np.pi * Rs @ kf), sig)
        direct = np.einsum("bm,abc,cn->amn", V[k].conj(), run["S"][k], V[k])
        assert np.allclose(back, direct, atol=1e-10)
    # sigma(-R) = sigma(R)^dagger needs -R in the set: check on the symmetric R set of a 3-point mesh
    run3 = fake_run(nk_side=3, nb=5, nw=4)
    write_chk(tmp_path / "y.chk", run3)
    write_spn(tmp_path / "y.spn", run3["S"])
    Rs3 = np.array([[a, b, c] for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)])
    s3 = SP.spin_R_from_files(str(tmp_path / "y.chk"), Rs3, spn_path=str(tmp_path / "y.spn"))
    for r, R in enumerate(Rs3):
        back = int(np.where((Rs3 == -R).all(1))[0][0])
        assert np.allclose(s3[:, r], s3[:, back].conj().transpose(0, 2, 1), atol=1e-12)
    # the restart route: no .spn, the saved subspace spin
    again = SP.spin_R_from_files(str(tmp_path / "x.chk"), Rs, subspace_path=str(tmp_path / "x_spin_subspace.npz"))
    assert np.allclose(again, sig, atol=1e-12)
    with pytest.raises(FileNotFoundError):
        SP.spin_R_from_files(str(tmp_path / "x.chk"), Rs)


# == the model ========================================================================================================
A = 3.0                                                                          # a chain along x


def chain_files(theta=0.4, off=0.02):
    """A one-site chain of spinor functions (up, down interleaved) whose spin is tilted by theta about y, with spin
    elements `off` to the neighbouring cells: the _hr.dat, the .wout and sigma(R) in the _hr.dat's order."""
    Rs = [(-1, 0, 0), (0, 0, 0), (1, 0, 0)]
    H = {(-1, 0, 0): -1.0 * np.eye(2), (0, 0, 0): 0.05 * PAULI[0] + 0.3 * PAULI[2], (1, 0, 0): -1.0 * np.eye(2)}
    rot = np.cos(theta / 2) * np.eye(2) - 1j * np.sin(theta / 2) * PAULI[1]
    sig = np.zeros((3, 3, 2, 2), complex)
    for a in range(3):
        sig[a, 1] = rot @ PAULI[a] @ rot.conj().T
        sig[a, 2] = off * (PAULI[a] + 0.5j * np.eye(2))
        sig[a, 0] = sig[a, 2].conj().T
    lines = ["written by test", f"{2:12d}", f"{3:12d}", "    1    1    1"]
    for R in Rs:
        for n in range(2):
            for m in range(2):
                v = H[R][m, n]
                lines.append(f"{R[0]:5d}{R[1]:5d}{R[2]:5d}{m + 1:5d}{n + 1:5d}{v.real:12.6f}{v.imag:12.6f}")
    wout = "\n".join([" Lattice Vectors (Ang)", f"   a_1  {A:12.6f}{0:12.6f}{0:12.6f}",
                      f"   a_2  {0:12.6f}{10:12.6f}{0:12.6f}", f"   a_3  {0:12.6f}{0:12.6f}{10:12.6f}", "",
                      " |   Site       Fractional Coordinate          Cartesian Coordinate (Ang)     |",
                      " +----------------------------------------------------------------------------+",
                      " |  Pt   1      0.00000   0.00000   0.00000   |     0.00000   0.00000   0.00000    |",
                      " *----------------------------------------------------------------------------*", "",
                      " Final State",
                      "  WF centre and spread    1  (   0.000000,   0.000000,   0.000000 )     1.000000",
                      "  WF centre and spread    2  (   0.000000,   0.000000,   0.000000 )     1.000000",
                      "  Sum of centres and spreads ( 0, 0, 0 )   0.0", ""])
    return "\n".join(lines) + "\n", wout, sig, H, Rs


def chain_model(**kw):
    from prayoga_tb.wannier90 import from_wannier
    hr, wout, sig, H, Rs = chain_files(**kw)
    return from_wannier(hr, wout=wout, spin="spinor", spinor_order="interleaved", hop_cutoff=0, spin_hr=sig), sig, Rs


def test_from_wannier_keeps_the_spin_matrices(tmp_path):
    from prayoga_tb import TBModel
    m, sig, Rs = chain_model()
    sp = m.spin_matrices
    assert set(sp) == {(0, 0, (0, 0, 0)), (0, 0, (1, 0, 0)), (0, 0, (-1, 0, 0))}
    assert np.allclose(sp[(0, 0, (0, 0, 0))], sig[:, 1], atol=1e-12)
    assert np.allclose(sp[(0, 0, (1, 0, 0))], sig[:, 2], atol=1e-12)
    m.save(str(tmp_path / "m.json"))
    m2 = TBModel.load(str(tmp_path / "m.json"))
    assert all(np.allclose(m2.spin_matrices[k], v, atol=1e-10) for k, v in sp.items())
    sc = m2.supercell([2, 1, 1])
    assert sc.n_sites == 2 and np.allclose(sc.spin_matrices[(0, 1, (0, 0, 0))], sig[:, 2], atol=1e-10)
    assert TBModel.from_model(m).spin_matrices is not None
    without = TBModel.load(str(tmp_path / "m.json"))
    assert without.kind == "wannier" and without.soc


def sigma_k(sig, Rs, kx):
    return np.einsum("r,armn->amn", np.exp(1j * kx * A * np.array([R[0] for R in Rs])), sig)


@pytest.mark.parametrize("B", [[0, 0, 3.0], [2.0, -1.0, 0.5]])
def test_zeeman_uses_sigma_on_every_k(B):
    from prayoga_tb import apply
    m, sig, Rs = chain_model()
    mm = apply(m, [{"kind": "zeeman", "B": B, "orbital": False}])
    assert not mm.warnings
    g = 2.0023193
    for kx in (0.0, 0.37, 1.1, np.pi / A):
        HZ = 0.5 * g * MU_B * np.einsum("a,amn->mn", np.array(B), sigma_k(sig, Rs, kx))
        exact = np.linalg.eigvalsh(m.bloch(np.array([kx, 0, 0])) + HZ)
        assert np.allclose(np.linalg.eigvalsh(mm.bloch(np.array([kx, 0, 0]))), exact, atol=1e-12)
    # the field's model keeps the spin matrices (another field on top uses them too)
    assert mm.spin_matrices is not None


def test_zeeman_without_matrices_warns_and_exchange_uses_sigma():
    from prayoga_tb import apply
    from prayoga_tb.wannier90 import from_wannier
    hr, wout, sig, H, Rs = chain_files(theta=0.4, off=0.0)
    bare = from_wannier(hr, wout=wout, spin="spinor", spinor_order="interleaved", hop_cutoff=0)
    w = apply(bare, [{"kind": "zeeman", "B": [0, 0, 1.0], "orbital": False}]).warnings
    assert any("pure spin up / spin down" in x for x in w)
    m, sig, Rs = chain_model(theta=0.4, off=0.0)
    E = 0.1
    ex = apply(m, [{"kind": "exchange", "energy": E, "direction": [0, 0, 1]}])
    k = np.array([0.3, 0, 0])
    exact = np.linalg.eigvalsh(m.bloch(k) + E * sig[2, 1])
    assert np.allclose(np.linalg.eigvalsh(ex.bloch(k)), exact, atol=1e-12)
    # tilted spins: different from the pure up / down exchange
    naive = np.linalg.eigvalsh(m.bloch(k) + E * PAULI[2])
    assert np.abs(exact - naive).max() > 1e-3


def test_scissor_keeps_the_spin_matrices():
    from prayoga_tb.modifiers import _scissor
    from prayoga_tb import TBModel
    m, sig, Rs = chain_model()
    lat = m.lattice.copy()
    # an insulating two-site version: a staggered on-site term opens a gap at the zone edge
    sc = m.supercell([2, 1, 1])
    on = [sc.onsite(0) + 2.0 * np.eye(2), sc.onsite(1) - 2.0 * np.eye(2)]
    hops = dict(sc._hop)
    ins = TBModel(lattice=sc.lattice, species=sc.species, frac_coords=sc.frac_coords, site_orbitals=sc.site_orbitals,
                  onsite=on, hoppings=hops, spinful=True, soc=True, efermi=0.0, kind="wannier",
                  matrices={"spin": sc.spin_matrices})
    w = []
    out = _scissor(ins, {"kind": "scissor", "delta": 0.5, "mesh": [8, 1, 1]}, w)
    assert out.spin_matrices is not None and len(out.spin_matrices) == len(ins.spin_matrices)
    assert lat.shape == (3, 3)


# == route A, spinors (programs needed) ===============================================================================
SLOW_A = pytest.mark.skipif(not (shutil.which("wannier90.x") and shutil.which("pw.x") and shutil.which("pw2wannier90.x")
                                 and os.environ.get("PRAYOGA_WANNIER_PSEUDO")),
                            reason="route A needs pw.x, pw2wannier90.x, wannier90.x and PRAYOGA_WANNIER_PSEUDO")


@SLOW_A
def test_route_a_spinor_silicon(tmp_path):
    import prayoga_wannier as W
    from prayoga_tb import apply
    from prayoga_wannier import recipe as RC
    from prayoga_wannier.runner import _eig_on_mesh
    from prayoga_wannier.win import parse_win_keywords
    from prayoga_dft.qe_library import PseudoLibrary
    from test_wannier_engine import _scf_text
    _, qrec = _scf_text()
    qrec["spin"] = "noncollinear"
    qrec["bands"]["nbnd"] = 24
    qrec["bands"]["path"]["points"] = [[0.5, 0.5, 0.5, 10, "L"], [0, 0, 0, 10, "G"], [0.5, 0, 0.5, 1, "X"]]
    rec = {"format": RC.FORMAT, "version": 1, "seed": "si", "spin": "spinor", "source": {"qe_recipe": qrec},
           "mesh": [4, 4, 4], "projections": {"Si": ["sp3"]}, "num_bands": 24,
           "windows": {"outer": [-15.0, 12.0], "frozen": [-15.0, 1.0]}}
    r = W.run(rec, str(tmp_path / "a"), library=PseudoLibrary([os.environ["PRAYOGA_WANNIER_PSEUDO"]]),
              nprocs=int(os.environ.get("PRAYOGA_QE_NP", "1")))
    s = r.summary
    assert s["spin"] == "spinor" and s["spin_matrices"] and s["num_wann"] == 16
    sd = s["quality"]["si"]["spin_degeneracy"]                                     # W4e: Kramers pairs on the path
    assert sd["expected"] and sd["where"] == "path" and 0 <= sd["max_split"] < 0.05
    assert os.path.exists(os.path.join(r.workdir, "si_spin_subspace.npz"))
    assert not os.path.exists(os.path.join(r.workdir, "si.spn"))                    # dropped with the interface
    m = r.model()
    sp = m.spin_matrices
    on = [np.real(np.diagonal(sp[(i, i, (0, 0, 0))][2])) for i in range(m.n_sites)]
    assert all(np.allclose(np.abs(d), 1.0, atol=1e-3) for d in on)                   # no spin-orbit: pure spins
    assert max(np.abs(b).max() for (i, j, R), b in sp.items() if i != j or any(R)) < 1e-3
    # on a mesh k-point a field along z splits every Kramers pair by g muB B
    kw = parse_win_keywords(open(os.path.join(r.workdir, "si.win")).read())
    kf = _eig_on_mesh(os.path.join(r.workdir, "si.eig"), kw)["k_frac"][5]
    k = kf @ (2 * np.pi * np.linalg.inv(m.lattice).T)
    B = 20.0
    mm = apply(m, [{"kind": "zeeman", "B": [0, 0, B], "orbital": False}])
    E0 = np.linalg.eigvalsh(m.bloch(k))[0::2]                                       # Kramers pairs, no SOC
    z = 0.5 * 2.0023193 * MU_B * B
    assert np.allclose(np.linalg.eigvalsh(mm.bloch(k)), np.sort(np.r_[E0 - z, E0 + z]), atol=0.01 * z)
    # a restart rebuilds sigma from the saved subspace spin
    r2 = W.restart(r.workdir, more_iterations={"localise": 10})
    assert r2.summary["spin_matrices"]
