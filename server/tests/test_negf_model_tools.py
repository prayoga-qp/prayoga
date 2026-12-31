# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport on the web, phase M2c: modifying a model (fields, gap changes) and the band-edge tools, and the
field calculations (T(B, E) maps, lead bands) as jobs with plan limits.

* negf.modify saves a new model file (base + modifiers); its summary lists the modifiers, and a sublattice mass
  opens a gap in graphene (checked through negf.band_edges and through transmission).
* negf.band_edges on the three-band MoS2 model: out-of-plane g factors +3 / -3 (valence band) in the two valleys,
  the valleys found by themselves; angle sweeps and the band zoom with a field.
* Plan limits: field points of a sweep (negf.max_field_points), energy points of a T(B, E) map.
"""
import json
import os

import numpy as np
import pytest

from conftest import ROOT, upload

MODEL = os.path.join(ROOT, "negf", "examples", "models", "graphene_pz_model.json")
DEVICE = {"transport_axis": 0, "length": 3, "cells": {"1": 6, "2": 1}}


def has_kwant():
    try:
        import kwant  # noqa: F401
        return True
    except ImportError:
        return False


needs_kwant = pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})


@pytest.fixture
def project(client, alice):
    return client.post("/api/projects", headers=alice, json={"product": "negf", "name": "fields"}).json()["id"]


@pytest.fixture
def graphene(client, alice, project):
    with open(MODEL, "rb") as fh:
        return upload(client, alice, project, name="graphene_pz_model.json", data=fh.read()).json()["id"]


@pytest.fixture
def mos2(client, alice, project):
    from prayoga_tb import textbook
    data = json.dumps(textbook.mos2_three_band().to_dict()).encode()
    return upload(client, alice, project, name="mos2_model.json", data=data).json()["id"]


def test_limits_are_registered(client, alice):
    keys = {s["key"] for s in client.get("/api/registry", headers=alice).json()["limits"]}
    assert "negf.max_field_points" in keys


def test_modify_and_band_edges(client, alice, project, graphene):
    j = submit(client, alice, project, "negf.modify", {"model_file": graphene, "modifiers": [
        {"kind": "onsite_shift", "shift": 0.1, "sites": [0]}, {"kind": "onsite_shift", "shift": -0.1, "sites": [1]}]})
    j = j.json()
    assert j["status"] == "succeeded", j
    r = j["result"]
    assert r["base_file"] == graphene and r["seed"] == "graphene_pz_modified" and len(r["modifiers"]) == 2
    s = r["summary"]
    assert [m["kind"] for m in s["modifiers"]] == ["onsite_shift", "onsite_shift"] and s["two_d"]
    assert set(s["valleys"]) == {"K", "K'"}
    e = submit(client, alice, project, "negf.band_edges", {"model_file": r["model_file"],
                                                            "request": {"analysis": "edges"}}).json()
    assert e["status"] == "succeeded", e
    assert abs(e["result"]["edges"]["gap"] - 0.2) < 1e-6 and e["result"]["edges"]["gap_type"] == "direct"
    assert abs(e["result"]["valley_edges"]["K"]["gap"] - 0.2) < 1e-6
    # modifying a modified model adds to its list; the base stays the original
    j2 = submit(client, alice, project, "negf.modify", {"model_file": r["model_file"], "modifiers": [
        {"kind": "zeeman", "B": [0, 0, 5]}]}).json()
    assert j2["status"] == "succeeded" and [m["kind"] for m in j2["result"]["modifiers"]][-2:] == ["spinful", "zeeman"]
    assert j2["result"]["summary"]["spinful"]


def test_modify_checks(client, alice, project, graphene):
    for mods, word in (([], "modifiers"), ([{"kind": "nope"}], "modifier 1"),
                       ([{"kind": "zeeman", "B": [1, 2]}], "zeeman"),
                       ([{"kind": "scissor", "delta": 0.3, "mesh": [100, 100, 1]}], "scissor mesh")):
        r = submit(client, alice, project, "negf.modify", {"model_file": graphene, "modifiers": mods})
        assert r.status_code == 422 and word in r.text, (mods, r.text)
    r = submit(client, alice, project, "negf.modify", {"modifiers": [{"kind": "zeeman"}]})
    assert r.status_code == 422 and "model first" in r.text


def test_modify_atomic_soc(client, alice, project, graphene):
    j = submit(client, alice, project, "negf.modify", {"model_file": graphene, "modifiers": [
        {"kind": "atomic_soc", "lam": {"C_p": 0.006}}]}).json()
    assert j["status"] == "failed" and "vanishes" in j["error"], j                  # graphene: a lone pz has no L
    r = submit(client, alice, project, "negf.modify", {"model_file": graphene, "modifiers": [
        {"kind": "atomic_soc", "lam": {"C_q": 0.1}}]})
    assert r.status_code == 422 and "atomic_soc" in r.text


def test_valley_g_factors_of_mos2(client, alice, project, mos2):
    j = submit(client, alice, project, "negf.band_edges", {"model_file": mos2, "request": {
        "analysis": "field", "sweep": {"B_min": 0, "B_max": 10, "n": 3, "direction": "out-of-plane"}}}).json()
    assert j["status"] == "succeeded", j
    r = j["result"]
    assert set(r["valleys"]) == {"K", "K'"} and len(r["rows"]) == 3 and r["files"]["csv"]
    g = {k: v["g"] for k, v in r["slopes"].items()}
    assert abs(abs(g["K:vb"]) - 3) < 0.02 and abs(g["K:vb"] + g["K':vb"]) < 0.02
    assert sorted(round(g[k]) for k in ("K:gap", "K':gap")) == [-4, 2]
    a = submit(client, alice, project, "negf.band_edges", {"model_file": mos2, "request": {
        "analysis": "angle", "B": 10, "angles": {"min": 0, "max": 90, "n": 3}}}).json()
    assert a["status"] == "succeeded" and [row["theta_deg"] for row in a["result"]["rows"]] == [0, 45, 90]
    b = submit(client, alice, project, "negf.band_edges", {"model_file": mos2, "request": {
        "analysis": "bands", "B": [0, 0, 20], "window": 0.2}}).json()
    assert b["status"] == "succeeded", b
    rb = b["result"]
    assert [t[1] for t in rb["ticks"]] == ["Γ", "M", "K", "Γ", "K'"]
    E0, E1 = np.array(rb["bands"]["energies"]), np.array(rb["bands_field"]["energies"])
    assert E0.shape == E1.shape and E0.shape[0] == len(rb["bands"]["x"])                 # spinful model: same bands
    assert 1e-3 < np.abs(E1 - E0).max() < 0.02                                           # Zeeman: meV at 20 T


def test_band_edge_checks_and_limits(client, alice, project, mos2):
    r = submit(client, alice, project, "negf.band_edges", {"model_file": mos2, "request": {
        "analysis": "field", "sweep": {"n": 500}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_field_points"
    r = submit(client, alice, project, "negf.band_edges", {"model_file": mos2, "request": {"analysis": "x"}})
    assert r.status_code == 422 and "analysis" in r.text
    r = submit(client, alice, project, "negf.band_edges", {"model_file": mos2, "request": {
        "analysis": "field", "sweep": {"direction": "sideways"}}})
    assert r.status_code == 422 and "direction" in r.text


def test_field_calculation_limits(client, alice, project, graphene):
    r = submit(client, alice, project, "negf.field_sweep", {"model_file": graphene, "spec": {
        **DEVICE, "energies": {"min": 0, "max": 1, "n": 5}, "field_sweep": {"n": 500}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_field_points"
    r = submit(client, alice, project, "negf.lead_bands", {"model_file": graphene, "spec": {
        **DEVICE, "lead_bands": {"nk": 5000}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_energy_points"


@needs_kwant
def test_field_jobs_run(client, alice, project, graphene):
    f = submit(client, alice, project, "negf.field_sweep", {"model_file": graphene, "spec": {
        **DEVICE, "cells": {"1": 30, "2": 1}, "energies": {"min": 0.05, "max": 0.3, "n": 3},
        "field": {"zeeman": False}, "field_sweep": {"B_min": 250, "B_max": 350, "n": 3}}}).json()
    assert f["status"] == "succeeded", f
    assert np.allclose(f["result"]["T"], 1.0, atol=1e-6) and f["result"]["files"]["field_sweep.png"]
    b = submit(client, alice, project, "negf.lead_bands", {"model_file": graphene, "spec": {
        **DEVICE, "field": {"B": [0, 0, 100.0], "zeeman": False}, "lead_bands": {"nk": 21}}}).json()
    assert b["status"] == "succeeded", b
    assert np.array(b["result"]["bands"]).shape == (21, 12)


@needs_kwant
def test_modified_model_in_transport(client, alice, project, graphene):
    m = submit(client, alice, project, "negf.modify", {"model_file": graphene, "modifiers": [
        {"kind": "onsite_shift", "shift": 0.4, "sites": [0]},
        {"kind": "onsite_shift", "shift": -0.4, "sites": [1]}]}).json()["result"]
    t = submit(client, alice, project, "negf.transmission", {"model_file": m["model_file"], "spec": {
        **DEVICE, "energies": {"min": -0.1, "max": 0.1, "n": 3}}}).json()
    assert t["status"] == "succeeded", t
    assert np.allclose(t["result"]["T"], 0.0, atol=1e-8)            # inside the opened gap
