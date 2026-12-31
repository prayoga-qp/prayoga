# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""SKFitter recipes on the server: POST /api/skfitter/recipes/check against a project's DFT run and the plan
(skfitter.toml too), a skfitter.fit job from a recipe (starting values made in the job, the checks evaluated, the
fitted model saved with its SHA-256), GET /api/skfitter/fits/{id}/recipe (the export) - and the form path and the
recipe path giving the same fit (graphene-basic, ~20 s each)."""
import os

import pytest

from test_examples import run_example, submit

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _open(client, h, example_id="graphene-basic"):
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = submit(client, h, p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]},
                                                       "seed": mem["seed"]})
    assert dft["status"] == "succeeded", dft
    return p, mem, dft


def _recipe(mem, name="Graphene-Basic", **kw):
    from prayoga_sk import recipe as R
    return R.from_setup(mem["cfg"], mem.get("opts") or {}, name=name, seed=mem["seed"],
                        start_set=mem.get("start_set"), overrides=mem.get("overrides"), **kw)


def test_check_against_the_project_and_the_plan(client, alice):
    from prayoga_sk import recipe as R
    p, mem, dft = _open(client, alice)
    rec = _recipe(mem)
    out = client.post("/api/skfitter/recipes/check", headers=alice, json={"dft_job_id": dft["id"], "recipe": rec}).json()
    assert out["ok"] and not [i for i in out["issues"] if i["level"] == "error"], out["issues"]
    assert out["setup"]["cfg"]["orbital_config"] == {"C": ["pz"]} and out["setup"]["opts"]["n_starts"] == 8
    assert out["text"].startswith("format: prayoga-skfitter-recipe") and len(out["sha256"]) == 64
    # an unknown key, by name; an element the DFT run does not have
    bad = dict(rec, model=dict(rec["model"], orbital={"C": ["s"]}))
    out = client.post("/api/skfitter/recipes/check", headers=alice, json={"dft_job_id": dft["id"], "recipe": bad}).json()
    assert not out["ok"] and any(i["where"] == "model.orbital" for i in out["issues"])
    bad = dict(rec, model=dict(rec["model"], orbitals={"C": ["pz"], "N": ["pz"]}))
    out = client.post("/api/skfitter/recipes/check", headers=alice, json={"dft_job_id": dft["id"], "recipe": bad}).json()
    assert not out["ok"] and any("orbital_config" in i["message"] for i in out["issues"])
    # the plan: 50 least-squares starts is above the Base plan's 8
    many = dict(rec, fit=dict(rec["fit"], starts=50))
    out = client.post("/api/skfitter/recipes/check", headers=alice, json={"dft_job_id": dft["id"], "recipe": many}).json()
    assert not out["ok"] and out["issues"][0]["code"] == "limit"
    # a recipe naming files (the command line) runs on this project's DFT run; the code must match
    files = dict(rec, source={"code": "vasp", "files": {"vasprun": "vasprun.xml", "kpoints": "KPOINTS"}})
    out = client.post("/api/skfitter/recipes/check", headers=alice, json={"dft_job_id": dft["id"], "recipe": files}).json()
    assert out["ok"] and out["recipe"]["source"] == {"project": True, "code": "vasp"} and out["notes"]
    qe = dict(rec, source={"code": "espresso", "files": {"xml": "qe_bands.xml"}})
    out = client.post("/api/skfitter/recipes/check", headers=alice, json={"dft_job_id": dft["id"], "recipe": qe}).json()
    assert not out["ok"] and out["issues"][0]["where"] == "source.code"
    # a skfitter.toml: [dft] not used
    toml = 'name = "g"\n[dft]\ncode = "vasp"\nvasprun = "vasprun.xml"\nkpoints = "KPOINTS"\n' \
           '[model]\norbitals = { C = ["pz"] }\nbands_below = 1\nbands_above = 1\n[fit]\nstarts = 2\n'
    out = client.post("/api/skfitter/recipes/check", headers=alice,
                      json={"dft_job_id": dft["id"], "recipe": toml, "toml": True}).json()
    assert out["ok"] and out["setup"]["opts"]["n_starts"] == 2 and any("[dft] is not used" in n for n in out["notes"])
    out = client.post("/api/skfitter/recipes/check", headers=alice,
                      json={"dft_job_id": dft["id"], "recipe": "name = [", "toml": True}).json()
    assert not out["ok"] and out["issues"][0]["code"] == "recipe.read"
    assert R.FORMAT == "prayoga-skfitter-recipe"


def test_recipe_fit_equals_the_form_fit_and_exports(client, alice):
    """graphene-basic through the form (the web's table) and through its recipe (the table made in the job): the same
    fit; the recipe's checks evaluated, the model saved with its SHA-256 (Properties continues from that file), and
    the export a recipe that checks clean and records that SHA-256."""
    from prayoga_sk import recipe as R
    form = run_example(client, alice, "graphene-basic", properties=False)
    p, mem, dft = _open(client, alice)
    valid = {"quantity": "errors_meV.near_fermi", "max": 50.0, "kind": "validation",
             "source": "what a pz model of graphene should reach near E_F"}
    rec = _recipe(mem, checks=R.checks_from_report({"errors_meV": {"rmse": 46.9}}, "reference_report.json") + [valid])
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": {}}
    fit = submit(client, alice, p["id"], "skfitter.fit", dict(ref, recipe=R.normalize(dict(rec, source={
        "project": True})), seed=mem["seed"]))
    assert fit["status"] == "succeeded", fit
    res = fit["result"]
    assert res["rmse_meV"] == pytest.approx(form["rmse_meV"], abs=1e-6)
    assert res["params"] == pytest.approx(form["params"], abs=1e-9)
    assert res["recipe"]["checks"][0]["passed"] and res["report_data"]["errors_meV"]["rmse"] == pytest.approx(46.9)
    assert len(res["model_sha256"]) == 64 and res["model_file"]
    # the export
    out = client.get(f"/api/skfitter/fits/{fit['id']}/recipe", headers=alice).json()
    rec2 = out["recipe"]
    assert rec2["model_sha256"] == res["model_sha256"] and rec2["source"] == {"project": True, "code": "vasp"}
    assert rec2["start"]["parameters"]["parameters"] == pytest.approx(res["params"])
    assert rec2["start"]["sha256"] == R.parameters_sha256(rec2["start"]["parameters"])
    assert [c["quantity"] for c in rec2["checks"]][0] == "errors_meV.rmse" and out["filename"].endswith(".yaml")
    # the recipe's validation check survives the export as it was (NiO on the stack lost its gap check, 10 Dec)
    assert dict(rec2["checks"][1]) == valid and [c["kind"] for c in rec2["checks"]].count("validation") == 1
    assert {c["quantity"] for c in rec2["checks"] if c["kind"] == "regression"} == {
        "errors_meV.rmse", "errors_meV.near_fermi_1eV", "errors_meV.symmetry_points"}
    assert not [i for i in R.check_recipe(rec2) if i.level == "error"]
    assert client.get(f"/api/skfitter/fits/{fit['id']}/recipe?fmt=json", headers=alice).json()["text"].startswith("{")
    # the project's zip: the model file is byte for byte what model_sha256 hashes, and the recipe report is there
    # (NiO on the stack, 10 Dec: the zip's model hashed e876d3bf.., the recipe said 0b532290..; no report). The
    # project has two fits (the form's and the recipe's): the newest file keeps the plain name, older ones get a prefix
    import hashlib
    import io
    import json
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{p['id']}/archive", headers=alice).content))
    model = z.read(f"results/{mem['seed']}_model.json")
    assert hashlib.sha256(model).hexdigest() == rec2["model_sha256"] == res["model_sha256"]
    report = json.loads(z.read("results/skfitter_recipe_report.json"))
    assert report["format"] == "prayoga-skfitter-recipe-report" and report["model_sha256"] == res["model_sha256"]
    assert [c["quantity"] for c in report["checks"]] == [c["quantity"] for c in rec["checks"]]
    assert report["recipe_sha256"] == res["recipe"]["sha256"] and report["data"]["errors_meV"]["rmse"] == \
        pytest.approx(46.9)
    # Properties continues from the fit's own model file: the same SHA-256
    props = client.post("/api/properties/continue", headers=alice, json={"fit_job": fit["id"]}).json()
    model_job = client.get(f"/api/jobs/{props['settings']['properties']['model_job']}", headers=alice).json()
    assert model_job["status"] == "succeeded", model_job
    assert model_job["params"]["model_file"] == res["model_file"]


def test_a_recipe_fit_refuses_a_table_and_file_sources(client, alice):
    from prayoga_sk import recipe as R
    p, mem, dft = _open(client, alice)
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": {}}
    rec = R.normalize(dict(_recipe(mem), source={"project": True}))
    r = client.post("/api/jobs", headers=alice, json={"kind": "skfitter.fit", "project_id": p["id"], "params": dict(
        ref, recipe=rec, initial={"x": 1}, bounds={})})
    assert r.status_code == 422 and "own starting values" in r.text
    r = client.post("/api/jobs", headers=alice, json={"kind": "skfitter.fit", "project_id": p["id"], "params": dict(
        ref, recipe=dict(rec, source={"code": "vasp", "files": {"vasprun": "v", "kpoints": "k"}}))})
    assert r.status_code == 422 and "project: true" in r.text
