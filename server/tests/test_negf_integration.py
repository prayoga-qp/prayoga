# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""NEGF Transport at the end of the whole chain, with real Quantum ESPRESSO data: a DFT illustrative project's
finished run (examples/dft) is opened, imported into an SKFitter project, read and fitted there, and the fit -
listed by /negf/fits - becomes the SK model of a device whose transmission (and, for the magnet, spin-resolved
transmission; for diamond a self-consistent run) is computed. Diamond (dft-c) and ferromagnetic bcc iron (dft-fe)."""
import os

import numpy as np
import pytest

from conftest import ROOT

EX = os.path.join(ROOT, "examples", "dft")
pytestmark = pytest.mark.skipif(not os.path.isdir(os.path.join(EX, "dft-c")), reason="no DFT illustrative projects")

OPTS = {"method": "ls", "n_starts": 4, "refine_max_nfev": 300, "seed": 0, "k_stride": 2}


def has_kwant():
    try:
        import kwant  # noqa: F401
        return True
    except ImportError:
        return False


needs_kwant = pytest.mark.skipif(not has_kwant(), reason="Kwant is not installed")


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params})


def fit_from_dft_example(client, h, example, seed, cfg):
    """Open the DFT example, import its run into a new SKFitter project, read it and fit; returns the fit item."""
    p = client.post(f"/api/examples/{example}/open", headers=h)
    assert p.status_code == 200, p.text
    run = p.json()["settings"]["dft"]["job"]
    job = client.get(f"/api/jobs/{run}", headers=h).json()
    assert job["status"] == "succeeded", job.get("error")
    spid = client.post("/api/projects", headers=h, json={"product": "skfitter", "name": f"{seed} fit"}).json()["id"]
    imp = client.post("/api/skfitter/import_dft", headers=h, json={"project_id": spid, "job_id": run})
    assert imp.status_code == 200, imp.text
    read = submit(client, h, spid, "skfitter.dft", {"dft": {"code": "espresso", "files": imp.json()["files"]},
                                                    "seed": seed}).json()
    assert read["status"] == "succeeded", read.get("error")
    r = read["result"]
    fit = submit(client, h, spid, "skfitter.fit", {"dft": r["dft"], "elements": r["meta"]["elements"], "cfg": cfg,
                                                   "opts": dict(OPTS), "seed": seed, "initial": {}, "bounds": {}}).json()
    assert fit["status"] == "succeeded", (fit.get("error"), fit.get("log", "")[-1500:])
    client.patch(f"/api/projects/{spid}", headers=h, json={"settings": {"skfitter": {"fit_job": fit["id"]}}})
    item = next(f for f in client.get("/api/negf/fits", headers=h).json() if f["fit_job"] == fit["id"])
    assert item["current"] and item["project_id"] == spid
    return item


def model_job(client, h, negf, item):
    m = submit(client, h, negf, "negf.model", item["model_params"]).json()
    assert m["status"] == "succeeded", (m.get("error"), m.get("log", "")[-1500:])
    return m["result"]


@needs_kwant
def test_diamond_from_a_dft_run(client, alice):
    cfg = {"orbital_config": {"C": ["s", "p"]}, "magnetic_orbitals": {}, "n_bands_below": 4, "n_bands_above": 4,
           "n_neighbors": 2, "symprec": 1e-3, "fit_eta": False, "fixed_eta": 2.5, "include_soc": False,
           "non_orthogonal": False, "tb_nelect": None}
    item = fit_from_dft_example(client, alice, "dft-c", "diamond", cfg)
    negf = client.post("/api/projects", headers=alice, json={"product": "negf", "name": "diamond wire"}).json()["id"]
    res = model_job(client, alice, negf, item)
    s = res["summary"]
    assert s["formula"] == "C2" and s["orbitals_per_cell"] == 8 and not s["spinful"] and s["kind"] == "sk"
    spec = {"transport_axis": 0, "length": 3, "cells": {"1": 2, "2": 2}}
    g = client.post("/api/negf/device", headers=alice, json={"model_file": res["model_file"], "spec": spec,
                                                             "project_id": negf}).json()
    assert g["errors"] == [] and g["within_limit"]
    t = submit(client, alice, negf, "negf.transmission", {"model_file": res["model_file"], "spec": {
        **spec, "energies": {"min": -10, "max": 10, "n": 41}}}).json()
    assert t["status"] == "succeeded", t.get("error")
    T = np.array(t["result"]["T"])
    assert (T > -1e-9).all() and T.max() >= 1 and np.allclose(T, np.round(T), atol=1e-6)   # a perfect wire: channels
    E = np.linspace(-10, 10, 41)
    assert np.allclose(T[(E > 0.4) & (E < 3.6)], 0, atol=1e-9)          # diamond's gap above E_F (the VBM in QE)
    sc = submit(client, alice, negf, "negf.scf", {"model_file": res["model_file"], "spec": {
        **spec, "length": 4, "calculation": "scf", "energies": {"min": -1, "max": 1, "n": 3},
        "electrostatics": {"poisson": True}}}).json()
    assert sc["status"] == "succeeded", (sc.get("error"), sc.get("log", "")[-1500:])


@needs_kwant
def test_iron_from_a_spin_polarised_dft_run(client, alice):
    cfg = {"orbital_config": {"Fe": ["s", "d"]}, "magnetic_orbitals": {"Fe": ["s", "d"]}, "n_bands_below": 5,
           "n_bands_above": 1, "n_neighbors": 2, "symprec": 1e-3, "fit_eta": False, "fixed_eta": 2.5,
           "include_soc": False, "non_orthogonal": False, "tb_nelect": None}
    item = fit_from_dft_example(client, alice, "dft-fe", "iron", cfg)
    negf = client.post("/api/projects", headers=alice, json={"product": "negf", "name": "iron wire"}).json()["id"]
    res = model_job(client, alice, negf, item)
    s = res["summary"]
    assert s["spinful"] and s["magnetic"] and not s["soc"] and s["spin_resolved_possible"]
    spec = {"transport_axis": 0, "length": 2, "cells": {"1": 1, "2": 1}, "spin": "auto",
            "energies": {"min": -1, "max": 1, "n": 5}}
    t = submit(client, alice, negf, "negf.transmission", {"model_file": res["model_file"], "spec": spec}).json()
    assert t["status"] == "succeeded", (t.get("error"), t.get("log", "")[-1500:])
    r = t["result"]
    up, dn = np.array(r["T_up"]), np.array(r["T_down"])
    assert np.allclose(up + dn, r["T"], atol=1e-8) and not np.allclose(up, dn)        # a ferromagnet
