# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Superconducting contacts on the web (phase SC1): the negf.sc_conductance and negf.sc_map jobs, their plan limits
and their files."""
import os

import numpy as np
import pytest

from conftest import ROOT, upload

MODEL = os.path.join(ROOT, "negf", "examples", "models", "graphene_pz_model.json")
DEVICE = {"transport_axis": 0, "length": 4, "cells": {"1": 4, "2": 1}}
SC = {"contacts": [{"name": "Pd", "delta_meV": 0.3}], "left": "normal", "right": 0, "mu_meV": 300,
      "bias": {"min_mV": -1, "max_mV": 1, "n": 5}}
pytestmark = pytest.mark.skipif(not os.path.isfile(MODEL), reason="no NEGF sample model")


def has_kwant():
    try:
        import kwant  # noqa: F401
        return True
    except ImportError:
        return False


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})


@pytest.fixture
def model(client, alice):
    pid = client.post("/api/projects", headers=alice, json={"product": "negf", "name": "nanowire"}).json()["id"]
    with open(MODEL, "rb") as fh:
        fid = upload(client, alice, pid, name="graphene_pz_model.json", data=fh.read()).json()["id"]
    return pid, fid


def test_limit_is_registered(client, alice):
    keys = {s["key"] for s in client.get("/api/registry", headers=alice).json()["limits"]}
    assert "negf.sc_max_map_points" in keys


def test_plan_limits_and_checks(client, alice, model):
    pid, fid = model
    r = submit(client, alice, pid, "negf.sc_conductance",
               {"model_file": fid, "spec": {**DEVICE, "superconductivity": {**SC, "bias": {"n": 5000}}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_energy_points"
    r = submit(client, alice, pid, "negf.sc_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": {
        **SC, "sweep": {"variable": "B", "min": 0, "max": 2, "n": 500}}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_field_points"
    r = submit(client, alice, pid, "negf.sc_conductance",
               {"model_file": fid, "spec": {**DEVICE, "superconductivity": {**SC, "left": 0}}})
    assert r.status_code == 422 and "both leads are superconducting" in r.text


@pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")
def test_conductance_and_map_jobs(client, alice, model):
    pid, fid = model
    j = submit(client, alice, pid, "negf.sc_conductance", {"model_file": fid, "spec": {**DEVICE, "superconductivity": SC}}).json()
    assert j["status"] == "succeeded", j
    r = j["result"]
    assert len(r["G"]) == 5 and r["device"]["bdg"] and r["device"]["orbitals"] == 4 * 4 * 2 * 2 * 2
    assert r["files"]["sc_conductance.csv"] and r["files"]["zip"]
    m = submit(client, alice, pid, "negf.sc_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": {
        **SC, "peierls": False, "sweep": {"variable": "angle", "plane": "XY", "B_T": 0.9, "min": 0, "max": 90, "n": 3}}}}).json()
    assert m["status"] == "succeeded", m
    assert np.array(m["result"]["G"]).shape == (3, 5) and m["result"]["files"]["sc_map.png"]


def test_sc2_kinds_and_limits(client, alice, model):
    pid, fid = model
    r = submit(client, alice, pid, "negf.sc_abs", {"model_file": fid, "spec": {**DEVICE, "superconductivity": {
        **SC, "regions": [{"cells": [0, 2], "contact": 0}, {"cells": [2, 4], "contact": 1}],
        "contacts": [{"delta_meV": 0.3}, {"delta_meV": 0.3}], "abs": {"contact": 1, "n": 600}}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_energy_points"
    r = submit(client, alice, pid, "negf.sc_abs", {"model_file": fid, "spec": {**DEVICE, "superconductivity": SC}})
    assert r.status_code == 422 and "two superconducting regions" in r.text


@pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")
def test_tunnel_job(client, alice, model):
    pid, fid = model
    sc = {**SC, "left": 0, "right": 1, "contacts": [{"delta_meV": 0.3}, {"delta_meV": 0.25}], "method": "tunnel",
          "tunnel": {"probe_contact": 0, "wire": "bcs", "wire_contact": 1, "gamma_meV": 0.001},
          "bias": {"min_mV": 0, "max_mV": 1, "n": 101}}
    j = submit(client, alice, pid, "negf.sc_conductance", {"model_file": fid, "spec": {**DEVICE, "superconductivity": sc}}).json()
    assert j["status"] == "succeeded", j
    V, G = np.array(j["result"]["V"]), np.array(j["result"]["G"])
    assert abs(V[np.argmax(G)] - 0.55) <= 0.011 and j["result"]["method"] == "tunnel"


def test_continuum_model_and_fit(client, alice):
    pid = client.post("/api/projects", headers=alice, json={"product": "negf", "name": "continuum"}).json()["id"]
    c = {"seed": "te_wire", "diameter_nm": 30, "grid_nm": 5, "masses": [0.11, 0.11, 0.26], "band": "valence",
         "E0_meV": 10.0, "soc_meV_nm": [[20, 0, 0], [0, 20, 0], [0, 0, 20]]}
    j = submit(client, alice, pid, "negf.model", {"continuum": c}).json()
    assert j["status"] == "succeeded", j
    s = j["result"]["summary"]
    assert s["kind"] == "continuum" and s["spinful"] and s["reach"] == [1, 0, 0] and s["n_sites"] > 20
    bad = submit(client, alice, pid, "negf.model", {"continuum": {**c, "masses": [0, 1, 1]}})
    assert bad.status_code == 422 and "masses" in bad.text
    # the fit of a bulk model with known parameters (a continuum model itself, at k0 = 0)
    b = submit(client, alice, pid, "negf.model", {"continuum": {**c, "seed": "bulk", "shape": "bulk", "grid_nm": 0.25}}).json()
    f = submit(client, alice, pid, "negf.continuum_fit", {"model_file": b["result"]["model_file"], "k0_frac": [0, 0, 0],
                                                          "band": 0}).json()
    assert f["status"] == "succeeded", f
    p = f["result"]["params"]
    assert p["band"] == "valence" and np.allclose(p["masses"], [0.11, 0.11, 0.26], rtol=0.02)


@pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")
def test_cb_map_checks_and_limits(client, alice, model):
    pid, fid = model
    cb = {**SC, "charging_energy_meV": 1.0, "cb": {"levels": "manual", "manual_meV": [0, 0.5], "gate_mV": {"n": 5000}}}
    r = submit(client, alice, pid, "negf.cb_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": cb}})
    assert r.status_code == 422 or (r.status_code == 403 and r.json()["limit"] == "negf.max_energy_points")
    cb = {**SC, "charging_energy_meV": 0.0, "cb": {"levels": "manual", "manual_meV": [0, 0.5]}}
    r = submit(client, alice, pid, "negf.cb_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": cb}})
    assert r.status_code == 422 and "charging energy" in r.text
    cb = {**SC, "charging_energy_meV": 1.0, "bias": {"min_mV": -2, "max_mV": 2, "n": 21},
          "cb": {"levels": "manual", "manual_meV": [0, 0.5], "gate_mV": {"min": 0, "max": 25, "n": 51}}}
    j = submit(client, alice, pid, "negf.cb_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": cb}}).json()
    assert j["status"] == "succeeded", j
    assert np.array(j["result"]["G"]).shape == (51, 21) and j["result"]["files"]["cb_map.png"]


@pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")
def test_sc4_island_field_map_and_orientation(client, alice, model):
    """Phase SC4: a dense-level island over the field at a fixed gate, with a tilted wire and the pair-breaking law;
    the sweep must be a field, the sweep points count against the plan."""
    pid, fid = model
    cb = {**SC, "contacts": [{"delta_meV": 0.28, "Bc_T": [0.95, 0.75, 6.4], "law": "pair_breaking"}], "left": 0, "right": 0,
          "charging_energy_meV": 0.6, "orientation": {"tilt_deg": 35, "azimuth_deg": -90},
          "bias": {"min_mV": -0.8, "max_mV": 0.8, "n": 41},
          "sweep": {"variable": "angle", "plane": "YZ", "B_T": 0.9, "min": 0, "max": 180, "n": 7},
          "cb": {"island": "dense", "mode": "field", "lever_arm": 0.1, "n0": 0.55, "G_L": 0.35, "G_R": 0.35}}
    j = submit(client, alice, pid, "negf.cb_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": cb}}).json()
    assert j["status"] == "succeeded", j
    r = j["result"]
    assert r["mode"] == "field" and np.array(r["G"]).shape == (7, 41) and r["orientation"]["tilt_deg"] == 35
    assert r["files"]["sc_map.png"] and "φ" in r["label"]
    bad = {**cb, "sweep": {"variable": "gate", "min": 0, "max": 1, "n": 5}}
    r = submit(client, alice, pid, "negf.cb_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": bad}})
    assert r.status_code == 422 and "field angle" in r.text
    big = {**cb, "sweep": {**cb["sweep"], "n": 100000}}
    r = submit(client, alice, pid, "negf.cb_map", {"model_file": fid, "spec": {**DEVICE, "superconductivity": big}})
    assert r.status_code in (403, 422)
