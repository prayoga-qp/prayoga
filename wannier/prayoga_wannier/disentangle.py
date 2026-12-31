# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Disentanglement done here, before wannier90.x (phase W4b): the subspace of num_wann states per k of Souza, Marzari
and Vanderbilt (2001) - the one that changes least from k to k (smallest Omega_I) - with the states frozen into it and
the states left out chosen state by state, not only by energy windows. With states chosen by their projectability
onto the projections' atomic orbitals this is projectability disentanglement (Qiao, Pizzi and Marzari, 2023):

    frozen   p >= p_max (or inside the frozen energy window)  - kept exactly, the model reproduces them
    out      p <  p_min (or outside the outer energy window)  - never mixed in
    free     the rest                                         - mixed in as Omega_I asks

Wannier90 3.1 takes only energy windows, so the subspace is found here and the interface files are rotated into it:
num_bands = num_wann afterwards (the eigenstates of H in the subspace, its .amn, .mmn and .eig - and the .spn of
spinors), and wannier90.x then only localises. With energy windows alone this gives Wannier90's own subspace (tested).

    I = read_interface("si")                      # .eig, .amn, .mmn (and .spn) of a seed
    frozen, keep = state_masks(I["eig"], p, p_min=0.01, p_max=0.95)
    D = disentangle(I, num_wann=8, frozen=frozen, keep=keep, recip=recip)    # {"U": (nk, nb, nw), "omega_i": ...}
    write_rotated("si", I, D)                       # the files for a wannier90.x run with num_bands = num_wann
"""
from __future__ import annotations

import os
from typing import Optional

import numpy as np

from .files import open_text


# == the interface files ===========================================================================================
def read_eig(path: str, nb: int, nk: int) -> np.ndarray:
    d = np.loadtxt(path)
    E = np.zeros((nk, nb))
    E[d[:, 1].astype(int) - 1, d[:, 0].astype(int) - 1] = d[:, 2]
    return E


def read_amn(path: str) -> np.ndarray:
    """(nk, nb, nproj): A_mn(k) = <psi_mk | g_n>."""
    with open_text(path) as fh:
        fh.readline()
        nb, nk, npj = (int(x) for x in fh.readline().split()[:3])
        d = np.loadtxt(fh)
    A = np.zeros((nk, nb, npj), complex)
    m, n, k = (d[:, i].astype(int) - 1 for i in range(3))
    A[k, m, n] = d[:, 3] + 1j * d[:, 4]
    return A


def read_mmn(path: str) -> dict:
    """{"M": (nk, nntot, nb, nb) <u_mk | u_n,k+b>, "kb": (nk, nntot) index of k+b, "G": (nk, nntot, 3)}."""
    with open_text(path) as fh:
        fh.readline()
        nb, nk, nn = (int(x) for x in fh.readline().split()[:3])
        lines = fh.read().split("\n")
    M = np.zeros((nk, nn, nb, nb), complex)
    kb = np.zeros((nk, nn), int)
    G = np.zeros((nk, nn, 3), int)
    count = {}
    pos = 0
    block = nb * nb
    for _ in range(nk * nn):
        while not lines[pos].strip():
            pos += 1
        h = [int(x) for x in lines[pos].split()]
        k, k2 = h[0] - 1, h[1] - 1
        j = count.get(k, 0)
        count[k] = j + 1
        kb[k, j], G[k, j] = k2, h[2:5]
        vals = np.array(" ".join(lines[pos + 1:pos + 1 + block]).split(), float).reshape(block, 2)
        M[k, j] = (vals[:, 0] + 1j * vals[:, 1]).reshape(nb, nb).T          # m fastest: M[m, n]
        pos += 1 + block
    return {"M": M, "kb": kb, "G": G}


def read_interface(seed: str, *, kpt_frac: np.ndarray, spn: bool = False) -> dict:
    """The .eig, .amn and .mmn of a seed (path without suffix), and with spn=True the .spn (spinors)."""
    A = read_amn(seed + ".amn")
    nk, nb, _ = A.shape
    mm = read_mmn(seed + ".mmn")
    out = {"eig": read_eig(seed + ".eig", nb, nk), "amn": A, **mm, "kpt": np.asarray(kpt_frac, float)}
    if spn and os.path.exists(seed + ".spn"):
        from .spin import read_spn
        out["spn"] = read_spn(seed + ".spn", nb, nk)
    return out


def bvector_weights(kpt: np.ndarray, kb: np.ndarray, G: np.ndarray, recip: np.ndarray) -> tuple:
    """(b (nk, nntot, 3) Cartesian, 1/Å; w (nntot,)): the b vectors of the .mmn and weights for which
    sum_b w_b b_i b_j = delta_ij (Wannier90's B1 condition), shell by shell (|b|)."""
    b = (kpt[kb] + G - kpt[:, None, :]) @ recip                          # (nk, nn, 3)
    b0 = b[0]
    lens = np.linalg.norm(b0, axis=1)
    shells = []
    for L in lens:
        if not any(abs(L - s) < 1e-5 * max(1.0, L) for s in shells):
            shells.append(L)
    shells.sort()
    of = np.array([int(np.argmin([abs(L - s) for s in shells])) for L in lens])
    idx = [(0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2)]
    Amat = np.array([[sum(b0[j, p] * b0[j, q] for j in range(len(b0)) if of[j] == s) for s in range(len(shells))]
                     for p, q in idx])
    rhs = np.array([1.0, 1.0, 1.0, 0.0, 0.0, 0.0])
    ws, *_ = np.linalg.lstsq(Amat, rhs, rcond=None)
    if np.abs(Amat @ ws - rhs).max() > 1e-6:
        raise ValueError("the b vectors of the .mmn do not satisfy the completeness relation")
    return b, ws[of]


# == choosing the states ===========================================================================================
def state_masks(E: np.ndarray, p: Optional[np.ndarray], *, p_min: Optional[float] = None,
                p_max: Optional[float] = None, outer=None, frozen=None) -> tuple:
    """(frozen, keep) boolean (nk, nb). Outside the outer window nothing is kept; inside it a state is frozen when
    p >= p_max or it lies in the frozen window, and kept when frozen or p >= p_min. Energies and windows in the same
    units and zero (absolute eV)."""
    inside = np.ones(E.shape, bool) if outer is None else (E >= outer[0]) & (E <= outer[1])
    fr = np.zeros(E.shape, bool)
    if p is not None and p_max is not None:
        fr |= p >= p_max
    if frozen is not None:
        fr |= (E >= frozen[0]) & (E <= frozen[1])
    fr &= inside
    keep = inside & (fr | (p >= p_min if (p is not None and p_min is not None) else True))
    return fr, keep


# == the subspace ==================================================================================================
def _top(Z: np.ndarray, n: int) -> np.ndarray:
    """The n eigenvectors of the Hermitian Z with the largest eigenvalues (columns)."""
    w, v = np.linalg.eigh(0.5 * (Z + Z.conj().T))
    return v[:, ::-1][:, :n]


def disentangle(I: dict, num_wann: int, *, frozen: np.ndarray, keep: np.ndarray, recip: np.ndarray,
                iterations: int = 500, mix: float = 0.5, tol: float = 1e-10, window: int = 3) -> dict:
    """The optimal subspace (Souza, Marzari, Vanderbilt 2001), as Wannier90's dis_extract: start from the projection
    of the trial functions (frozen states first), then at every k the num_wann - n_frozen eigenvectors of
    Z(k) = sum_b w_b M(k,b) P(k+b) M(k,b)^dagger on the free states (Z mixed with the previous one, ratio ``mix``)
    until Omega_I changes by less than ``tol`` for ``window`` iterations. Returns {"U": (nk, nb, nw), "omega_i": Å²,
    "history": [...], "iterations": n, "converged": bool}."""
    A, M, kb = I["amn"], I["M"], I["kb"]
    nk, nb, _ = A.shape
    nw = int(num_wann)
    _, wb = bvector_weights(I["kpt"], kb, I["G"], recip)
    nfz = frozen.sum(1)
    nkeep = keep.sum(1)
    if (nkeep < nw).any():
        k = int(np.argmax(nkeep < nw))
        raise ValueError(f"k-point {k + 1}: only {int(nkeep[k])} states are kept, fewer than num_wann = {nw}")
    if (nfz > nw).any():
        k = int(np.argmax(nfz > nw))
        raise ValueError(f"k-point {k + 1}: {int(nfz[k])} states are frozen, more than num_wann = {nw}")
    free = [np.where(keep[k] & ~frozen[k])[0] for k in range(nk)]
    fz = [np.where(frozen[k])[0] for k in range(nk)]
    U = np.zeros((nk, nb, nw), complex)
    for k in range(nk):                                    # the start: frozen states + the trial functions' projection
        U[k, fz[k], np.arange(len(fz[k]))] = 1.0
        nfree = nw - len(fz[k])
        if nfree:
            Af = A[k][free[k]]                               # (n_free_states, nproj)
            U[k, free[k], len(fz[k]):] = _top(Af @ Af.conj().T, nfree)

    def omega_i(U):
        tot = 0.0
        for k in range(nk):
            for j in range(M.shape[1]):
                O = U[k].conj().T @ M[k, j] @ U[kb[k, j]]
                tot += wb[j] * (nw - np.sum(np.abs(O) ** 2))
        return tot / nk

    hist = [omega_i(U)]
    Zin = [None] * nk
    conv, it = False, 0
    for it in range(1, iterations + 1):
        newU = U.copy()
        for k in range(nk):
            nfree = nw - len(fz[k])
            if not nfree:
                continue
            Z = np.zeros((len(free[k]), len(free[k])), complex)
            for j in range(M.shape[1]):
                Mk = M[k, j][free[k]]                         # (free, nb at k+b)
                Ub = U[kb[k, j]]
                T = Mk @ Ub
                Z += wb[j] * (T @ T.conj().T)
            Zm = Z if Zin[k] is None else mix * Z + (1 - mix) * Zin[k]
            Zin[k] = Zm
            newU[k, :, len(fz[k]):] = 0.0
            newU[k, free[k], len(fz[k]):] = _top(Zm, nfree)
        U = newU
        hist.append(omega_i(U))
        if it >= window and all(abs(hist[-i] - hist[-i - 1]) < tol for i in range(1, window + 1)):
            conv = True
            break
    return {"U": U, "omega_i": float(hist[-1]), "history": [float(x) for x in hist], "iterations": it,
            "converged": conv, "frozen": nfz.astype(int).tolist()}


# == the rotated files =============================================================================================
def rotate(I: dict, D: dict) -> dict:
    """The interface in the subspace, in the eigenstates of H there: eig (nk, nw), amn (nk, nw, nproj),
    M (nk, nntot, nw, nw), spn (nk, 3, nw, nw) if given, and V (nk, nb, nw) - the subspace states in the original
    bands."""
    U = D["U"]
    nk, nb, nw = U.shape
    V = np.zeros_like(U)
    eps = np.zeros((nk, nw))
    for k in range(nk):
        H = U[k].conj().T @ (I["eig"][k][:, None] * U[k])
        w, Q = np.linalg.eigh(0.5 * (H + H.conj().T))
        eps[k], V[k] = w, U[k] @ Q
    out = {"eig": eps, "V": V, "amn": np.einsum("kbm,kbn->kmn", V.conj(), I["amn"]),
           "M": np.einsum("kbm,kjbc,kjcn->kjmn", V.conj(), I["M"], V[I["kb"]]), "kb": I["kb"], "G": I["G"]}
    if "spn" in I:
        out["spn"] = np.einsum("kbm,kabc,kcn->kamn", V.conj(), I["spn"], V)
    return out


def write_rotated(seed: str, R: dict, header: str = "rotated into the disentangled subspace by PRAYOGA") -> None:
    """<seed>.eig, .amn, .mmn (and .spn, formatted) of the rotated interface (overwrites them)."""
    nk, nw = R["eig"].shape
    with open(seed + ".eig", "w", encoding="utf-8") as fh:
        for k in range(nk):
            for n in range(nw):
                fh.write(f"{n + 1:5d}{k + 1:5d}{R['eig'][k, n]:18.12f}\n")
    npj = R["amn"].shape[2]
    with open(seed + ".amn", "w", encoding="utf-8") as fh:
        fh.write(header + "\n" + f"{nw:12d}{nk:12d}{npj:12d}\n")
        for k in range(nk):
            for n in range(npj):
                for m in range(nw):
                    v = R["amn"][k, m, n]
                    fh.write(f"{m + 1:5d}{n + 1:5d}{k + 1:5d}{v.real:18.12f}{v.imag:18.12f}\n")
    nn = R["M"].shape[1]
    with open(seed + ".mmn", "w", encoding="utf-8") as fh:
        fh.write(header + "\n" + f"{nw:12d}{nk:12d}{nn:12d}\n")
        for k in range(nk):
            for j in range(nn):
                g = R["G"][k, j]
                fh.write(f"{k + 1:5d}{R['kb'][k, j] + 1:5d}{g[0]:5d}{g[1]:5d}{g[2]:5d}\n")
                blk = R["M"][k, j]
                for n in range(nw):
                    for m in range(nw):
                        v = blk[m, n]
                        fh.write(f"{v.real:18.12f}{v.imag:18.12f}\n")
    if "spn" in R:
        tri = [(m, n) for n in range(nw) for m in range(n + 1)]
        with open(seed + ".spn", "w", encoding="utf-8") as fh:
            fh.write("Created by PRAYOGA (rotated)\n" + f"{nw:12d}{nk:12d}\n")
            for k in range(nk):
                for m, n in tri:
                    for a in range(3):
                        v = R["spn"][k, a, m, n]
                        fh.write(f"{v.real:26.16e}{v.imag:26.16e}\n")
