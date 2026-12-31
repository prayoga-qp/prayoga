# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport from Wannier90 files (wannier.py).

The Wannier90 files here are written from the textbook graphene p_z model (and spin variants of it), so every
check has an exact answer: the model read back from _hr.dat + .wout (or .win + _centres.xyz) has the file's
bands, and devices built from it have exactly the transmission of the same devices built from the SK model -
also when a Wannier centre sits in the next cell, for a supercell (armchair/zigzag choice), for two collinear
spin channels (spin-resolved T of a ferromagnet) and for spinor functions in either order (found
automatically). The model file round-trips, and the jobs (transmission, self-consistent with Hubbard U) run.
"""
import os

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")
kwant = pytest.importorskip("kwant")

MODEL_FILE = os.path.join(_paths.ROOT, "negf", "examples", "models", "graphene_pz_model.json")
EF = 1.234                                       # a DFT Fermi energy, to be shifted away


def graphene():
    from prayoga_negf import SKModel
    return SKModel.load(MODEL_FILE)


def real_space(model, onsite_extra=None):
    """{R: H(R)} of a one-orbital-per-site model (graphene p_z), H_mn(R) = <m,0|H|n,R>."""
    n = model.n_sites
    HR = {(0, 0, 0): np.zeros((n, n), complex)}
    for i in range(n):
        HR[(0, 0, 0)][i, i] = model.onsite(i)[0, 0] + EF + (onsite_extra or 0.0)
    for b in model.bonds:
        HR.setdefault(tuple(b["R"]), np.zeros((n, n), complex))
        HR[tuple(b["R"])][b["i"], b["j"]] += model.hopping(b["i"], b["j"], b["d_vec"])[0, 0]
    return HR


def moved(HR, L):
    """The same Hamiltonian when function n is the copy in cell L[n] (its centre moved by L[n] . lattice):
    H'_mn(R) = H_mn(R + L_n - L_m)."""
    out = {}
    for R, M in HR.items():
        for m in range(M.shape[0]):
            for n in range(M.shape[1]):
                if M[m, n] == 0:
                    continue
                R2 = tuple(int(R[i] - L[n][i] + L[m][i]) for i in range(3))
                out.setdefault(R2, np.zeros_like(M))
                out[R2][m, n] = M[m, n]
    return out


def write_hr(HR):
    Rs = sorted(HR)
    nw = next(iter(HR.values())).shape[0]
    lines = ["written by test", f"{nw:12d}", f"{len(Rs):12d}"]
    deg = ["1"] * len(Rs)
    lines += ["".join(f"{d:>5s}" for d in deg[i:i + 15]) for i in range(0, len(deg), 15)]
    for R in Rs:
        for n in range(nw):
            for m in range(nw):
                v = HR[R][m, n]
                lines.append(f"{R[0]:5d}{R[1]:5d}{R[2]:5d}{m + 1:5d}{n + 1:5d}{v.real:12.6f}{v.imag:12.6f}")
    return "\n".join(lines) + "\n"


def write_wout(model, centres):
    lat = model.lattice
    out = [" Lattice Vectors (Ang)"] + [f"   a_{i + 1}  {lat[i][0]:12.6f}{lat[i][1]:12.6f}{lat[i][2]:12.6f}" for i in range(3)]
    out += ["", " |   Site       Fractional Coordinate          Cartesian Coordinate (Ang)     |",
            " +----------------------------------------------------------------------------+"]
    for i, (sp, f, c) in enumerate(zip(model.species, model.frac_coords, model.cart_coords)):
        out.append(f" | {sp:>3s} {i + 1:3d}   {f[0]:10.5f}{f[1]:10.5f}{f[2]:10.5f}   |  {c[0]:10.5f}{c[1]:10.5f}{c[2]:10.5f}    |")
    out += [" *----------------------------------------------------------------------------*", "", " Final State"]
    for k, c in enumerate(centres):
        out.append(f"  WF centre and spread{k + 1:5d}  ( {c[0]:10.6f}, {c[1]:10.6f}, {c[2]:10.6f} )     1.000000")
    out += ["  Sum of centres and spreads ( 0, 0, 0 )   0.0", ""]
    return "\n".join(out)


def write_win_xyz(model, centres):
    lat = model.lattice
    win = ["num_wann = 2", "begin unit_cell_cart", "ang"] + [" ".join(f"{x:.8f}" for x in v) for v in lat]
    win += ["end unit_cell_cart", "begin atoms_frac"]
    win += [f"{sp} {f[0]:.8f} {f[1]:.8f} {f[2]:.8f}" for sp, f in zip(model.species, model.frac_coords)]
    win += ["end atoms_frac"]
    xyz = [str(len(centres) + model.n_sites), "Wannier centres"]
    xyz += [f"X {c[0]:.8f} {c[1]:.8f} {c[2]:.8f}" for c in centres]
    xyz += [f"{sp} {c[0]:.8f} {c[1]:.8f} {c[2]:.8f}" for sp, c in zip(model.species, model.cart_coords)]
    return "\n".join(win) + "\n", "\n".join(xyz) + "\n"


def ribbon_T(model, energies, width=4, supercell=None, spin=False):
    from prayoga_negf.observables import transmission
    from prayoga_negf.system import device
    m = model.supercell(supercell) if supercell is not None else model
    fs = device(m, 0, 4, {1: width, 2: 1}, conserve_spin=None if spin else False)[0].finalized()
    return transmission(fs, m, energies, spin=spin)


E = np.array([-2.1, -0.7, 0.3, 1.6])


def test_bands_and_transmission_match_the_sk_model():
    from prayoga_negf.wannier import from_wannier, hr_bands
    g = graphene()
    # one centre 0.3 A off its atom, the other function taken as its copy in the next cell (centre + a1, and
    # the _hr.dat written in that gauge): the model must put both back on their atoms
    hr = write_hr(moved(real_space(g), [(0, 0, 0), (1, 0, 0)]))
    C = g.cart_coords.copy()
    C[0] += np.array([0.3, 0.0, 0.0])
    C[1] += g.lattice[0]
    tb = from_wannier(hr, wout=write_wout(g, C), efermi=EF)
    assert tb.n_sites == 2 and tb.reach == [1, 1, 0]
    kf = np.array([[0.1, 0.2, 0.0], [1 / 3, 1 / 3, 0.0], [0.5, 0.0, 0.0]])
    kc = kf @ (2 * np.pi * np.linalg.inv(g.lattice).T)
    ev = np.array([np.linalg.eigvalsh(tb.bloch(k)) for k in kc])
    assert np.allclose(ev, hr_bands(hr, kf, EF), atol=1e-6)
    assert np.allclose(ev, np.array([np.linalg.eigvalsh(g.bloch(k)) for k in kc]), atol=1e-6)
    T_sk, _ = ribbon_T(g, E)
    T_tb, _ = ribbon_T(tb, E)
    assert np.allclose(T_sk, T_tb, atol=1e-8)
    rect = [[1, 2, 0], [1, 0, 0], [0, 0, 1]]                    # armchair ribbon from the supercell
    assert np.allclose(ribbon_T(g, E, supercell=rect)[0], ribbon_T(tb, E, supercell=rect)[0], atol=1e-8)
    win, xyz = write_win_xyz(g, C)
    tb2 = from_wannier(hr, win=win, centres=xyz, efermi=EF)
    assert np.allclose(tb2.bloch(kc[1]), tb.bloch(kc[1]), atol=1e-5)          # files rounded differently


def test_collinear_spin_channels_give_a_ferromagnet():
    from prayoga_negf.wannier import from_wannier
    g = graphene()
    delta = 0.6
    up, dn = write_hr(real_space(g, -delta / 2)), write_hr(real_space(g, +delta / 2))
    tb = from_wannier(up, hr_dn=dn, wout=write_wout(g, g.cart_coords), spin="collinear", efermi=EF)
    assert tb.spinful and not tb.soc and tb.is_magnetic and tb.norbs(0) == 2
    r = ribbon_T(tb, E, spin=True)
    T0 = lambda e: ribbon_T(g, e)[0]
    assert np.allclose(r["T_up"], T0(E + delta / 2), atol=1e-8)       # up band lowered by delta/2
    assert np.allclose(r["T_down"], T0(E - delta / 2), atol=1e-8)


@pytest.mark.parametrize("order", ["interleaved", "blocks"])
def test_spinor_order_is_found(order):
    from prayoga_negf.wannier import from_wannier, hr_bands
    g = graphene()
    base = real_space(g)
    B = 0.05                                                       # a small spin-flip (in-plane field) on-site
    HR = {}
    for R, M in base.items():
        S = np.kron(M, np.eye(2)) if order == "interleaved" else np.kron(np.eye(2), M)
        if R == (0, 0, 0):
            sx = np.kron(np.eye(2), [[0, B], [B, 0]]) if order == "interleaved" else np.kron([[0, B], [B, 0]], np.eye(2))
            S = S + sx
        HR[R] = S
    C = g.cart_coords
    C4 = np.repeat(C, 2, axis=0) if order == "interleaved" else np.vstack([C, C])
    hr = write_hr(HR)
    tb = from_wannier(hr, wout=write_wout(g, C4), spin="spinor", efermi=EF)
    assert tb.source["wannier90"]["spinor_order"] == order and tb.soc and tb.norbs(0) == 2
    kf = np.array([[0.1, 0.2, 0.0], [0.4, 0.1, 0.0]])
    kc = kf @ (2 * np.pi * np.linalg.inv(g.lattice).T)
    ev = np.array([np.linalg.eigvalsh(tb.bloch(k)) for k in kc])
    assert np.allclose(ev, hr_bands(hr, kf, EF), atol=1e-6)
    T_tb, _ = ribbon_T(tb, E)
    T_g, _ = ribbon_T(g, E)                                         # B mixes spins: total T within the Zeeman shift
    assert np.all(np.abs(T_tb - (ribbon_T(g, E - B)[0] + ribbon_T(g, E + B)[0])) < 1e-8)


def test_cutoff_and_file_round_trip(tmp_path):
    from prayoga_negf import SKModel
    from prayoga_negf.wannier import from_wannier
    g = graphene()
    hr = write_hr(real_space(g))
    wout = write_wout(g, g.cart_coords)
    assert from_wannier(hr, wout=wout, efermi=EF, hop_cutoff=5.0).n_hoppings == 0       # |t| = 2.7 < 5
    assert from_wannier(hr, wout=wout, efermi=EF, max_range=1.0).n_hoppings == 0        # bonds 1.42 A
    tb = from_wannier(hr, wout=wout, efermi=EF)
    back = SKModel.load(tb.save(str(tmp_path / "g_model.json")))
    assert type(back).__name__ == "TBModel" and np.allclose(back.bloch([0.3, 0.1, 0]), tb.bloch([0.3, 0.1, 0]))


def test_jobs_with_a_wannier_model(tmp_path):
    from prayoga_negf.jobs import device_geometry, model_summary, run_job
    from prayoga_negf.wannier import from_wannier
    g = graphene()
    tb = from_wannier(write_hr(real_space(g)), wout=write_wout(g, g.cart_coords), efermi=EF)
    path = tb.save(str(tmp_path / "w_model.json"))
    s = model_summary(tb)
    assert s["kind"] == "wannier" and s["reach"] == [1, 1, 0] and s["orbitals_per_cell"] == 2
    base = {"model": {"file": path}, "length": 4, "cells": {"1": 4, "2": 1}}
    r = run_job({**base, "energies": {"min": -1, "max": 1, "n": 5}}, str(tmp_path), log=lambda *a: None, run_id="t")
    assert np.allclose(r["T"], ribbon_T(g, np.linspace(-1, 1, 5))[0])
    h = run_job({**base, "cells": {"1": 6, "2": 1}, "calculation": "scf", "energies": {"min": -1, "max": 1, "n": 3},
                 "electrostatics": {"poisson": False, "hubbard": {"U": 2.7}}}, str(tmp_path), log=lambda *a: None,
                run_id="h")
    assert h["hubbard"]["max_moment"] > 0.2
    geo = device_geometry(tb, {**base, "transport_axis": 0})
    assert not geo["errors"]


def test_long_hoppings_need_a_longer_lead():
    from prayoga_negf.jobs import device_geometry
    from prayoga_negf.system import device
    from prayoga_negf.wannier import from_wannier
    g = graphene()
    HR = real_space(g)
    HR[(2, 0, 0)] = np.zeros((2, 2), complex)
    HR[(2, 0, 0)][0, 0] = 0.1
    HR[(-2, 0, 0)] = HR[(2, 0, 0)].conj().T
    tb = from_wannier(write_hr(HR), wout=write_wout(g, g.cart_coords), efermi=EF)
    assert tb.reach[0] == 2
    geo = device_geometry(tb, {"length": 4, "cells": {"1": 3, "2": 1}})
    assert geo["min_lead_cells"] == 2 and "at least 2" in geo["errors"][0]
    with pytest.raises(ValueError):
        device(tb, 0, 4, {1: 3, 2: 1}, lead_cells=1)
    fs = device(tb, 0, 4, {1: 3, 2: 1}, lead_cells=2)[0].finalized()
    assert kwant.smatrix(fs, 0.5).transmission(1, 0) > 0
