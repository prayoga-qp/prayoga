# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconductivity phase SC4: a charging island with dense levels, the pair-breaking gap law and a tilted wire.

* Gap laws: Delta = Delta_0 sqrt(1 - r) ("gl") or Delta_0 (1 - r) ("pair_breaking"), r = sum (B_a / Bc_a)^2.
* The wire's orientation: R z = n (the wire's axis, tilt from Z and azimuth from X), R orthonormal; a field across
  the tilted wire has no component along it; a tilt moves the minimum of the contacts' gap in an angle sweep
  (YZ plane, tilt 35 deg towards -Y: from phi = 90 to 55 deg).
* Dense-level island (orthodox theory): blockade below |V| = 2 E_C |n_g - 1/2| (symmetric bias), conduction at the
  degeneracy, G below and towards the series conductance at high bias, superconducting leads move the onset to
  2 Delta + 2 E_C |n_g - 1/2|.
* A contact's field response r = B^T M B: critical fields along rotated axes (tilt, azimuth, roll) or a 3 x 3 M;
  the principal form of M gives back the axes and fields; the Te fit (set 1: principal fields 1.37, 0.95, 0.90 T,
  the most robust axis 17 deg from Z) runs through cb_map both ways with the same maps; the spec is checked.
* cb_map over the field at a fixed gate: the strip of blockade stays above the critical field on every axis; the
  gap closes with the contacts' law; dense and discrete islands both run; the spec is checked.
"""
import json
import os

import numpy as np
import pytest

import _paths  # noqa: F401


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


def onset(V, G, thr):
    return float(np.min(np.abs(V[G > thr])))


def test_gap_laws():
    from prayoga_negf.sc import Contact
    gl, pb = Contact(delta=1.0, Bc=[1, 1, 2]), Contact(delta=1.0, Bc=[1, 1, 2], law="pair_breaking")
    assert gl.gap([0, 0, 1]) == pytest.approx(np.sqrt(0.75)) and pb.gap([0, 0, 1]) == pytest.approx(0.75)
    assert gl.gap([0.6, 0, 0]) == pytest.approx(0.8) and pb.gap([0.6, 0, 0]) == pytest.approx(0.64)
    assert gl.gap([1.0, 0, 0]) == 0 and pb.gap([0, 0, 2.5]) == 0


def test_wire_rotation_and_frame():
    from prayoga_negf.sc import b_in_plane, b_spherical, to_wire, wire_rotation
    for tilt, az in ((35, -90), (20, 30), (90, 0), (180, 0), (0, 45)):
        R = wire_rotation(tilt, az)
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-12) and np.isclose(np.linalg.det(R), 1)
        assert np.allclose(R[:, 2], b_spherical(1, az, tilt), atol=1e-12)
    R = wire_rotation(35, -90)
    assert np.allclose(to_wire(b_spherical(0.9, -90, 35), R), [0, 0, 0.9], atol=1e-12)   # along the wire
    Bp = to_wire(b_in_plane("YZ", 1.0, 55.0), R)
    assert abs(Bp[2]) < 1e-12 and np.isclose(np.linalg.norm(Bp), 1)                        # across it


def test_tilt_moves_the_angle_minimum():
    from prayoga_negf.sc_jobs import base_sc, contact_of, merged_sc, sweep_points
    c = {"delta_meV": 0.3, "Bc_T": [0.95, 0.75, 6.4], "law": "pair_breaking"}
    for tilt, phi_min in ((0.0, 90.0), (35.0, 55.0)):
        p = merged_sc({"contacts": [c], "orientation": {"tilt_deg": tilt, "azimuth_deg": -90.0},
                       "sweep": {"variable": "angle", "plane": "YZ", "B_T": 0.7, "min": 0, "max": 180, "n": 181}})
        xs, pts = sweep_points(p, base_sc(p, 0), 0)
        gaps = [contact_of(p["contacts"][0]).gap(sc.B) for _, sc in pts]
        assert xs[int(np.argmin(gaps))] == pytest.approx(phi_min, abs=1.0)


def test_dense_island_thresholds():
    from prayoga_negf.coulomb import island_conductance
    V = np.linspace(-1.2, 1.2, 241)
    E_C, d = 0.6, 0.1                                                  # n_g = 1/2 + d
    G = island_conductance(0.5 + d, V, E_C, 0, 0, 0.3, 0.3, 0.01, 0.0)
    assert onset(V, G, 0.02) == pytest.approx(2 * E_C * d, abs=0.015)       # the blockade strip
    assert island_conductance(0.5, V, E_C, 0, 0, 0.3, 0.3, 0.05)[120] > 0.05  # degeneracy: conducting at V = 0
    Vh = np.linspace(-3.5, 3.5, 141)
    Gh = island_conductance(0.5 + d, Vh, E_C, 0, 0, 0.3, 0.3, 0.05)
    assert 0.12 < Gh[-3] < 0.15                                               # towards the series value 0.15
    Gs = island_conductance(0.5 + d, V, E_C, 0.25, 0.25, 0.3, 0.3, 0.01, 1e-4)
    assert onset(V, Gs, 0.02) == pytest.approx(2 * 0.25 + 2 * E_C * d, abs=0.015)


def test_cb_field_map_keeps_the_blockade_strip(tmp_path):
    from prayoga_negf.jobs import run_job
    E_C, d = 0.6, 0.05
    sc = {"contacts": [{"delta_meV": 0.28, "Tc_K": 4.5, "Bc_T": [0.95, 0.92, 1.3], "law": "pair_breaking"}],
          "left": 0, "right": 0, "charging_energy_meV": E_C, "temperature_K": 0.02,
          "bias": {"min_mV": -0.8, "max_mV": 0.8, "n": 81},
          "sweep": {"variable": "B", "direction": "z", "min": 0.0, "max": 2.0, "n": 5},
          "cb": {"island": "dense", "mode": "field", "lever_arm": 0.1, "n0": 0.5 + d, "gate_fixed_mV": 0.0,
                 "G_L": 0.35, "G_R": 0.35, "dynes_meV": 1e-4}}
    r = run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None, run_id="f")
    V, G, X = np.array(r["V"]), np.array(r["G"]), np.array(r["X"])
    assert r["mode"] == "field" and G.shape == (5, 81) and r["label"].startswith("|B|")
    assert onset(V, G[0], 0.02) == pytest.approx(2 * 0.28 + 2 * E_C * d, abs=0.03)       # B = 0: 2 Delta + strip
    for k in (3, 4):                                                                       # 1.5, 2 T > Bc_z
        assert r["lead_gaps_meV"][k] == [0.0, 0.0] and onset(V, G[k], 0.02) == pytest.approx(2 * E_C * d, abs=0.025)
    assert {"csv", "png"} <= set(r["files"])
    sc["cb"].update({"island": "levels", "levels": "manual", "manual_meV": [0.0, 0.0, 0.3, 0.3]})
    r2 = run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None, run_id="l")
    assert np.array(r2["G"]).shape == (5, 81) and r2["island"] == "levels"


def test_dense_gate_map_and_checks(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc_jobs import merged_sc, validate_sc
    sc = {"charging_energy_meV": 0.6, "temperature_K": 0.1, "right": "normal", "bias": {"min_mV": -0.8, "max_mV": 0.8, "n": 41},
          "cb": {"island": "dense", "lever_arm": 0.06, "gate_mV": {"min": 0, "max": 20, "n": 41}}}
    r = run_job(spec(model_file(tmp_path, chain()), "cb_map", sc), str(tmp_path), log=lambda *a: None, run_id="g")
    G = np.array(r["G"])
    assert G.shape == (41, 41) and r["addition_meV"] == [0.6] and r["mode"] == "gate"
    zb = G[:, 20]
    assert np.sum((zb[1:-1] > zb[:-2]) & (zb[1:-1] >= zb[2:]) & (zb[1:-1] > 0.3 * zb.max())) == 2   # n_g = 0.5, 1.5
    bad = merged_sc({"contacts": [{"law": "linear"}], "orientation": {"tilt_deg": 200},
                     "cb": {"island": "x", "mode": "field"}, "sweep": {"variable": "gate"}, "charging_energy_meV": 1})
    msg = " ".join(validate_sc(bad, "cb_map", 10))
    for word in ("law", "tilt_deg", "cb.island", "the sweep is |B| or the field angle"):
        assert word in msg, word


# == field response of a contact (SC4) ===========================================================================
M_TE1 = [[1.10803324, 0.02930492, 0.16146310], [0.02930492, 1.18147448, 0.09555335], [0.16146310, 0.09555335, 0.59171598]]


def test_axes_rotation_and_principal_round_trip():
    from prayoga_negf.sc import Contact, axes_rotation, b_spherical, response_principal
    for t, a, r in ((17, -150, 40), (60, 30, -75), (120, 100, 10), (5, 0, 0)):
        R = axes_rotation(t, a, r)
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-12) and np.isclose(np.linalg.det(R), 1)
        assert np.allclose(R[:, 2], b_spherical(1, a, t), atol=1e-12)
        c = Contact(delta=1.0, Bc=[0.8, 1.0, 1.5], axes=(t, a, r))
        M = c.field_matrix()
        assert np.allclose(M, R @ np.diag([1 / 0.64, 1.0, 1 / 2.25]) @ R.T)
        pr = response_principal(M)
        assert np.allclose(sorted(pr["Bc_T"]), [0.8, 1.0, 1.5]) and pr["Bc_T"][2] == pytest.approx(1.5) and pr["tilt_deg"] == pytest.approx(min(t, 180 - t))   # z'' points to +z
        back = Contact(delta=1.0, Bc=pr["Bc_T"], axes=(pr["tilt_deg"], pr["azimuth_deg"], pr["roll_deg"])).field_matrix()
        assert np.allclose(back, M, atol=1e-12)
        assert c.gap(1.501 * R[:, 2]) == 0 and c.gap(1.4 * R[:, 2]) > 0 and c.gap(0.801 * R[:, 0]) == 0
    m = Contact(delta=1.0, Bc=[5, 5, 5], axes=(30, 0, 0), response=M_TE1, law="pair_breaking")    # response wins
    B = np.array([0.3, -0.4, 0.5])
    assert m.gap(B) == pytest.approx(1 - B @ np.array(M_TE1) @ B)
    assert np.allclose(Contact(delta=1.0, Bc=[1, 2, 3]).field_matrix(), np.diag([1, 0.25, 1 / 9]))   # along x, y, z
    assert Contact(delta=1.0).field_matrix() is None


def test_te_fit_principal_form():
    from prayoga_negf.sc import response_principal
    pr = response_principal(M_TE1)
    assert np.allclose(sorted(pr["Bc_T"]), [0.901, 0.947, 1.368], atol=2e-3) and pr["Bc_T"][2] == max(pr["Bc_T"])
    assert pr["tilt_deg"] == pytest.approx(17.0, abs=0.5)
    z = np.array(pr["axes"])[:, 2]
    assert z[0] < 0 and z[1] < 0                                                  # towards -X, slightly -Y


def test_cb_angle_maps_with_a_response_matrix(tmp_path):
    from prayoga_negf.jobs import run_job
    from prayoga_negf.sc import response_principal
    pr = response_principal(M_TE1)
    base = {"left": 0, "right": 0, "charging_energy_meV": 0.62, "temperature_K": 0.1,
            "bias": {"min_mV": -0.6, "max_mV": 0.6, "n": 61},
            "sweep": {"variable": "angle", "plane": "XZ", "B_T": 0.9, "min": 0, "max": 180, "n": 10},
            "cb": {"island": "dense", "mode": "field", "lever_arm": 0.1, "n0": 0.5 + 0.03 / 0.62, "gate_fixed_mV": 0.0,
                   "G_L": 0.35, "G_R": 0.35, "dynes_meV": 0.01}}
    c0 = {"delta_meV": 0.28, "Tc_K": 4.5, "law": "pair_breaking"}
    a = dict(base, contacts=[dict(c0, response_T2=M_TE1)])
    b = dict(base, contacts=[dict(c0, Bc_T=pr["Bc_T"], axes_deg={"tilt_deg": pr["tilt_deg"], "azimuth_deg": pr["azimuth_deg"],
                                                                  "roll_deg": pr["roll_deg"]})])
    ra = run_job(spec(model_file(tmp_path, chain()), "cb_map", a), str(tmp_path), log=lambda *x: None, run_id="m")
    rb = run_job(spec(model_file(tmp_path, chain()), "cb_map", b), str(tmp_path), log=lambda *x: None, run_id="r")
    assert np.allclose(ra["G"], rb["G"], atol=1e-9)
    gaps = np.array(ra["contact_gaps_meV"])[:, 0]
    X = np.array(ra["X"])
    assert 60 <= X[np.argmin(gaps)] <= 80                                       # XZ minimum moved from 90 deg
    assert gaps[8] > gaps[1] + 0.02                                             # asymmetric: 160 deg wider than 20 deg


def test_response_checks():
    from prayoga_negf.sc_jobs import merged_sc, validate_sc
    bad = merged_sc({"contacts": [{"response_T2": [[1, 0.5, 0], [0, 1, 0], [0, 0, 1]]},
                                  {"response_T2": [[1, 0, 0], [0, -1, 0], [0, 0, 1]]},
                                  {"response_T2": [[1, 0], [0, 1]]},
                                  {"axes_deg": {"tilt_deg": 30}},
                                  {"Bc_T": [1, 1, 1], "axes_deg": {"tilt_deg": 200}}]})
    msg = " ".join(validate_sc(bad, "sc_conductance", 10))
    for word in ("contact 1: the field-response matrix must be symmetric", "contact 2: the field-response matrix must be positive",
                 "contact 3: response_T2 is a 3 x 3", "contact 4: rotated critical-field axes need", "contact 5: the critical-field axes' tilt"):
        assert word in msg, word
    ok = merged_sc({"contacts": [{"delta_meV": 0.3, "response_T2": M_TE1}, {"delta_meV": 0.3, "Bc_T": [1, 1, 2],
                                                                           "axes_deg": {"tilt_deg": 17, "azimuth_deg": -150, "roll_deg": 0}}]})
    assert not [e for e in validate_sc(ok, "sc_conductance", 10) if e.startswith("contact")]
