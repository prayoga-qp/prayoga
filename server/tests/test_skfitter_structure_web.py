# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The lattice views of SKFitter on the web (/skfitter/structure, /neighbours, /parammap) and the material-size
limits of the plans, on all twelve illustrative projects:

* Base covers examples 1-11; EuMn2Bi2 (10 atoms, 13 shells, 92 states) needs Advanced - or the example's
  "Advanced resources" switch, which raises every skfitter.* limit for that project;
* the same limits stop the fit jobs (atoms / basis when the job runs, shells already when it is submitted);
* the views give what skfitter.structure (SKFitter 1.1) gives; SKFitter's own tests hold those to the fitter.
"""
import pytest

from test_examples import IDS

BASE_OK = [i for i in IDS if i != "EuMnBi"]
SIZES = {  # atoms, shells, model size (orbitals x spin) of each example's set-up
    "graphene-basic": (2, 3, 2), "graphene-soc": (2, 3, 16), "graphene-rashba": (2, 3, 16),
    "hbn-valley": (2, 3, 2), "graphene-on-hbn": (4, 3, 4),
    "platinum-soc": (1, 3, 18), "iron-magnetic": (1, 3, 18), "platinum-soc-qe": (1, 4, 18), "iron-soc-qe": (1, 4, 18), "cerium-f": (1, 2, 13), "ceria-f": (3, 3, 18),
    "mos2-TMDC-2D": (6, 5, 44), "MnTe-altermagnet": (4, 3, 36), "EuMnBi": (10, 13, 92),
}


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


def open_example(client, h, example_id):
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    return p, mem, dft


def views(client, h, dft, cfg):
    s = client.post("/api/skfitter/structure", headers=h, json={"job_id": dft["id"]})
    n = client.post("/api/skfitter/neighbours", headers=h, json={"job_id": dft["id"], "cfg": cfg})
    assert s.status_code == 200 and n.status_code == 200, (s.text, n.text)
    return s.json(), n.json()


def test_base_and_advanced_values(env):
    import prayoga_server.products.skfitter  # noqa: F401  (registers the SKFitter limits)
    from prayoga_server.entitlements import builtin_plan_values
    b, a = builtin_plan_values("base"), builtin_plan_values("advanced")
    assert (b["skfitter.max_cell_atoms"], b["skfitter.max_shells"], b["skfitter.max_basis"]) == (8, 5, 48)
    assert (a["skfitter.max_cell_atoms"], a["skfitter.max_shells"], a["skfitter.max_basis"]) == (200, 16, 1024)
    assert b["skfitter.structure_view"] and a["skfitter.structure_view"]
    assert (b["skfitter.view_max_atoms"], b["skfitter.view_max_repeat"], b["skfitter.view_max_bonds"]) == (500, 6, 1000)


@pytest.mark.parametrize("example_id", IDS)
def test_example_sizes_against_the_base_plan(env, example_id):
    """Without running anything: the size of every example's model against the Base and Advanced limits."""
    from prayoga_server.entitlements import builtin_plan_values, effective_limits
    from prayoga_server.products import skfitter as K
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tests"))
    from _examples_structure import cfg, project
    _, dft = project(example_id)
    c = cfg(example_id)
    assert (len(dft["meta"]["sites"]), c["n_neighbors"], K.model_dim(dft["meta"], c)) == SIZES[example_id]
    base = K.check_material_or_none(dft["meta"], effective_limits(builtin_plan_values("base")), c)
    adv = K.check_material_or_none(dft["meta"], effective_limits(builtin_plan_values("advanced")), c)
    assert adv is None
    assert (base is None) == (example_id in BASE_OK), base


@pytest.mark.parametrize("example_id", IDS)
def test_views_of_every_example_on_base(client, alice, example_id):
    p, mem, dft = open_example(client, alice, example_id)
    s, n = views(client, alice, dft, mem["cfg"])
    atoms, shells, dim = SIZES[example_id]
    assert s["n_sites"] == atoms and s["formula"] and s["spacegroup"]["number"]
    assert len(s["elements"]) == len(dft["result"]["meta"]["elements"])
    assert s["limits"]["skfitter.max_cell_atoms"] == 8
    setup = client.post("/api/skfitter/setup", headers=alice, json={"job_id": dft["id"], "cfg": mem["cfg"]}).json()
    if example_id in BASE_OK:
        assert s["limit"] is None and s["bonds"]
        assert max(b["shell"] for b in s["bonds"]) <= 5
        assert n["limit"] is None and n["n_shells"] == shells and len(n["sites"]) == atoms
        assert setup["size_limit"] is None
    else:
        assert s["limit"]["limit"] == "skfitter.max_cell_atoms" and s["bonds"] == []
        assert n["limit"]["limit"] == "skfitter.max_cell_atoms" and "sites" not in n
        assert setup["size_limit"]["limit"] == "skfitter.max_cell_atoms"


def test_eumn2bi2_on_base_advanced_plan_and_example_switch(client, alice, admin):
    p, mem, dft = open_example(client, alice, "EuMnBi")
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": mem["cfg"]}
    # Base: shells are refused when the job is submitted, the cell when it runs
    r = client.post("/api/jobs", headers=alice, json={"kind": "skfitter.model", "project_id": p["id"], "params": ref})
    assert r.status_code == 403 and r.json()["limit"] == "skfitter.max_shells", r.text
    small = dict(ref, cfg=dict(mem["cfg"], n_neighbors=3))
    job = submit(client, alice, p["id"], "skfitter.model", small)
    assert job["status"] == "failed" and "atoms in the unit cell" in job["error"], job
    # the example's "Advanced resources" switch: everything opens up for this project
    assert client.put("/api/admin/examples/EuMnBi", headers=admin,
                      json={"all_users": True, "user_ids": [], "advanced": True}).status_code == 200
    s, n = views(client, alice, dft, mem["cfg"])
    assert s["limit"] is None and n["limit"] is None and n["n_shells"] == 13
    assert s["limits"]["skfitter.max_cell_atoms"] == 200
    assert client.post("/api/jobs", headers=alice, json={"kind": "skfitter.model", "project_id": p["id"],
                                                         "params": small}).json()["status"] == "succeeded"
    # switch off again, Advanced plan instead
    client.put("/api/admin/examples/EuMnBi", headers=admin, json={"all_users": True, "user_ids": [], "advanced": False})
    assert views(client, alice, dft, mem["cfg"])[0]["limit"] is not None
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    assert views(client, alice, dft, mem["cfg"])[1]["limit"] is None


def test_basis_limit(client, alice, admin):
    """A model larger than the plan's Hamiltonian size is stopped (graphene with s, p, d, f + SOC: 2 x 16 x 2 = 64)."""
    p, mem, dft = open_example(client, alice, "graphene-basic")
    big = dict(mem["cfg"], orbital_config={"C": ["s", "p", "d", "f"]}, include_soc=True)
    n = client.post("/api/skfitter/neighbours", headers=alice, json={"job_id": dft["id"], "cfg": big}).json()
    assert n["limit"]["limit"] == "skfitter.max_basis" and n["limit"]["requested"] == 64
    ref = {"dft": dft["result"]["dft"], "elements": ["C"], "cfg": big}
    job = submit(client, alice, p["id"], "skfitter.model", ref)
    assert job["status"] == "failed" and "Tight-binding size" in job["error"], job


def test_structure_view_can_be_switched_off(client, alice, admin):
    p, mem, dft = open_example(client, alice, "hbn-valley")
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"set_overrides": {"skfitter.structure_view": False}})
    r = client.post("/api/skfitter/structure", headers=alice, json={"job_id": dft["id"]})
    assert r.status_code == 403 and r.json()["limit"] == "skfitter.structure_view"


def test_parameter_map_of_a_fit(client, alice):
    p, mem, dft = open_example(client, alice, "graphene-basic")
    cfg = dict(mem["cfg"], non_orthogonal=False, fit_eta=True)
    ref = {"dft": dft["result"]["dft"], "elements": ["C"], "cfg": cfg}
    fit = submit(client, alice, p["id"], "skfitter.fit", dict(ref, opts={"method": "ls", "n_starts": 1, "refine_max_nfev": 5,
                                                                         "seed": 0}, initial={}, bounds={}, seed="g"))
    assert fit["status"] == "succeeded", fit
    m = client.post("/api/skfitter/parammap", headers=alice, json={"job_id": dft["id"], "fit_job_id": fit["id"]}).json()
    params = fit["result"]["params"]
    assert m["limit"] is None and len(m["sites"]) == 2 and m["distance_decay"] is True
    c1 = m["sites"][0]
    assert c1["onsite"] == [{"orbital": "pz", "key": "e_orbit0_C_pz", "value": params["e_orbit0_C_pz"]}]
    assert c1["soc"] == [] and c1["exchange"] == []
    # SKFitter 1.1: integrals per element pair (v_C_pz-C_pz_ppp_0, eta_C_pz-C_pz_ppp), each pair with its own d0
    for b in m["bonds"]:
        d0 = (m.get("pair_d0") or {}).get(b["pair"], m["d0"])
        for it in b["integrals"]:
            v0, eta = params[f"{it['key']}_0"], params[f"eta_{it['key'][2:]}"]
            assert it["v0"] == v0 and it["eta"] == eta
            assert it["value"] == pytest.approx(v0 * (d0 / b["dist"]) ** eta, rel=1e-12)
    assert {b["shell"] for b in m["bonds"]} == {1, 2, 3}
    # another user's fit, or a job that is not a fit: not found
    other = client.post("/api/skfitter/parammap", headers=alice, json={"job_id": dft["id"], "fit_job_id": dft["id"]})
    assert other.status_code == 404
