# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Make the fitted models of the Properties illustrative projects that continue a Materials one
(examples/properties/props-<id>/<seed>_model.json[.gz]).

    python tools/properties_examples/make_models.py [materials-id ...]

Each model is the fit a user gets from the Materials illustrative project (examples/skfitter/<id>/): its DFT files,
set-up, parameter set and fixed starting values, run through the web server's own jobs (skfitter.dft, .model, .fit,
then properties.model) in a throw-away server (SQLite, local storage, jobs inline). It prints each fit's RMSE (the
numbers in the guides). Models above 200 kB are written gzipped. After a change, run
server/tests/test_properties_examples.py.

Graphene-on-hBN's model is made by its SKFitter recipe instead (the recipe chain QE -> SKFitter -> Properties), so it
is left out unless named:

    python -m prayoga_sk.recipe run examples/skfitter/graphene-on-hbn/skfitter_recipe.yaml --out <dir>

then copy <dir>/graphene_hbn_model.json to examples/properties/props-graphene-on-hbn/ and run
`tools/skfitter_examples/make_references.py recipes --only graphene-on-hbn` and
`tools/properties_examples/make_recipes.py` (both recipes record its SHA-256; tests/test_recipe_chain.py checks it).
"""
import gzip
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in ("server", "transport", "skfitter", "negf", "tb", "properties"):
    sys.path.insert(0, os.path.join(ROOT, p))
os.environ.setdefault("MPLBACKEND", "Agg")

# Properties example <- Materials example
TARGETS = {"graphene-on-hbn": "props-graphene-on-hbn", "hbn-valley": "props-hbn-valley",
           "graphene-soc": "props-graphene-soc", "iron-magnetic": "props-iron-ahc", "platinum-soc": "props-platinum-shc",
           "mos2-TMDC-2D": "props-mos2-layer", "graphene-basic": "props-graphene-basic", "ceria-f": "props-ceria-f",
           "graphene-rashba": "props-graphene-rashba", "iron-soc-qe": "props-iron-ahc-qe",
           "platinum-soc-qe": "props-platinum-shc-qe"}
CHAIN = {"graphene-on-hbn"}            # made by its SKFitter recipe (see above)


def server():
    tmp = tempfile.mkdtemp(prefix="props-models-")
    os.environ.update({
        "PRAYOGA_ENV": "dev", "PRAYOGA_AUTH_MODE": "dev", "PRAYOGA_SECRET_KEY": "make-models-secret-at-least-32-bytes-long",
        "PRAYOGA_DATABASE_URL": f"sqlite:///{tmp}/prayoga.db", "PRAYOGA_STORAGE_BACKEND": "local",
        "PRAYOGA_STORAGE_DIR": f"{tmp}/storage", "PRAYOGA_WORK_DIR": f"{tmp}/work", "PRAYOGA_PUBLIC_URL": "http://x",
        "PRAYOGA_BOOTSTRAP_ADMINS": '["admin@example.org"]', "PRAYOGA_REQUIRE_APPROVAL": "false",
        "PRAYOGA_PARAM_SETS_DIR": f"{tmp}/param-sets"})
    from fastapi.testclient import TestClient
    from prayoga_server.api import jobs as jobs_api
    from prayoga_server.jobs import execute_job
    from prayoga_server.main import create_app
    jobs_api.set_dispatcher(lambda job: execute_job(job.id))
    client = TestClient(create_app())
    client.__enter__()
    def login(email):
        r = client.post("/api/auth/dev-login", json={"email": email, "name": email.split("@")[0]})
        return {"Authorization": f"Bearer {r.json()['access_token']}"}
    h, admin = login("maker@example.org"), login("admin@example.org")
    uid = client.get("/api/me", headers=h).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return client, h


def make(client, h, example_id):
    def job(project, kind, params):
        j = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()
        assert j.get("status") == "succeeded", (kind, j)
        return j
    p = client.post(f"/api/examples/{example_id}/open", headers=h).json()
    mem = p["settings"]["skfitter"]
    dft = job(p["id"], "skfitter.dft", {"dft": {"code": mem["code"], "files": mem["files"]}, "seed": mem["seed"]})
    ref = {"dft": dft["result"]["dft"], "elements": dft["result"]["meta"]["elements"], "cfg": mem["cfg"]}
    model = job(p["id"], "skfitter.model", ref)
    initial, bounds = dict(model["result"]["initial"]), {k: list(v) for k, v in model["result"]["bounds"].items()}
    if mem.get("start_set", "default") != "default":
        sv = client.post("/api/skfitter/startvalues", headers=h,
                         json={"model_job_id": model["id"], "set_id": mem["start_set"]}).json()
        initial, bounds = dict(sv["initial"]), {k: list(v) for k, v in sv["bounds"].items()}
    for k, (v, lo, hi) in (mem.get("overrides") or {}).items():
        initial[k], bounds[k] = v, [lo, hi]
    fit = job(p["id"], "skfitter.fit", dict(ref, opts=mem.get("opts") or {}, initial=initial, bounds=bounds,
                                           seed=mem["seed"]))
    q = client.post("/api/properties/continue", headers=h, json={"fit_job": fit["id"]}).json()
    m = client.get(f"/api/jobs/{q['settings']['properties']['model_job']}", headers=h).json()
    assert m["status"] == "succeeded", m
    data = client.get(f"/api/files/{m['result']['model_file']}/download", headers=h).content
    model_json = json.loads(data)
    src = model_json.get("source")
    if isinstance(src, dict):     # keep the DFT k-path (it names K and K'); drop the throw-away server's ids
        for k in ("skfitter_project", "param_file"):
            src.pop(k, None)
        src.update(illustrative_project=example_id, rmse_meV=round(fit["result"]["rmse_meV"], 1))
    return mem["seed"], model_json, fit["result"]["rmse_meV"]


def main(ids):
    client, h = server()
    for ex in ids:
        seed, model, rmse = make(client, h, ex)
        out_dir = os.path.join(ROOT, "examples", "properties", TARGETS[ex])
        os.makedirs(out_dir, exist_ok=True)
        raw = json.dumps(model, indent=1).encode()
        name = f"{seed}_model.json"
        for old in (name, name + ".gz"):
            if os.path.exists(os.path.join(out_dir, old)):
                os.remove(os.path.join(out_dir, old))
        if len(raw) > 200_000:
            with gzip.GzipFile(os.path.join(out_dir, name + ".gz"), "wb", mtime=0) as fh:
                fh.write(raw)
            name += ".gz"
        else:
            with open(os.path.join(out_dir, name), "wb") as fh:
                fh.write(raw)
        print(f"{ex:18s} -> {TARGETS[ex]}/{name}  RMSE {rmse:.1f} meV  ({len(raw) / 1e3:.0f} kB)", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or [k for k in TARGETS if k not in CHAIN])
