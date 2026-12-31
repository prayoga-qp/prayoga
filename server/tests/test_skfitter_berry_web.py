# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The hBN valley Berry-curvature demo (tools/qe_2d, examples/skfitter/hbn-valley) through the web jobs: a pz model fitted to
the DFT states of its own orbitals only (cfg model_states_only), then the Berry curvature along Γ-K-M-K'-Γ (in Properties,
from the same fit, since M3f)."""
import os

import numpy as np
import pytest

from conftest import ROOT, upload

DATA = os.path.join(ROOT, "examples", "skfitter", "hbn-valley")
FILES = {"qe_xml": "qe_bands.xml", "qe_bands_in": "qe_bands.in", "qe_scf": "qe_scf.out", "qe_projwfc": "qe_projwfc_up"}
pytestmark = pytest.mark.skipif(not all(os.path.isfile(os.path.join(DATA, f)) for f in FILES.values()),
                                reason="no hbn_qe data")
CFG = {"orbital_config": {"B": ["pz"], "N": ["pz"]}, "magnetic_orbitals": {}, "n_bands_below": 1, "n_bands_above": 1,
       "n_neighbors": 3, "symprec": 1e-3, "fit_eta": True, "fixed_eta": 2.5, "include_soc": False,
       "non_orthogonal": True, "model_states_only": True, "tb_nelect": None}


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


def test_hbn_valleys_on_the_web(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    project = client.post("/api/projects", headers=alice, json={"product": "skfitter", "name": "hBN"}).json()["id"]
    ids = {}
    for role, name in FILES.items():
        with open(os.path.join(DATA, name), "rb") as fh:
            ids[role] = upload(client, alice, project, name=name, data=fh.read()).json()["id"]
    dft = submit(client, alice, project, "skfitter.dft", {"dft": {"code": "espresso", "files": ids}, "seed": "hbn"})
    assert dft["status"] == "succeeded", dft
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": dict(CFG)}
    model = submit(client, alice, project, "skfitter.model", ref)
    assert model["status"] == "succeeded", model
    sv = client.post("/api/skfitter/startvalues", headers=alice,
                     json={"model_job_id": model["id"], "set_id": "harrison"}).json()
    fit = submit(client, alice, project, "skfitter.fit",
                 dict(ref, opts={"method": "ls", "n_starts": 4, "refine_max_nfev": 400, "seed": 0},
                      initial=sv["initial"], bounds=sv["bounds"], seed="hbn"))
    assert fit["status"] == "succeeded", fit
    res = fit["result"]
    assert res["cfg"]["model_states_only"] is True
    assert res["rmse_meV"] < 120.0
    # pi* is not among the computed bands near Gamma: those entries are left out (null), not fitted to other states
    assert any(v is None for band in res["e_dft"] for v in band)

    # the Berry curvature, in Properties (M3f): a Properties project of this fit
    fit_job = fit["id"]
    p = client.post("/api/properties/continue", headers=alice, json={"fit_job": fit_job}).json()
    model = client.get(f"/api/jobs/{p['settings']['properties']['model_job']}", headers=alice).json()
    assert model["status"] == "succeeded", model
    job = submit(client, alice, p["id"], "properties.geometric", {"model_file": model["result"]["model_file"],
                 "calculations": [{"calculator": "geometric.berry_curvature", "inputs": {"dk": 0.005}}]})
    assert job["status"] == "succeeded", job
    r = job["result"]["results"][0]
    assert dict(r["summary"])["occupied bands"] == "0"
    om = np.array(r["data"]["total_occupied"], float)
    assert om.min() < -1.0 and om.max() > 1.0                   # opposite signs at K and K'
