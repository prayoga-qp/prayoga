# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconductivity phase SC5: bias split and a field-dependent gate charge for the charging island.

* Bias split eta (mu_L = eta V, mu_R = -(1 - eta) V): eta = 0.5 is the old symmetric model; with equal junctions,
  I(V, eta) = -I(-V, 1 - eta) (the leads swap roles); for an island at n_g = 1/2 + d the blockade edges move to
  V+ = E_C d / (1 - eta) and V- = -E_C d / eta (dense and discrete levels).
* Field-dependent gate charge n_g(B) = n_g + B^T Q B: a cb_map field sweep along z reports n_g + Q_zz B^2 per point
  and its blockade strip follows 2 E_C |n_g(B) - 1/2| (symmetric bias); the gate map at a field is shifted by
  B^T Q B in n_g; the spec is checked (eta in (0, 1), Q 3 x 3 symmetric).
"""
import numpy as np
import pytest

import _paths  # noqa: F401
from test_negf_sc4 import chain, model_file, onset, spec


def test_eta_half_is_the_symmetric_model_and_mirror():
    from prayoga_negf.coulomb import island_current
    V = np.linspace(-1.0, 1.0, 81)
    a = island_current(0.6, V, 0.6, 0.2, 0.2, 0.3, 0.3, 0.1, 0.005)
    b = island_current(0.6, V, 0.6, 0.2, 0.2, 0.3, 0.3, 0.1, 0.005, eta=0.5)
    assert np.allclose(a, b)
    for eta in (0.3, 0.42):
        I1 = island_current(0.6, V, 0.6, 0.2, 0.2, 0.3, 0.3, 0.1, 0.005, eta=eta)
        I2 = island_current(0.6, -V, 0.6, 0.2, 0.2, 0.3, 0.3, 0.1, 0.005, eta=1 - eta)
        assert np.allclose(I1, -I2, atol=1e-10)


def test_eta_moves_the_onsets():
    # normal leads, E_C = 1, n_g = 0.6: ground state n = 1; the cheapest cycle starts by an electron leaving to the
    # lead whose potential falls (cost 0.1 meV), so V+ = 0.1 / (1 - eta) and V- = -0.1 / eta
    from prayoga_negf.coulomb import island_conductance
    V = np.linspace(-0.5, 0.5, 2001)
    for eta in (0.5, 0.4, 0.3):
        G = island_conductance(0.6, V, 1.0, 0.0, 0.0, 0.3, 0.3, 0.01, 0.0, eta=eta)
        thr = 0.3 * G.max()
        assert float(V[(V > 0) & (G > thr)].min()) == pytest.approx(0.1 / (1 - eta), abs=0.004)
        assert float(V[(V < 0) & (G > thr)].max()) == pytest.approx(-0.1 / eta, abs=0.004)


def test_discrete_levels_take_eta():
    from prayoga_negf.coulomb import RateModel
    rm = RateModel(np.array([0.0, 0.0]), 1.0)
    assert rm.current(0.6, 0.15, 0.01, eta=0.5) == pytest.approx(0.0, abs=1e-6)       # below 0.1 / 0.5
    assert abs(rm.current(0.6, 0.15, 0.01, eta=0.3)) > 1e-3                             # above 0.1 / 0.7


def test_field_dependent_gate_charge(tmp_path):
    from prayoga_negf.jobs import run_job
    E_C, d, Qzz = 0.6, 0.05, 0.04
    sc = {"contacts": [{"delta_meV": 0.28, "Tc_K": 4.5, "Bc_T": [0.95, 0.92, 1.3], "law": "pair_breaking"}],
          "left": 0, "right": 0, "charging_energy_meV": E_C, "temperature_K": 0.02,
          "bias": {"min_mV": -0.8, "max_mV": 0.8, "n": 161},
          "sweep": {"variable": "B", "direction": "z", "min": 0.0, "max": 2.0, "n": 5},
          "cb": {"island": "dense", "mode": "field", "lever_arm": 0.1, "n0": 0.5 + d, "gate_fixed_mV": 0.0,
                 "G_L": 0.35, "G_R": 0.35, "dynes_meV": 1e-4, "gate_Q_per_T2": [[0, 0, 0], [0, 0, 0], [0, 0, Qzz]]}}
    r = run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None, run_id="q")
    X, V, G = np.array(r["X"]), np.array(r["V"]), np.array(r["G"])
    assert np.allclose(r["n_g_per_point"], 0.5 + d + Qzz * X ** 2) and r["eta"] == 0.5
    for k in (3, 4):                                                    # above Bc_z: the strip alone
        assert onset(V, G[k], 0.02) == pytest.approx(2 * E_C * (d + Qzz * X[k] ** 2), abs=0.02)
    # bias split: the strip's edges move to +E_C d / (1 - eta) and -E_C d / eta
    sc["cb"].update({"eta": 0.4, "gate_Q_per_T2": None})
    r2 = run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None, run_id="e")
    G2 = np.array(r2["G"])[4]
    up, lo = float(V[(V > 0) & (G2 > 0.02)].min()), float(V[(V < 0) & (G2 > 0.02)].max())
    assert up == pytest.approx(E_C * d / 0.6, abs=0.02) and lo == pytest.approx(-E_C * d / 0.4, abs=0.02)
    assert any("eta = 0.4" in n for n in r2["notes"])


def test_gate_map_shift_and_checks(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc_jobs import merged_sc, validate_sc
    sc = {"charging_energy_meV": 0.6, "temperature_K": 0.1, "right": "normal", "B_T": [1.0, 0, 0],
          "bias": {"min_mV": -0.8, "max_mV": 0.8, "n": 41},
          "cb": {"island": "dense", "lever_arm": 0.06, "gate_mV": {"min": 0, "max": 20, "n": 41}}}
    g0 = np.array(run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None,
                          run_id="a")["G"])
    sc["cb"]["gate_Q_per_T2"] = [[0.2, 0, 0], [0, 0, 0], [0, 0, 0]]     # shift n_g by 0.2 = 2 mV of gate
    r = run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None, run_id="b")
    g1 = np.array(r["G"])
    assert r["n_g_shift"] == pytest.approx(0.2) and np.allclose(g1[:-4], g0[4:], atol=1e-9)
    bad = merged_sc({"cb": {"eta": 1.2, "gate_Q_per_T2": [[0, 1, 0], [0, 0, 0], [0, 0, 0]]}, "charging_energy_meV": 1})
    msg = " ".join(validate_sc(bad, "cb_map", 10))
    assert "cb.eta" in msg and "gate_Q_per_T2 must be symmetric" in msg
    bad = merged_sc({"cb": {"gate_Q_per_T2": [[0, 0], [0, 0]]}, "charging_energy_meV": 1})
    assert "3 x 3" in " ".join(validate_sc(bad, "cb_map", 10))
    ok = merged_sc({"cb": {"eta": 0.41, "gate_Q_per_T2": [[-0.1, 0.02, 0], [0.02, 0, 0], [0, 0, 0.03]]},
                    "charging_energy_meV": 1})
    assert not [e for e in validate_sc(ok, "cb_map", 10) if e.startswith("cb")]
