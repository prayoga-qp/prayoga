# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Phase A of the SKFitter 1.1 swap: fits, project tables and illustrative projects made with PRAYOGA's old in-repo
engine (integral names shared by all element pairs, e.g. ``v_pz.pz.p_0``, ``v_dds_0``) are converted to SKFitter's
element-pair names (``v_C_pz-C_pz_ppp_0``) when they are used (``SKFitter.convert_legacy_params``)."""
import json
import os

import pytest

from conftest import upload

HERE = os.path.dirname(os.path.abspath(__file__))
LEGACY = os.path.join(HERE, "data", "legacy")
LEGACY_OVERRIDES = os.path.join(HERE, "fixtures", "legacy_overrides")     # the two examples before E6


def legacy_overrides(example_id):
    with open(os.path.join(LEGACY_OVERRIDES, f"{example_id}_overrides.json"), encoding="utf-8") as fh:
        return json.load(fh)["overrides"]


def submit(client, h, project, kind, params):
    return client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()


def open_example(client, h, example_id):
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    return p, mem, dft


def _old(name):
    with open(os.path.join(LEGACY, name), encoding="utf-8") as fh:
        return json.load(fh)


def _upload_fit(client, h, project, name):
    with open(os.path.join(LEGACY, name), "rb") as fh:
        f = upload(client, h, project, name, fh.read())
    assert f.status_code == 200, f.text
    return f.json()["id"]


def test_legacy_names_are_recognised():
    from prayoga_server.products.skfitter import has_legacy
    assert has_legacy(_old("graphene_old_fit.json")["parameters"])
    assert has_legacy({"v_dds_0": 1.0, "lambda_Pt_d": 0.5})
    assert not has_legacy({"e_orbit0_C_pz": 0.0, "v_C_pz-C_pz_ppp_0": -2.7, "eta_C_pz-C_pz_ppp": 2.5})
    assert not has_legacy({}) and not has_legacy(None)


@pytest.mark.parametrize("example_id,fit_file", [("graphene-basic", "graphene_old_fit.json"),
                                                 ("platinum-soc-qe", "pt_old_fit.json")])
def test_old_fit_loads_with_the_same_bands(client, alice, example_id, fit_file):
    """"Use saved parameters (no refit)" on a fit of the old engine: the parameters are converted and the model gives
    the old fit's bands (same RMSE)."""
    p, mem, dft = open_example(client, alice, example_id)
    old = _old(fit_file)
    fid = _upload_fit(client, alice, p["id"], fit_file)
    ref = {"dft": dft["result"]["dft"], "elements": list(mem["cfg"]["orbital_config"]), "cfg": mem["cfg"]}
    load = submit(client, alice, p["id"], "skfitter.load", dict(ref, param_file=fid, seed=fit_file[:-9]))
    assert load["status"] == "succeeded", (load.get("error"), load.get("log", "")[-2000:])
    res = load["result"]
    assert res["engine"]["name"] == "skfitter" and res["engine"]["version"].startswith("1.1")
    assert res["rmse_meV"] == pytest.approx(old["metrics"]["rmse_meV"], rel=1e-6)
    from prayoga_server.products.skfitter import has_legacy
    assert not has_legacy(res["params"])


def test_saved_fit_as_starting_values(client, alice):
    """"Starting values from a saved fit": converted on the built model when the web names it; without the model
    the reply says that the integrals still carry old names."""
    p, mem, dft = open_example(client, alice, "graphene-basic")
    old = _old("graphene_old_fit.json")
    fid = _upload_fit(client, alice, p["id"], "graphene_old_fit.json")
    bare = client.post("/api/skfitter/paramfile", headers=alice, json={"file_id": fid}).json()
    assert bare["ok"] and bare["legacy"] and "old Slater-Koster engine" in bare["note"]
    ref = {"dft": dft["result"]["dft"], "elements": ["C"], "cfg": mem["cfg"]}
    model = submit(client, alice, p["id"], "skfitter.model", ref)
    assert model["status"] == "succeeded", model
    keys = model["result"]["param_keys"]
    conv = client.post("/api/skfitter/paramfile", headers=alice, json={"file_id": fid, "model_job_id": model["id"]}).json()
    assert conv["ok"] and conv.get("converted") and not conv["legacy"], conv
    assert set(keys) <= set(conv["params"])
    assert conv["params"]["e_orbit0_C_pz"] == pytest.approx(old["parameters"]["e_orbit0_C_pz"])
    # graphene has one element pair, one shell family: the integral is the old one under its new name
    assert conv["params"]["v_C_pz-C_pz_ppp_0"] == pytest.approx(old["parameters"]["v_pz.pz.p_0"])
    # starting a fit from them reproduces the old fit's bands before any step
    fit = submit(client, alice, p["id"], "skfitter.fit", dict(ref, opts={"method": "ls", "n_starts": 1, "refine_max_nfev": 1,
                                                                         "seed": 0},
                                                          initial={k: conv["params"][k] for k in keys},
                                                          bounds={k: model["result"]["bounds"][k] for k in keys}, seed="g"))
    assert fit["status"] == "succeeded", fit
    assert fit["result"]["rmse_meV"] <= old["metrics"]["rmse_meV"] * (1 + 1e-6)


def test_project_table_with_old_names_is_converted_by_the_fit(client, alice):
    """A project saved before the swap keeps its parameter table (old names) and sends it with "Run fit": the fit
    job converts it on the model."""
    p, mem, dft = open_example(client, alice, "graphene-basic")
    old = _old("graphene_old_fit.json")["parameters"]
    initial = dict(old)
    bounds = {k: [v - 5.0, v + 5.0] for k, v in old.items()}
    ref = {"dft": dft["result"]["dft"], "elements": ["C"], "cfg": mem["cfg"]}
    fit = submit(client, alice, p["id"], "skfitter.fit", dict(ref, opts={"method": "ls", "n_starts": 1, "refine_max_nfev": 1,
                                                                         "seed": 0},
                                                          initial=initial, bounds=bounds, seed="g"))
    assert fit["status"] == "succeeded", fit
    assert "converted the parameter table from the old engine's names" in fit["log"]
    from prayoga_server.products.skfitter import has_legacy
    params = fit["result"]["params"]
    assert not has_legacy(params) and "v_C_pz-C_pz_ppp_0" in params
    rows = {r["key"]: r for r in fit["result"]["rows"]}
    assert rows["v_C_pz-C_pz_ppp_0"]["initial"] == pytest.approx(old["v_pz.pz.p_0"])


@pytest.mark.parametrize("example_id", ["platinum-soc-qe", "iron-soc-qe"])
def test_example_overrides_are_converted_when_loaded(client, alice, monkeypatch, example_id):
    """An illustrative project written with the old names (v_dds_0 ...; the examples carry the new names since E6,
    the old ones are kept in fixtures/legacy_overrides): its fixed values arrive on the names of the model its set-up
    builds, every one of them is a parameter of that model, and they are the values E6 wrote into the example."""
    from prayoga_server import examples as EX
    from prayoga_server.products.skfitter import has_legacy
    ex = EX.get_example(example_id)
    new = dict(ex["overrides"])
    assert not has_legacy(new)                               # the example itself: new names (E6)
    old = legacy_overrides(example_id)
    assert has_legacy(old)
    monkeypatch.setitem(ex, "overrides", old)
    p, mem, dft = open_example(client, alice, example_id)
    ov = mem["overrides"]
    assert not has_legacy(ov)
    ref = {"dft": dft["result"]["dft"], "elements": list(mem["cfg"]["orbital_config"]), "cfg": mem["cfg"]}
    model = submit(client, alice, p["id"], "skfitter.model", ref)
    assert model["status"] == "succeeded", model
    keys = set(model["result"]["param_keys"])
    assert set(ov) <= keys, sorted(set(ov) - keys)
    for k, v in old.items():                                 # on-site, λ and Δ keep their names and values
        if not k.startswith(("v_", "s_", "eta_")):
            assert ov[k] == pytest.approx(v)
    assert len([k for k in ov if k.startswith("v_")]) == len([k for k in old if k.startswith("v_")])
    for k, (v, lo, hi) in ov.items():
        assert lo <= v <= hi
    assert set(ov) == set(new) and all(ov[k] == pytest.approx(new[k]) for k in new)


def test_example_opened_before_the_swap_is_converted(client, alice):
    """An own copy of an illustrative project made before the swap: opening it again puts the fixed values on the
    new names and drops the old table (it is built again)."""
    from prayoga_server import db as D
    from prayoga_server.models import Project
    p, mem, dft = open_example(client, alice, "platinum-soc-qe")
    s = D.session_factory()()
    try:
        pr = s.get(Project, p["id"])
        st = dict(pr.settings)
        sk = dict(st["skfitter"], overrides=legacy_overrides("platinum-soc-qe"),
                  table=[{"key": "v_dds_0"}], table_sig="x", model_job="old")
        st["skfitter"] = sk
        pr.settings = st
        s.commit()
    finally:
        s.close()
    again = client.post("/api/examples/platinum-soc-qe/open", headers=alice).json()
    assert again["id"] == p["id"]
    m2 = again["settings"]["skfitter"]
    from prayoga_server.products.skfitter import has_legacy
    assert not has_legacy(m2["overrides"]) and "table" not in m2 and "model_job" not in m2
