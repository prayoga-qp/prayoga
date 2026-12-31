# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconducting contacts as NEGF Transport jobs (prayoga_negf.sc_jobs, phase SC1).

* The spec: defaults, and every problem listed (two superconducting leads, overlapping regions, a probe on a
  superconducting lead, a bad g-tensor, a sweep without points).
* sc_conductance on a chain against a superconducting lead: G = 2 (2e^2/h, perfect Andreev reflection) inside the
  gap, the normal G = 1 far outside, the files written, the BdG size counted for the plan limits.
* sc_map over |B| along x: the proximitized wire's BdG gap falls as Delta - g mu_B B / 2 (the g-tensor's xx entry).
* sc_map over the angle in a plane: the field vectors of the measurements' convention.
* sc_map over a gate on one cell: a barrier lowers the zero-bias Andreev conductance (BTK).
* The topological wire (Rashba + Zeeman, mu at the band bottom): the zero-bias peak of 2e^2/h appears in the B map
  above V_Z = Delta, the trivial side stays low.
"""
import json
import os
import warnings

import numpy as np
import pytest

import _paths

pytestmark = pytest.mark.skipif(not _paths.HAS_SCIENCE, reason="needs the SKFitter science stack")


def chain(t=-1.0):
    from prayoga_tb.model import TBModel
    return TBModel(lattice=np.diag([1.0, 20.0, 20.0]), species=["X"], frac_coords=[[0, 0, 0]], site_orbitals=[["s"]],
                   onsite=[np.zeros((1, 1), complex)], hoppings={(0, 0, (1, 0, 0)): np.array([[t]], complex)},
                   kind="tb", orbital_l=[[0]])


def model_file(tmp_path, m, name="chain_model.json"):
    p = os.path.join(str(tmp_path), name)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(m.to_dict(), fh)
    return p


def spec(path, calc, sc, length=10):
    return {"model": {"file": path}, "transport_axis": 0, "length": length, "cells": {}, "lead_cells": 1,
            "calculation": calc, "superconductivity": sc}


@pytest.fixture(autouse=True)
def _quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield


def test_spec_defaults_and_problems():
    from prayoga_negf.jobs import validate_spec
    s, errs = validate_spec(spec("-", "sc_map", {}))
    assert errs == [] and s["superconductivity"]["right"] == 0 and s["superconductivity"]["sweep"]["variable"] == "B"
    bad = {"left": 0, "right": 0, "regions": [{"cells": [0, 5], "contact": 0}, {"cells": [4, 8], "contact": 0}],
           "g": [[1, 2], [3, 4]], "sweep": {"n": 1}}
    _, errs = validate_spec(spec("-", "sc_map", bad))
    text = "\n".join(errs)
    assert "Josephson" in text and "overlap" in text and "g-tensor" not in text and "superconductivity.g" in text
    assert "2 <= n" in text
    _, errs = validate_spec(spec("-", "sc_conductance", {"probe": 1}))
    assert any("probe lead must be a normal lead" in e for e in errs)
    _, errs = validate_spec(spec("-", "sc_conductance", {"regions": [{"cells": [3, 12], "contact": 0}]}))
    assert any("region 1" in e for e in errs)
    _, errs = validate_spec(spec("-", "sc_conductance", {"g": {"Te": np.diag([1, 2, 3]).tolist()}, "temperature_K": 0.05}))
    assert errs == []


kwant = pytest.importorskip("kwant")


def test_conductance_job_andreev_and_normal(tmp_path):
    from prayoga_negf.jobs import device_orbitals, run_job
    path = model_file(tmp_path, chain())
    sc = {"contacts": [{"name": "Al", "delta_meV": 2.0}], "left": "normal", "right": 0,
          "bias": {"min_mV": -40, "max_mV": 40, "n": 9}, "temperature_K": 1.0, "charging_energy_meV": 0.5}
    s = spec(path, "sc_conductance", sc)
    from prayoga_tb import load_model
    assert device_orbitals(load_model(path), s) == 2 * 2 * 10            # electrons + holes, both spins
    r = run_job(s, str(tmp_path), log=lambda *a: None, run_id="c")
    V, G = np.array(r["V"]), np.array(r["G"])
    assert abs(G[V == 0][0] - 2.0) < 1e-3 and np.allclose(G[np.abs(V) >= 30], 1.0, atol=2e-3)
    assert r["probe"] == 0 and r["sc_leads"] == [1] and r["contact_gaps_meV"] == [2.0] and r["notes"]
    assert set(r["files"]) >= {"csv", "png", "result"} and os.path.isfile(os.path.join(str(tmp_path), "c", "sc_conductance.png"))
    assert len(r["G_T"]) == 9 and r["charging_energy_meV"] == 0.5


def test_map_over_B_closes_the_wire_gap_with_the_g_tensor(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc import MU_B
    path = model_file(tmp_path, chain())
    g = np.diag([4.0, 2.0, 2.0])
    sc = {"contacts": [{"delta_meV": 0.2}], "left": "normal", "right": "normal",
          "regions": [{"cells": [0, 10], "contact": 0}], "g": g.tolist(), "peierls": False,
          "bias": {"min_mV": -0.3, "max_mV": 0.3, "n": 5}, "gap": True,
          "sweep": {"variable": "B", "min": 0.0, "max": 1.0, "n": 3, "direction": "x"}}
    r = run_job(spec(path, "sc_map", sc), str(tmp_path), log=lambda *a: None, run_id="m")
    expect = 0.2 - 4.0 * MU_B * 1e3 * np.array(r["X"]) / 2
    assert np.allclose(r["wire_gap_meV"], expect, atol=1e-6)
    assert np.array(r["G"]).shape == (3, 5) and r["variable"] == "B" and r["B_vectors"][2] == [1.0, 0.0, 0.0]


def test_angle_sweep_follows_the_measurements_convention(tmp_path):
    from prayoga_negf.jobs import run_job
    path = model_file(tmp_path, chain())
    sc = {"bias": {"min_mV": -0.1, "max_mV": 0.1, "n": 3}, "peierls": False,
          "sweep": {"variable": "angle", "plane": "YZ", "B_T": 0.9, "min": 0, "max": 90, "n": 2}}
    r = run_job(spec(path, "sc_map", sc), str(tmp_path), log=lambda *a: None, run_id="a")
    assert np.allclose(r["B_vectors"][0], [0, 0, 0.9]) and np.allclose(r["B_vectors"][1], [0, 0.9, 0], atol=1e-12)
    assert "YZ" in r["label"]


def test_gate_barrier_lowers_the_andreev_conductance(tmp_path):
    from prayoga_negf.jobs import run_job
    path = model_file(tmp_path, chain())
    sc = {"contacts": [{"delta_meV": 2.0}], "gate": {"cells": [5, 6], "V_meV": 0},
          "bias": {"min_mV": -0.5, "max_mV": 0.5, "n": 3},
          "sweep": {"variable": "gate", "min": 0, "max": 1000, "n": 3}}
    r = run_job(spec(path, "sc_map", sc), str(tmp_path), log=lambda *a: None, run_id="g")
    G0 = np.array(r["G"])[:, 1]
    assert abs(G0[0] - 2.0) < 1e-3 and G0[0] > G0[1] > G0[2]


def test_topological_and_trivial_in_a_B_map(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc import MU_B
    from prayoga_tb import apply
    t, lam, D, g = -1.0, 0.25, 0.1, 20.0
    m = apply(chain(t), [{"kind": "rashba", "lam": lam, "orbitals": ["s"]}])
    path = model_file(tmp_path, m, "rashba_model.json")
    mu = -2 * np.hypot(t, lam)
    Bz = lambda vz: 2 * vz / (g * MU_B)                              # V_Z = g mu_B B / 2
    sc = {"contacts": [{"delta_meV": D * 1e3}], "left": "normal", "right": 0, "mu_meV": mu * 1e3, "g": g,
          "peierls": False, "gate": {"cells": [5, 6], "V_meV": 800},
          "bias": {"min_mV": -1, "max_mV": 1, "n": 3},
          "sweep": {"variable": "B", "direction": "x", "min": Bz(0.5 * D), "max": Bz(2.0 * D), "n": 2}}
    r = run_job(spec(path, "sc_map", sc), str(tmp_path), log=lambda *a: None, run_id="t")
    zbp = np.array(r["G"])[:, 1]
    assert zbp[0] < 0.2 and abs(zbp[1] - 1.0) < 1e-3
