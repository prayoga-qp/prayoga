# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport on the web: a saved SKFitter fit becomes an SK model, the device is drawn and sized against the
plan, and transmission / I-V / LDOS jobs run with the Phase 1 core and store their files."""
import json
import os

import numpy as np
import pytest

from conftest import ROOT, upload

DATA = os.path.join(ROOT, "examples", "skfitter", "graphene-basic")
MODEL = os.path.join(ROOT, "negf", "examples", "models", "graphene_pz_model.json")
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(DATA, "vasprun.xml")), reason="no SKFitter sample data")

CFG = {"orbital_config": {"C": ["pz"]}, "magnetic_orbitals": {}, "n_bands_below": 1, "n_bands_above": 1,
       "n_neighbors": 1, "symprec": 1e-3, "fit_eta": False, "fixed_eta": 2.5, "include_soc": False,
       "non_orthogonal": False, "tb_nelect": None}
OPTS = {"method": "ls", "n_starts": 2, "refine_max_nfev": 50, "seed": 0, "k_stride": 1}
DEVICE = {"transport_axis": 0, "length": 4, "cells": {"1": 6, "2": 1}}
G0 = 7.748091729e-5


def has_kwant():
    try:
        import kwant  # noqa: F401
        return True
    except ImportError:
        return False


needs_kwant = pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})


@pytest.fixture
def fitted(client, alice):
    """An SKFitter project with a finished fit (graphene p_z, nearest neighbours)."""
    pid = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "graphene"}).json()["id"]
    ids = {role: upload(client, alice, pid, name=name, data=read(os.path.join(DATA, name))).json()["id"]
           for role, name in (("vasprun", "vasprun.xml"), ("kpoints", "KPOINTS"))}
    dft = submit(client, alice, pid, "skfitter.dft", {"dft": {"code": "vasp", "files": ids}, "seed": "graphene"}).json()
    assert dft["status"] == "succeeded", dft
    r = dft["result"]
    fit = submit(client, alice, pid, "skfitter.fit", {"dft": r["dft"], "elements": r["meta"]["elements"],
                 "cfg": dict(CFG), "opts": dict(OPTS), "seed": "graphene", "initial": {}, "bounds": {}}).json()
    assert fit["status"] == "succeeded", fit
    client.patch(f"/api/projects/{pid}", headers=alice, json={"settings": {"skfitter": {"fit_job": fit["id"]}}})
    return pid, fit


@pytest.fixture
def negf_project(client, alice):
    return client.post("/api/projects", headers=alice, json={"product": "negf", "name": "ribbon"}).json()["id"]


def test_negf_is_a_product_with_limits(client, alice):
    reg = client.get("/api/registry", headers=alice).json()
    assert "negf" in [p["key"] for p in reg["products"]]
    keys = {s["key"] for s in reg["limits"]}
    assert {"negf.enabled", "negf.max_device_orbitals", "negf.max_energy_points", "negf.max_bias_points",
            "negf.scf_max_device_orbitals", "negf.scf_max_grid_points"} <= keys
    st = client.get("/api/negf/status", headers=alice).json()
    assert st["ok"] == has_kwant()


def test_fit_becomes_model_and_device(client, alice, fitted, negf_project):
    pid, fit = fitted
    fits = client.get("/api/negf/fits", headers=alice).json()
    item = next(f for f in fits if f["fit_job"] == fit["id"])
    assert item["current"] and item["project_id"] == pid and item["seed"] == "graphene"
    m = submit(client, alice, negf_project, "negf.model", item["model_params"]).json()
    assert m["status"] == "succeeded", m
    s = m["result"]["summary"]
    assert s["formula"] == "C2" and s["orbitals_per_cell"] == 2 and not s["spinful"]
    g = client.post("/api/negf/device", headers=alice,
                    json={"model_file": m["result"]["model_file"], "spec": DEVICE, "project_id": negf_project}).json()
    assert g["errors"] == [] and g["orbitals"] == 4 * 6 * 2 and g["within_limit"]
    assert g["sites_total"] == (4 + 2) * 6 * 2 and set(g["region"]) == {"left lead", "device", "right lead"}
    bad = client.post("/api/negf/device", headers=alice, json={"model_file": m["result"]["model_file"],
                                                               "spec": {"length": 0}}).json()
    assert bad["errors"] and "length" in bad["errors"][0]


def test_uploaded_model_file(client, alice, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    m = submit(client, alice, negf_project, "negf.model", {"model_file": fid}).json()
    assert m["status"] == "succeeded" and m["result"]["model_file"] == fid
    junk = upload(client, alice, negf_project, name="x_model.json", data=b'{"format": "nope"}').json()["id"]
    bad = submit(client, alice, negf_project, "negf.model", {"model_file": junk}).json()
    assert bad["status"] == "failed" and "not an SK model file" in bad["error"]


@needs_kwant
def test_transmission_iv_ldos_jobs(client, alice, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    t = submit(client, alice, negf_project, "negf.transmission",
               {"model_file": fid, "spec": {**DEVICE, "energies": {"min": -1, "max": 1, "n": 11}}}).json()
    assert t["status"] == "succeeded", t
    r = t["result"]
    assert np.allclose(r["T"], 1.0) and r["files"]["zip"] and r["files"]["transmission.csv"]
    assert client.get(f"/api/files/{r['files']['transmission.png']}/download", headers=alice).status_code in (200, 307)
    # "Download data": spec, result and CSV; "Download figures": every plot as PNG (300 dpi) + SVG with the footer
    import io
    import zipfile
    data = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['files']['zip']}/download", headers=alice).content))
    figs = zipfile.ZipFile(io.BytesIO(client.get(f"/api/files/{r['figures_file']}/download", headers=alice).content))
    assert not [n for n in data.namelist() if n.endswith((".png", ".svg"))]
    stems = {n.rsplit(".", 1)[0] for n in figs.namelist()}
    assert stems and sorted(figs.namelist()) == sorted([f"{st}.{x}" for st in stems for x in ("png", "svg")])
    assert {st.split("/")[-1] for st in stems} >= {"transmission"}
    svg = figs.read(next(n for n in figs.namelist() if n.endswith("transmission.svg"))).decode()
    assert "NEGF Transport: transmission" in svg and "run " in svg
    iv = submit(client, alice, negf_project, "negf.iv", {"model_file": fid, "spec": {**DEVICE, "iv": {
        "bias_min": -0.2, "bias_max": 0.2, "n": 5, "temperature_K": 0}}}).json()
    assert iv["status"] == "succeeded", iv
    assert np.allclose(iv["result"]["I"], G0 * np.array(iv["result"]["V"]), rtol=1e-9, atol=1e-15)
    ld = submit(client, alice, negf_project, "negf.ldos", {"model_file": fid, "spec": {**DEVICE, "ldos": {"energy": 0.3}}}).json()
    assert ld["status"] == "succeeded" and len(ld["result"]["ldos"]) == 48


def test_plan_limits(client, alice, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    r = submit(client, alice, negf_project, "negf.transmission",
               {"model_file": fid, "spec": {**DEVICE, "energies": {"min": -1, "max": 1, "n": 5000}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_energy_points"
    r = submit(client, alice, negf_project, "negf.iv", {"model_file": fid, "spec": {**DEVICE, "iv": {"n": 101}}})
    assert r.status_code == 403 and r.json()["limit"] == "negf.max_bias_points"
    bad = submit(client, alice, negf_project, "negf.transmission", {"model_file": fid, "spec": {"length": 0}})
    assert bad.status_code == 422 and "length" in bad.text
    if has_kwant():                                  # the device size is checked in the worker (it needs the model)
        big = submit(client, alice, negf_project, "negf.transmission", {"model_file": fid, "spec": {
            "length": 400, "cells": {"1": 40, "2": 1}, "energies": {"min": 0, "max": 1, "n": 2}}}).json()
        assert big["status"] == "failed" and "Device size" in big["error"]


def test_other_users_cannot_use_my_model(client, alice, login, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    bob = login("bob@example.org")
    assert client.post("/api/negf/device", headers=bob, json={"model_file": fid, "spec": DEVICE}).status_code == 404


ES = {"mu": 0.3, "vacuum": 4, "gates": [{"name": "finger", "side": "below", "distance": 4, "voltage": 0.5,
                                         "eps_r": 3.9, "x": [3, 8]}]}


def test_device_view_with_electrostatics(client, alice, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    g = client.post("/api/negf/device", headers=alice, json={"model_file": fid, "project_id": negf_project,
                    "spec": {**DEVICE, "electrostatics": ES}}).json()
    es = g["electrostatics"]
    assert not es["errors"] and es["gates"][0]["box"]["z"][1] == -4.0 and es["grid_points"] > 0
    assert len(g["frame_positions"]) == len(g["positions"]) and g["frame_extent"][0] == [0.0, 0.0, 0.0]
    bad = client.post("/api/negf/device", headers=alice, json={"model_file": fid, "project_id": negf_project,
                      "spec": {**DEVICE, "electrostatics": {"grid": 50}}}).json()
    assert bad["electrostatics"]["errors"]


@needs_kwant
def test_self_consistent_jobs(client, alice, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    j = submit(client, alice, negf_project, "negf.scf", {"model_file": fid, "spec": {
        **DEVICE, "electrostatics": ES, "energies": {"min": -1, "max": 1, "n": 11}}}).json()
    assert j["status"] == "succeeded", j
    r = j["result"]
    assert r["scf"]["converged"] and r["scf"]["induced_electrons"] > 0 and r["files"]["potential.png"]
    iv = submit(client, alice, negf_project, "negf.scf_iv", {"model_file": fid, "spec": {
        **DEVICE, "electrostatics": ES, "iv": {"bias_min": -0.1, "bias_max": 0.1, "n": 3, "dE": 0.004}}}).json()
    assert iv["status"] == "succeeded", iv
    assert iv["result"]["I"][1] == 0.0 and len(iv["result"]["profiles_U"]) == 3


@needs_kwant
def test_self_consistent_limits(client, alice, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    big = submit(client, alice, negf_project, "negf.scf", {"model_file": fid, "spec": {
        "length": 60, "cells": {"1": 20, "2": 1}, "electrostatics": ES}}).json()       # 2400 orbitals > 2000 (Base)
    assert big["status"] == "failed" and "Self-consistent device size" in big["error"]
    grid = submit(client, alice, negf_project, "negf.scf", {"model_file": fid, "spec": {
        **DEVICE, "electrostatics": {**ES, "grid": 0.2, "vacuum": 30}}}).json()
    assert grid["status"] == "failed" and "Electrostatics grid" in grid["error"]


@needs_kwant
def test_hubbard_job(client, alice, negf_project):
    fid = upload(client, alice, negf_project, name="graphene_pz_model.json", data=read(MODEL)).json()["id"]
    j = submit(client, alice, negf_project, "negf.scf", {"model_file": fid, "spec": {
        **DEVICE, "electrostatics": {"poisson": False, "hubbard": {"U": {"C": 2.7}}},
        "energies": {"min": -1, "max": 1, "n": 5}}}).json()
    assert j["status"] == "succeeded", j
    r = j["result"]
    assert r["hubbard"]["max_moment"] > 0.2 and r["T_up"] and r["files"]["moments.png"]
    bad = submit(client, alice, negf_project, "negf.scf", {"model_file": fid, "spec": {
        **DEVICE, "electrostatics": {"hubbard": {"U": -2}}}})
    assert bad.status_code == 422 and "hubbard" in bad.text


@needs_kwant
def test_wannier90_model(client, alice, negf_project):
    import sys
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from test_negf_wannier import EF, graphene, real_space, write_hr, write_wout
    g = graphene()
    hr = upload(client, alice, negf_project, name="gr_hr.dat", data=write_hr(real_space(g)).encode()).json()["id"]
    wout = upload(client, alice, negf_project, name="gr.wout", data=write_wout(g, g.cart_coords).encode()).json()["id"]
    bad = submit(client, alice, negf_project, "negf.model", {"wannier": {"hr": hr, "spin": "collinear"}})
    assert bad.status_code == 422 and "spin-down" in bad.text and ".wout" in bad.text
    m = submit(client, alice, negf_project, "negf.model", {"wannier": {"hr": hr, "wout": wout, "efermi": EF,
                                                                       "seed": "gr"}}).json()
    assert m["status"] == "succeeded", m
    s = m["result"]["summary"]
    assert s["kind"] == "wannier" and s["orbitals_per_cell"] == 2 and not s["spinful"]
    t = submit(client, alice, negf_project, "negf.transmission", {"model_file": m["result"]["model_file"], "spec": {
        **DEVICE, "energies": {"min": -1, "max": 1, "n": 5}}}).json()
    assert t["status"] == "succeeded" and np.allclose(t["result"]["T"], 1.0)
