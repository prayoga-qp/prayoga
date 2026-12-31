# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The spin operator of spinor Wannier functions (phase W4): sigma(R) = <w_m0 | sigma | w_nR> from Wannier90's
checkpoint (.chk: the gauge U(k) and, with disentanglement, the subspace U_opt(k)) and pw2wannier90's .spn
(<psi_mk | sigma | psi_nk> of the Bloch states).

    chk = read_chk("pt.chk")                        # Wannier90 3.x, unformatted (Fortran records)
    S = read_spn("pt.spn", chk["num_bands"], chk["num_kpts"])          # (nk, 3, nb, nb)
    V = gauge(chk)                                  # (nk, nb, nw): Bloch -> Wannier, U_opt(k) U(k)
    sig = operator_R(V, S, chk["kpt_latt"], Rs)     # (3, nR, nw, nw) on the R vectors of the _hr.dat

The same transform of the energies (``operator_R(V, diag(eig))``) gives H(R) of the _hr.dat back (a check of the
reader). Spinor Wannier functions mix spin freely (each is a two-component function); without this operator a Zeeman
field could only treat them as pure spin up / down, which a run without a fixed quantisation axis does not give.

The disentangled subspace does not change in a restart (restart = wannierise): ``subspace_spin`` keeps
U_opt(k)^dagger S(k) U_opt(k) (num_wann x num_wann per k), so a restart rebuilds sigma(R) without the large .spn.
"""
from __future__ import annotations

import os
from typing import Optional

import numpy as np


def read_chk(path: str) -> dict:
    """Wannier90's checkpoint (unformatted, as wannier90.x writes it by default)."""
    from scipy.io import FortranFile
    with FortranFile(path, "r") as f:
        header = f.read_record("S33")[0].decode(errors="replace").strip()
        nb = int(f.read_ints("i4")[0])
        f.read_ints("i4")                                                 # num_exclude_bands
        excl = f.read_ints("i4")                                          # (an empty record without exclusions)
        real_lat = f.read_reals("f8").reshape(3, 3, order="F")            # real_lattice(i, :) = a_i (Å)
        recip = f.read_reals("f8").reshape(3, 3, order="F")
        nk = int(f.read_ints("i4")[0])
        mp = f.read_ints("i4")
        kpt = f.read_reals("f8").reshape(nk, 3)
        nntot = int(f.read_ints("i4")[0])
        nw = int(f.read_ints("i4")[0])
        checkpoint = f.read_record("S20")[0].decode(errors="replace").strip()
        dis = bool(f.read_ints("i4")[0])
        out = {"header": header, "num_bands": nb, "exclude_bands": [int(x) for x in excl], "real_lattice": real_lat,
               "recip_lattice": recip, "num_kpts": nk, "mp_grid": [int(x) for x in mp], "kpt_latt": kpt,
               "nntot": nntot, "num_wann": nw, "checkpoint": checkpoint, "have_disentangled": dis}
        if dis:
            out["omega_invariant"] = float(f.read_reals("f8")[0])
            out["lwindow"] = f.read_ints("i4").reshape(nk, nb).astype(bool)
            out["ndimwin"] = f.read_ints("i4").astype(int)
            out["u_matrix_opt"] = f.read_reals("c16").reshape(nk, nw, nb).transpose(0, 2, 1)     # (nk, nb, nw)
        out["u_matrix"] = f.read_reals("c16").reshape(nk, nw, nw).transpose(0, 2, 1)             # (nk, nw, nw)
        f.read_record("c16")                                                                        # m_matrix
        out["wannier_centres"] = f.read_reals("f8").reshape(nw, 3)
        out["wannier_spreads"] = f.read_reals("f8")
    return out


def read_spn(path: str, num_bands: int, num_kpts: int) -> np.ndarray:
    """pw2wannier90's .spn (formatted, spn_formatted = .true., or unformatted): (nk, 3, nb, nb), S[k, a, m, n] =
    <psi_mk | sigma_a | psi_nk> (the file holds the upper triangle, m <= n)."""
    nb, nk = num_bands, num_kpts
    tri = [(m, n) for n in range(nb) for m in range(n + 1)]                 # the file's order: n outer, m <= n
    with open(path, "rb") as fh:
        head = fh.read(200)
    S = np.zeros((nk, 3, nb, nb), complex)
    if all(32 <= b < 127 or b in (9, 10, 13) for b in head[:64]):        # formatted (text; unformatted starts
        #                                                                     with a binary record length)
        with open(path, encoding="utf-8", errors="replace") as fh:
            fh.readline()
            nb_f, nk_f = (int(x) for x in fh.readline().split()[:2])
            if (nb_f, nk_f) != (nb, nk):
                raise ValueError(f"the .spn has {nb_f} bands x {nk_f} k-points, the checkpoint {nb} x {nk}")
            data = np.loadtxt(fh).reshape(nk, len(tri), 3, 2)
        vals = data[..., 0] + 1j * data[..., 1]                              # (nk, ntri, 3)
    else:
        from scipy.io import FortranFile
        with FortranFile(path, "r") as f:
            f.read_record("S60")
            nb_f, nk_f = (int(x) for x in f.read_ints("i4")[:2])
            if (nb_f, nk_f) != (nb, nk):
                raise ValueError(f"the .spn has {nb_f} bands x {nk_f} k-points, the checkpoint {nb} x {nk}")
            vals = np.array([f.read_reals("c16").reshape(len(tri), 3) for _ in range(nk)])
    mi = np.array([m for m, _ in tri])
    ni = np.array([n for _, n in tri])
    for a in range(3):
        S[:, a, mi, ni] = vals[:, :, a]
        S[:, a, ni, mi] = vals[:, :, a].conj()
    return S


def gauge(chk: dict) -> np.ndarray:
    """V(k) (nk, num_bands, num_wann): the Wannier functions in the Bloch states of each k, U_opt(k) U(k) (the
    window's bands in order, as Wannier90 stores U_opt)."""
    nk, nb, nw = chk["num_kpts"], chk["num_bands"], chk["num_wann"]
    U = chk["u_matrix"]
    if not chk["have_disentangled"]:
        if nb != nw:
            raise ValueError("checkpoint without disentanglement but num_bands != num_wann")
        return U.copy()
    V = np.zeros((nk, nb, nw), complex)
    for k in range(nk):
        inside = np.where(chk["lwindow"][k])[0]
        Uopt = np.zeros((nb, nw), complex)
        Uopt[inside] = chk["u_matrix_opt"][k, :len(inside)]
        V[k] = Uopt @ U[k]
    return V


def subspace_spin(chk: dict, S: np.ndarray) -> np.ndarray:
    """(nk, 3, nw, nw): U_opt(k)^dagger sigma(k) U_opt(k) - the spin in the disentangled subspace (unchanged by a
    restart, which only rotates within it)."""
    nk, nb, nw = chk["num_kpts"], chk["num_bands"], chk["num_wann"]
    out = np.zeros((nk, 3, nw, nw), complex)
    for k in range(nk):
        if chk["have_disentangled"]:
            inside = np.where(chk["lwindow"][k])[0]
            P = np.zeros((nb, nw), complex)
            P[inside] = chk["u_matrix_opt"][k, :len(inside)]
        else:
            P = np.eye(nb, nw, dtype=complex)
        for a in range(3):
            out[k, a] = P.conj().T @ S[k, a] @ P
    return out


def operator_R(V: Optional[np.ndarray], O: np.ndarray, kpt_latt: np.ndarray, Rs: np.ndarray) -> np.ndarray:
    """O(R) = (1/N_k) sum_k exp(-2 pi i k.R) V(k)^dagger O(k) V(k) on the given R vectors (the _hr.dat's, before the
    Wigner-Seitz degeneracies are divided out - Wannier90's convention). O: (nk, ..., nb, nb), or already in the
    Wannier basis (nk, ..., nw, nw) with V None. Returns (..., nR, nw, nw)."""
    nk = len(kpt_latt)
    if V is not None:
        OW = np.einsum("kbm,k...bc,kcn->k...mn", V.conj(), O, V)
    else:
        OW = O
    phase = np.exp(-2j * np.pi * (kpt_latt @ np.asarray(Rs, float).T)) / nk        # (nk, nR)
    out = np.einsum("kr,k...mn->...rmn", phase, OW)
    return out


def subspace_gauge(chk: dict) -> np.ndarray:
    """U(k) (nk, nw, nw) alone, for operators already in the subspace (subspace_spin)."""
    return chk["u_matrix"]


def spin_R_from_files(chk_path: str, Rs: np.ndarray, *, spn_path: Optional[str] = None,
                      subspace_path: Optional[str] = None, save_subspace: Optional[str] = None) -> np.ndarray:
    """sigma(R) (3, nR, nw, nw) of a finished spinor run: from the .spn (and, with save_subspace, the subspace spin
    written for a later restart), or from a saved subspace spin file."""
    chk = read_chk(chk_path)
    if spn_path and os.path.exists(spn_path):
        S = read_spn(spn_path, chk["num_bands"], chk["num_kpts"])
        sub = subspace_spin(chk, S)
        if save_subspace:
            np.savez_compressed(save_subspace, spin=sub, kpt=chk["kpt_latt"])
    elif subspace_path and os.path.exists(subspace_path):
        sub = np.load(subspace_path)["spin"]
    else:
        raise FileNotFoundError("neither the .spn nor a saved subspace spin")
    U = subspace_gauge(chk)
    return operator_R(U, sub, chk["kpt_latt"], Rs)
