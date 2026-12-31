# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The graphene + spin-orbit demo (tools/qe_2d, examples/skfitter/graphene-soc) through the web jobs, as a user runs it:
Quantum ESPRESSO files -> model -> Harrison starting values with lambda fixed -> fit -> spin Berry curvature and
spin Hall conductivity (in Properties from the same fit since M3f, Advanced plan)."""
import os

import numpy as np
import pytest

from conftest import ROOT, upload

DATA = os.path.join(ROOT, "examples", "skfitter", "graphene-soc")
FILES = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out", "qe_projwfc": "qe_projwfc_up"}
pytestmark = pytest.mark.skipif(not all(os.path.isfile(os.path.join(DATA, f)) for f in FILES.values()),
                                reason="no graphene_soc_qe data")
CFG = {"orbital_config": {"C": ["s", "p"]}, "magnetic_orbitals": {}, "n_bands_below": 4, "n_bands_above": 1,
       "n_neighbors": 3, "symprec": 1e-3, "fit_eta": True, "fixed_eta": 2.5, "include_soc": True,
       "non_orthogonal": True, "tb_nelect": None}


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


@pytest.mark.slow       # long (whole examples): slow.yml, not the fast checks
def test_graphene_soc_demo_on_the_web(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    project = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "graphene SOC"}).json()["id"]
    ids = {}
    for role, name in FILES.items():
        with open(os.path.join(DATA, name), "rb") as fh:
            ids[role] = upload(client, alice, project, name=name, data=fh.read()).json()["id"]
    dft = submit(client, alice, project, "skfitter.dft", {"dft": {"code": "espresso", "files": ids}, "seed": "graphene_soc"})
    assert dft["status"] == "succeeded", dft
    meta = dft["result"]["meta"]
    assert meta["soc"] and meta["nelect"] == 8
    ref = {"dft": dft["result"]["dft"], "elements": meta["elements"], "cfg": dict(CFG)}

    model = submit(client, alice, project, "skfitter.model", ref)
    assert model["status"] == "succeeded", model
    sv = client.post("/api/skfitter/startvalues", headers=alice,
                     json={"model_job_id": model["id"], "set_id": "harrison"}).json()
    assert sv["initial"]["e_orbit0_C_s"] < sv["initial"]["e_orbit0_C_p"]       # C 2s below 2p (vacuum states ignored)
    initial, bounds = dict(sv["initial"]), dict(sv["bounds"])
    initial["lambda_C_p"], bounds["lambda_C_p"] = 0.0077, [0.00769, 0.00771]
    fit = submit(client, alice, project, "skfitter.fit",
                 dict(ref, opts={"method": "ls", "n_starts": 2, "refine_max_nfev": 300, "seed": 0},
                      initial=initial, bounds=bounds, seed="graphene_soc"))
    assert fit["status"] == "succeeded", fit
    assert fit["result"]["rmse_meV"] < 200.0

    # the spin Berry curvature and the spin Hall conductivity, in Properties (M3f), from the same fit
    p = client.post("/api/properties/continue", headers=alice, json={"fit_job": fit["id"]}).json()
    model = client.get(f"/api/jobs/{p['settings']['properties']['model_job']}", headers=alice).json()
    assert model["status"] == "succeeded", model
    calcs = [{"calculator": "geometric.spin_berry", "inputs": {"dk": 0.01}},
             {"calculator": "geometric.shc", "inputs": {"mesh": [60, 60, 1], "energies": {"min": -4, "max": 1, "n": 251},
                                                        "smearing": 0.005}}]
    job = submit(client, alice, p["id"], "properties.geometric",
                 {"model_file": model["result"]["model_file"], "calculations": calcs})
    assert job["status"] == "succeeded", job
    sbc, shc = job["result"]["results"]
    assert "Kramers pairs summed" in dict(sbc["summary"])["bands"]
    assert sbc["views"][0]["type"] == "curve" and sbc["files"]
    # the spin Hall conductivity: largest where the SOC-split sigma bands meet at Gamma
    E, sigma = np.array(shc["data"]["efermi"]), np.array(shc["data"]["sigma"])
    assert abs(E[np.argmax(np.abs(sigma))] + 3.14) < 0.1
