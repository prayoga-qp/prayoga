# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The spin-degeneracy check of the quality report (phase W4e): when the DFT states of a spinor run come in
degenerate (Kramers) pairs - time reversal with inversion - the model should keep them paired between the mesh points
too. A chain of spinor functions with a spin-dependent hopping t' sigma_z splits the pairs by 4 |t' cos k a|: the
report measures that along the path (or between the mesh points for route B), warns above 2 meV, and says nothing when
the DFT states themselves are not paired (no inversion, or a magnetic run).
"""
import numpy as np
import pytest

import _paths  # noqa: F401

from prayoga_wannier import quality as Q

A = 3.0
PZ = np.array([[1, 0], [0, -1]], complex)


def files(tp):
    Rs = [(-1, 0, 0), (0, 0, 0), (1, 0, 0)]
    H = {(0, 0, 0): np.zeros((2, 2), complex), (1, 0, 0): -np.eye(2) + tp * PZ, (-1, 0, 0): -np.eye(2) + tp * PZ}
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
    return "\n".join(lines) + "\n", wout


def model(tp):
    from prayoga_tb.wannier90 import from_wannier
    hr, wout = files(tp)
    return from_wannier(hr, wout=wout, spin="spinor", spinor_order="interleaved", hop_cutoff=0), hr


def dft(kf, paired=True):
    e = -2 * np.cos(2 * np.pi * kf[:, 0])
    return np.stack([e, e if paired else e + 0.05], axis=1)


def test_paired():
    assert Q.paired(np.array([[0.0, 0.0, 1.0, 1.0005]]), 1e-3)
    assert not Q.paired(np.array([[0.0, 0.01, 1.0, 1.0]]), 1e-3)


def test_splitting_along_the_path():
    kf = np.column_stack([np.linspace(0, 0.5, 21), np.zeros(21), np.zeros(21)])
    m, _ = model(0.004)
    sd = Q.spin_degeneracy(m, dft(kf), kf, window=[-3, 3])
    assert sd["expected"] and sd["dft_max_split"] < 1e-12
    assert sd["max_split"] == pytest.approx(4 * 0.004, rel=1e-4)            # at Γ and the zone edge
    assert sd["max_split_window"] == pytest.approx(sd["max_split"]) and sd["points"] == 21
    assert Q.spin_degeneracy(model(0.0)[0], dft(kf), kf)["max_split"] < 1e-9
    assert Q.spin_degeneracy(m, dft(kf, paired=False), kf) == {"expected": False, "dft_max_split": pytest.approx(0.05)}


def test_between_mesh_points():
    from prayoga_wannier.kmesh import full_mesh
    k = np.asarray(full_mesh([4, 1, 1]), float)
    mid = Q._between(k)
    assert np.allclose(np.sort(mid[:, 0] % 1), [0.125, 0.375, 0.625, 0.875]) and np.allclose(mid[:, 1:], 0)


def report(tp, paired=True, path=True):
    m, hr = model(tp)
    kf = np.column_stack([np.linspace(0, 0.5, 11), np.zeros(11), np.zeros(11)])
    from prayoga_wannier.kmesh import full_mesh
    km = np.asarray(full_mesh([6, 1, 1]), float)
    data = {"k_frac": kf, "energies": dft(kf, paired)} if path else None
    mesh = {"k_frac": km, "energies": dft(km, paired)}
    wout = {"wannier": [{"centre": [0, 0, 0], "spread": 1.0}] * 2, "omega": {"Total": 2.0}, "converged": True}
    return Q.quality_report(m, hr_text=hr, wout_summary=wout, structure={"lattice": np.diag([A, 10, 10]),
                            "cart": np.zeros((1, 3))}, dft_path=data, dft_mesh=mesh, spinor=True)


def test_quality_report_warns():
    rep = report(0.004)
    assert rep["spin_degeneracy"]["where"] == "path"
    assert any(w["code"] == "spin.degeneracy" and "16.0 meV" in w["message"] for w in rep["warnings"])
    assert not any(w["code"] == "spin.degeneracy" for w in report(0.0002)["warnings"])     # 0.8 meV: below 2 meV
    assert not any(w["code"] == "spin.degeneracy" for w in report(0.004, paired=False)["warnings"])
    rb = report(0.004, path=False)                          # route B: between the mesh points
    assert rb["spin_degeneracy"]["where"] == "between mesh points" and rb["spin_degeneracy"]["max_split"] > 0.01
    m, hr = model(0.004)                                    # not a spinor run: no check
    plain = Q.quality_report(m, hr_text=hr, wout_summary={"wannier": [], "omega": {}, "converged": True},
                             structure={"lattice": np.diag([A, 10, 10]), "cart": np.zeros((1, 3))}, spinor=False)
    assert "spin_degeneracy" not in plain
