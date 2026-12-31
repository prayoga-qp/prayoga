# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconductivity phase SC3: Coulomb diamonds (rate equations) and the continuum wire model in NEGF Transport.

* Constant interaction: zero-bias conductance peaks where an addition energy crosses the leads' level, at
  n_g = N + 1/2 + (eps_N+1 - eps_1) / E_C, i.e. spaced by (E_C + level spacing) / (alpha e); the diamond's height is
  that addition energy; superconducting leads shift the current onset at resonance to eV = 2 Delta.
* Levels from the model: the closed chain's particle-in-a-box levels 2t cos(n pi / (L + 1)), each twice (spin).
* The cb_map job (levels entered, normal leads) and its peak positions.
* A continuum (k·p) Rashba wire runs in the superconducting tiers unchanged: topological at V_Z = 2 Delta (zero-bias
  peak 2e^2/h with B along the wire, across the spin-orbit field), trivial at V_Z = Delta / 2.
"""
import json
import os
import warnings

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")


def _has_kwant():
    try:
        import kwant  # noqa: F401
        return True
    except ImportError:
        return False


needs_kwant = pytest.mark.skipif(not _has_kwant(), reason="Kwant is not installed")


def chain(t=-1.0):
    from prayoga_tb.model import TBModel
    return TBModel(lattice=np.diag([1.0, 20.0, 20.0]), species=["X"], frac_coords=[[0, 0, 0]], site_orbitals=[["s"]],
                   onsite=[np.zeros((1, 1), complex)], hoppings={(0, 0, (1, 0, 0)): np.array([[t]], complex)},
                   kind="tb", orbital_l=[[0]])


def model_file(tmp_path, m, name="m_model.json"):
    p = os.path.join(str(tmp_path), name)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(m.to_dict(), fh)
    return p


def spec(path, calc, sc, length=10):
    return {"model": {"file": path}, "transport_axis": 0, "length": length, "cells": {}, "lead_cells": 1,
            "calculation": calc, "superconductivity": sc}


def peaks(x, y, frac=0.3):
    k = np.where((y[1:-1] > y[:-2]) & (y[1:-1] >= y[2:]) & (y[1:-1] > frac * y.max()))[0] + 1
    return x[k]


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def test_constant_interaction_peaks_diamond_and_superconducting_gap():
    from prayoga_negf.coulomb import RateModel, diamond_map
    rm = RateModel([0.0, 0.5], 1.0)                                # E_C = 1 meV, levels 0 and 0.5 meV
    Vg = np.linspace(-1, 30, 311)                                  # lever arm 0.1: n_g = 0.1 V_g / E_C
    r = diamond_map(rm, Vg, np.array([-0.01, 0.0, 0.01]), 0.1, 0.0, 0.1, 1.0, 1.0, 0.0, 0.0, 0.01)
    assert np.allclose(peaks(Vg, r["G"][:, 1]), [5.0, 20.0], atol=0.11)    # n_g = 0.5 and 0.5 + 1 + 0.5
    assert r["N0"][0] == 0 and r["N0"][-1] == 2
    # inside the N = 1 diamond (n_g = 1.25): blockade below the addition energy E_C + 0.5 = 1.5 meV
    assert abs(rm.current(1.25, 1.4, 0.1)) < 0.01 and rm.current(1.25, 1.6, 0.1) > 0.5
    # superconducting leads (Delta = 0.2 meV) at resonance: no current below eV = 2 Delta
    assert abs(rm.current(0.5, 0.35, 0.05, dL=0.2, dR=0.2, dynes=1e-4)) < 0.01
    assert rm.current(0.5, 0.45, 0.05, dL=0.2, dR=0.2, dynes=1e-4) > 0.5


def test_cb_map_job_with_entered_levels(tmp_path):
    from prayoga_negf.jobs import run_job
    sc = {"charging_energy_meV": 1.0, "temperature_K": 0.1, "bias": {"min_mV": -2, "max_mV": 2, "n": 41}, "right": "normal",
          "cb": {"levels": "manual", "manual_meV": [0.0, 0.5], "lever_arm": 0.1,
                 "gate_mV": {"min": -1, "max": 30, "n": 311}}}
    r = run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None, run_id="cb")
    G = np.array(r["G"])
    V = np.array(r["V"])
    assert G.shape == (311, 41) and r["addition_meV"] == [1.5]
    assert np.allclose(peaks(np.array(r["Vg"]), G[:, np.argmin(np.abs(V))]), [5.0, 20.0], atol=0.11)
    assert set(r["files"]) >= {"csv", "png", "levels"}


@needs_kwant
def test_levels_from_the_model_are_particle_in_a_box():
    from prayoga_negf import sc as S
    from prayoga_negf.coulomb import levels_from_model
    L = 10
    eps, wL, wR = levels_from_model(chain(), 0, L, {}, S.SC(), 4)
    box = 2 * (-1.0) * np.cos(np.arange(1, L + 1) * np.pi / (L + 1)) * 1e3
    near = np.sort(np.repeat(box[np.argsort(np.abs(box))[:2]], 2))
    assert np.allclose(eps, near, atol=1e-9) and np.allclose(wL, wR)


@needs_kwant
def test_continuum_rashba_wire_is_topological(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc import MU_B
    from prayoga_tb import ContinuumModel
    from prayoga_tb.bands import eigen
    from prayoga_tb.continuum import soc_preset
    a, c = 10.0, 10.0                                              # nm; hopping hbar^2 / 2 m a^2 = 10 meV
    m = 38.0998212 / (c * a * a)
    w = ContinuumModel({"cross_section": "rectangle", "width_nm": [2 * a, 2 * a], "grid_nm": a, "masses": [m, m, m],
                        "soc_meV_nm": soc_preset("rashba", 2 * a * 2.5, "x")})      # alpha / 2a = 2.5 meV
    assert w.n_sites == 1
    mu = 1e3 * float(np.min(eigen(w, np.zeros(3))))                # the k = 0 band edge (meV)
    path = model_file(tmp_path, w, "rashba_continuum_model.json")
    D, g = 1.0, 20.0                                               # meV
    out = []
    for vz in (0.5 * D, 2.0 * D):
        Bz = 2 * vz * 1e-3 / (g * MU_B)                            # along the wire (z), across the field (x)
        sc = {"contacts": [{"delta_meV": D}], "left": "normal", "right": 0, "mu_meV": mu, "g": g, "peierls": False,
              "B_T": [0, 0, Bz], "gate": {"cells": [5, 6], "V_meV": 8.0},
              "bias": {"min_mV": -0.01, "max_mV": 0.01, "n": 3}}
        r = run_job(spec(path, "sc_conductance", sc), str(tmp_path), log=lambda *a: None, run_id=f"t{vz}")
        out.append(r["G"][1])
    assert out[0] < 0.2 and abs(out[1] - 1.0) < 1e-3


@needs_kwant
def test_two_valley_split_pair_wire_andreev_reflects(tmp_path):
    """A Te-like hole wire (split pair, two valleys H and H'): the singlet pairing pairs each valley with its partner,
    so a clean N-S contact Andreev-reflects every channel: G(0) = 2 G_N, and BTK's 1 + |a|^2 at E = 3 Delta."""
    from prayoga_negf.jobs import run_job
    from prayoga_tb import ContinuumModel
    from prayoga_tb.bands import eigen
    a, c = 10.0, 10.0                                              # nm; hbar^2 / 2 m a^2 = 10 meV
    m = 38.0998212 / (c * a * a)
    w = ContinuumModel({"cross_section": "rectangle", "width_nm": [2 * a, 2 * a], "grid_nm": a, "masses": [m, m, m],
                        "band": "valence", "splitting_meV": 20.0, "valleys": 2,
                        "soc_meV_nm": [[0, 0, 0], [0, 0, 0], [0, 0, 10.0]]})
    assert w.n_sites == 1 and w.norbs(0) == 4
    top = 1e3 * float(np.max(eigen(w, np.zeros(3))))
    path = model_file(tmp_path, w, "te_like_continuum_model.json")
    sc = {"contacts": [{"delta_meV": 1.0}], "left": "normal", "right": 0, "mu_meV": top - 15.0, "g": 2.0, "peierls": False,
          "B_T": [0, 0, 0], "bias": {"min_mV": 0.0, "max_mV": 3.0, "n": 2}}
    r = run_job(spec(path, "sc_conductance", sc), str(tmp_path), log=lambda *a: None, run_id="tv")
    G = np.asarray(r["G"])
    a2 = ((3.0 - np.sqrt(3.0 ** 2 - 1.0)) / 1.0) ** 2                       # BTK, no barrier: G / G_N = 1 + |a(E)|^2
    assert abs(G[1] - (1.0 + a2)) < 0.005 and abs(G[0] - 2.0) < 0.01, G      # 2 channels (one per valley): G_N = 1
