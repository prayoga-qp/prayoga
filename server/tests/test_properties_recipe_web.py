# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Properties recipes on the web: check, run (one job per run of same-family calculations, the next queued when the
one before has succeeded), the runs grouped by recipe with one status and the checks, and the export."""
import json

import pytest

from conftest import upload

AHC = {"mesh": [12, 12, 1], "energies": {"min": -0.5, "max": 0.5, "n": 11}}


@pytest.fixture
def project(client, alice):
    return client.post("/api/projects", headers=alice, json={"product": "properties", "name": "Haldane"}).json()["id"]


@pytest.fixture
def advanced(client, alice, admin):
    uid = client.get("/api/me", headers=alice).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    return alice


@pytest.fixture
def haldane(client, alice, project):
    from prayoga_tb import textbook
    m = textbook.haldane(t2=0.1, M=0.0)
    return upload(client, alice, project, name="haldane_model.json", data=json.dumps(m.to_dict()).encode()).json()["id"]


def recipe(*calcs, **source):
    return {"format": "prayoga-properties-recipe", "version": 1, "name": "Haldane recipe",
            "source": source or {"project": "current"}, "calculations": list(calcs)}


BANDS = {"calculator": "electronic.bands", "inputs": {"dk": 0.05}}
DOS = {"calculator": "electronic.dos", "inputs": {"mesh": [12, 12, 1]}}
EDGES = {"calculator": "electronic.edges", "inputs": {"mesh": 12}}


def ahc(check=None):
    return {"calculator": "geometric.ahc", "inputs": dict(AHC), **({"check": check} if check else {})}


def test_check(client, advanced, project, haldane):
    r = client.post("/api/properties/recipe/check", headers=advanced,
                    json={"project_id": project, "model_file": haldane,
                          "recipe": recipe(BANDS, DOS, ahc(), EDGES, model="haldane_model.json",
                                           model_sha256="0" * 64)}).json()
    assert r["ok"] and [p["family"] for p in r["parts"]] == ["electronic", "geometric", "electronic"]
    assert r["parts"][0]["calculations"] == [0, 1] and r["model_name"] == "haldane_model.json"
    assert len(r["model_sha256"]) == 64 and r["recipe"]["calculations"][2]["engine"] == "native"
    assert any("another computer" in w for w in r["warnings"])
    assert any(i["code"] == "source.model_changed" for i in r["issues"])
    bad = client.post("/api/properties/recipe/check", headers=advanced,
                      json={"project_id": project, "model_file": haldane,
                            "recipe": "format: prayoga-properties-recipe\nversion: 1\nsource: {project: current}\n"
                                      "calculations: [{calculator: geometric.nothing}]\n"}).json()
    assert not bad["ok"] and bad["issues"][0]["code"] == "calculation.unknown"


def test_plan_refusal_and_modifiers(client, alice, project, haldane):
    r = client.post("/api/properties/recipe/check", headers=alice,
                    json={"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc())}).json()
    assert not r["ok"] and r["calculations"][1]["limit"] == "properties.geometric.enabled"       # base plan
    run = client.post("/api/properties/recipe/run", headers=alice,
                      json={"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc())})
    assert run.status_code == 422 and "cannot run" in run.json()["detail"]
    mod = client.post("/api/properties/recipe/check", headers=alice,
                      json={"project_id": project, "model_file": haldane,
                            "recipe": recipe(BANDS, project="current",
                                             modifiers=[{"kind": "onsite_shift", "shift": 0.1, "sites": [0]}])})
    assert mod.status_code == 422 and "Modify model" in mod.json()["detail"]


def test_run_groups_checks_and_export(client, advanced, project, haldane):
    check = {"quantity": "sigma", "at": {"efermi": 0}, "value": 0.0, "abs": 1e30, "kind": "regression",
             "source": "this test"}
    body = {"project_id": project, "model_file": haldane,
            "recipe": recipe(BANDS, DOS, ahc(check), dict(EDGES, note="gap edges"))}
    r = client.post("/api/properties/recipe/run", headers=advanced, json=body)
    assert r.status_code == 201, r.text
    rid = r.json()["recipe_id"]
    assert r.json()["parts"] == 3
    runs = client.get(f"/api/properties/recipe/runs?project_id={project}", headers=advanced).json()
    assert len(runs) == 1 and runs[0]["recipe_id"] == rid and runs[0]["status"] == "succeeded"
    assert [j["kind"] for j in runs[0]["jobs"]] == ["properties.electronic", "properties.geometric",
                                                    "properties.electronic"]
    assert runs[0]["checks"] == {"passed": 1, "failed": 0, "not_run": 0}
    job = client.get(f"/api/jobs/{runs[0]['jobs'][1]['id']}", headers=advanced).json()
    res = job["result"]["results"][0]
    assert res["recipe"]["index"] == 2 and res["recipe"]["id"] == rid and res["checks"][0]["passed"]
    assert job["params"]["recipe"]["part"] == 2 and job["params"]["recipe"]["parts"] == 3
    exp = client.get(f"/api/properties/recipe/export?project_id={project}&recipe_id={rid}&fmt=json", headers=advanced)
    assert exp.status_code == 200
    back = json.loads(exp.text)
    chk = client.post("/api/properties/recipe/check", headers=advanced, json=body).json()
    assert back["calculations"] == chk["recipe"]["calculations"]
    assert back["name"] == "Haldane recipe" and back["source"] == {"project": "current",
                                                                    "model_sha256": chk["model_sha256"]}
    assert client.get(f"/api/properties/recipe/export?project_id={project}", headers=advanced).status_code == 200


def test_a_part_that_cannot_be_queued_stops_the_recipe(client, advanced, project, haldane, monkeypatch):
    from prayoga_server.api import jobs as J
    real = J.queue_job
    calls = []

    def refuse_second(db, user, kind, project_, params):
        calls.append(kind.key)
        if len(calls) > 1:
            raise ValueError("Jobs today: at most 1")
        return real(db, user, kind, project_, params)
    monkeypatch.setattr(J, "queue_job", refuse_second)
    r = client.post("/api/properties/recipe/run", headers=advanced,
                    json={"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc())})
    assert r.status_code == 201
    run = client.get(f"/api/properties/recipe/runs?project_id={project}", headers=advanced).json()[0]
    assert run["status"] == "stopped" and "Part 2 of the recipe was not queued: Jobs today" in run["stopped"]
    assert len(run["jobs"]) == 1


def test_job_params_are_checked(client, advanced, project, haldane):
    meta = {"id": "abc", "sha256": "f" * 64, "count": 1, "part": 1, "parts": 2, "remaining": []}
    r = client.post("/api/jobs", headers=advanced, json={"kind": "properties.electronic", "project_id": project,
                                                          "params": {"model_file": haldane, "calculations": [BANDS],
                                                                     "recipe": meta}})
    assert r.status_code == 422 and "remaining" in r.json()["detail"]
    r = client.post("/api/jobs", headers=advanced, json={"kind": "properties.electronic", "project_id": project,
                                                          "params": {"model_file": haldane, "calculations": [
                                                              dict(BANDS, check={"quantity": "x", "value": 1})]}})
    assert r.status_code == 422 and "rel and abs" in r.json()["detail"]


def test_a_stalled_chain_is_stopped_and_resumes(client, advanced, project, haldane, monkeypatch):
    from prayoga_server.api import properties as API
    from prayoga_server.products import properties as PR
    monkeypatch.setattr(PR, "after_calculations", lambda *a: None)          # as if the worker restarted between parts
    r = client.post("/api/properties/recipe/run", headers=advanced,
                    json={"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc())})
    rid = r.json()["recipe_id"]
    runs = lambda: client.get(f"/api/properties/recipe/runs?project_id={project}", headers=advanced).json()[0]  # noqa
    assert runs()["status"] == "running"                     # within the grace time the next part may still come
    monkeypatch.setattr(API, "STALL_GRACE_S", 0)
    run = runs()
    assert run["status"] == "stopped" and "Part 2 was never queued" in run["stopped"]
    assert run["resumable"] and run["resume_from"] == 2 and len(run["jobs"]) == 1
    monkeypatch.undo()                                          # the worker is back (the grace time stays 0)
    monkeypatch.setattr(API, "STALL_GRACE_S", 0)
    res = client.post("/api/properties/recipe/resume", headers=advanced, json={"project_id": project, "recipe_id": rid})
    assert res.status_code == 201 and res.json()["part"] == 2
    run = runs()
    assert run["status"] == "succeeded" and run["stopped"] is None and len(run["jobs"]) == 2 and not run["resumable"]
    again = client.post("/api/properties/recipe/resume", headers=advanced, json={"project_id": project, "recipe_id": rid})
    assert again.status_code == 409
    exp = client.get(f"/api/properties/recipe/export?project_id={project}&recipe_id={rid}&fmt=json", headers=advanced)
    assert [c["calculator"] for c in json.loads(exp.text)["calculations"]] == ["electronic.bands", "geometric.ahc"]


def test_a_refused_part_resumes(client, advanced, project, haldane, monkeypatch):
    from prayoga_server.api import jobs as J
    real = J.queue_job
    calls = []

    def refuse_second(db, user, kind, project_, params):
        calls.append(kind.key)
        if len(calls) == 2:
            raise ValueError("Jobs today: at most 1")
        return real(db, user, kind, project_, params)
    monkeypatch.setattr(J, "queue_job", refuse_second)
    rid = client.post("/api/properties/recipe/run", headers=advanced,
                      json={"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc(), DOS)}
                      ).json()["recipe_id"]
    run = client.get(f"/api/properties/recipe/runs?project_id={project}", headers=advanced).json()[0]
    assert run["status"] == "stopped" and run["resume_from"] == 2
    res = client.post("/api/properties/recipe/resume", headers=advanced, json={"project_id": project, "recipe_id": rid})
    assert res.status_code == 201
    run = client.get(f"/api/properties/recipe/runs?project_id={project}", headers=advanced).json()[0]
    assert run["status"] == "succeeded" and [j["kind"] for j in run["jobs"]] == [
        "properties.electronic", "properties.geometric", "properties.electronic"]


def test_a_failed_check_keeps_the_results_and_the_run_goes_on(client, advanced, project, haldane):
    """A check that fails (e.g. a regression value from another mesh) is a result to review, not an error: the job
    succeeds, its result (with the failed check) and the zip are saved, the next part runs, and the run counts it."""
    check = {"quantity": "sigma", "at": {"efermi": 0}, "value": 1e9, "abs": 1.0, "kind": "regression",
             "source": "a value the run will not reproduce"}
    body = {"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc(check), EDGES)}
    r = client.post("/api/properties/recipe/run", headers=advanced, json=body)
    assert r.status_code == 201, r.text
    runs = client.get(f"/api/properties/recipe/runs?project_id={project}", headers=advanced).json()
    assert runs[0]["status"] == "succeeded" and runs[0]["checks"] == {"passed": 0, "failed": 1, "not_run": 0}
    assert [j["status"] for j in runs[0]["jobs"]] == ["succeeded"] * 3                  # the part after it ran too
    job = client.get(f"/api/jobs/{runs[0]['jobs'][1]['id']}", headers=advanced).json()
    res = job["result"]["results"][0]
    assert res["checks"][0]["passed"] is False and res["checks"][0]["got"] is not None
    assert "expected 1e+09" in res["checks"][0]["message"]
    assert job["result"]["files"]["zip"] and any(k.endswith(".json") for k in res["files"])


# == running chosen calculations: skipped by choice, the same recipe completed in two sessions ========================
CHECK = {"quantity": "sigma", "at": {"efermi": 0}, "value": 0.0, "abs": 1e30, "kind": "regression", "source": "test"}


def test_selected_calculations_run_and_the_others_are_skipped_by_choice(client, advanced, project, haldane):
    body = {"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc(CHECK), DOS)}
    r = client.post("/api/properties/recipe/run", headers=advanced, json={**body, "only": [1, "electronic.dos"]})
    assert r.status_code == 201, r.text
    assert r.json()["selected"] == [0, 2] and r.json()["parts"] == 1           # bands and dos: one electronic job
    assert r.json()["skipped"] == [{"index": 1, "calculator": "geometric.ahc", "checks": 1,
                                    "reason": "skipped by choice"}]
    run = client.get(f"/api/properties/recipe/runs?project_id={project}", headers=advanced).json()[0]
    assert run["status"] == "succeeded" and run["selected"] == [0, 2] and run["skipped"][0]["index"] == 1
    assert run["checks"] == {"passed": 0, "failed": 0, "not_run": 1}
    assert run["recipe"] == {"count": 3, "done": [0, 2], "remaining": [1], "complete": False}
    job = client.get(f"/api/jobs/{run['jobs'][0]['id']}", headers=advanced).json()
    assert [c["index"] for c in job["params"]["calculations"]] == [0, 2]
    for bad in ([4], ["boltzmann.transport"]):
        r = client.post("/api/properties/recipe/run", headers=advanced, json={**body, "only": bad})
        assert r.status_code == 422 and "cannot run" in r.json()["detail"]
    chk = client.post("/api/properties/recipe/check", headers=advanced, json=body).json()
    assert chk["done"] == [0, 2] and chk["default_selection"] == [1] and chk["can_run"]
    assert chk["progress"]["remaining"] == [1] and chk["progress"]["checks"]["not_run"] == 1


def test_a_calculation_that_cannot_run_here_is_left_out_and_runs_later(client, alice, admin, project, haldane):
    """Session 1 (a plan without geometric properties, like Boltzmann without the QE worker): the check offers what
    can run; the run of that is not blocked by the rest. Session 2: the same recipe file, the rest - complete."""
    body = {"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, ahc(CHECK))}
    chk = client.post("/api/properties/recipe/check", headers=alice, json=body).json()
    assert not chk["ok"] and chk["can_run"] and chk["runnable"] == [0] and chk["default_selection"] == [0]
    assert chk["progress"] is None
    assert client.post("/api/properties/recipe/run", headers=alice, json=body).status_code == 422     # all: refused
    r = client.post("/api/properties/recipe/run", headers=alice, json={**body, "only": [1]})
    assert r.status_code == 201, r.text
    sk = r.json()["skipped"][0]
    assert sk["index"] == 1 and sk["reason"].startswith("skipped by choice (cannot run here:")
    r = client.post("/api/properties/recipe/run", headers=alice, json={**body, "only": [2]})
    assert r.status_code == 422 and "2. geometric.ahc" in r.json()["detail"]
    sha = chk["sha256"]
    rec = client.get(f"/api/properties/recipe/recipes?project_id={project}", headers=alice).json()
    assert len(rec) == 1 and rec[0]["sha256"] == sha and not rec[0]["complete"] and rec[0]["remaining"] == [1]
    uid = client.get("/api/me", headers=alice).json()["id"]                       # later: it can run now
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})
    chk = client.post("/api/properties/recipe/check", headers=alice, json=body).json()
    assert chk["ok"] and chk["done"] == [0] and chk["default_selection"] == [1]
    r = client.post("/api/properties/recipe/run", headers=alice, json={**body, "only": [i + 1 for i in chk["default_selection"]]})
    assert r.status_code == 201, r.text
    rec = client.get(f"/api/properties/recipe/recipes?project_id={project}", headers=alice).json()
    assert len(rec) == 1 and rec[0]["complete"] and rec[0]["done"] == [0, 1] and len(rec[0]["runs"]) == 2
    assert rec[0]["checks"] == {"passed": 1, "failed": 0, "not_run": 0}
    runs = client.get(f"/api/properties/recipe/runs?project_id={project}", headers=alice).json()
    assert [x["recipe"]["complete"] for x in runs] == [True, True] and runs[1]["checks"]["not_run"] == 1
    other = client.post("/api/properties/recipe/run", headers=alice,                # another recipe: its own entry
                        json={**body, "recipe": recipe(BANDS, DOS)})
    assert other.status_code == 201
    rec = client.get(f"/api/properties/recipe/recipes?project_id={project}", headers=alice).json()
    assert len(rec) == 2 and sum(x["complete"] for x in rec) == 2


def test_selection_meta_is_checked(client, advanced, project, haldane):
    meta = {"id": "abc", "sha256": "f" * 64, "count": 2, "part": 1, "parts": 1, "remaining": [],
            "selected": [0], "skipped": [{"index": 0, "calculator": "geometric.ahc", "reason": "x", "checks": 0}]}
    r = client.post("/api/jobs", headers=advanced, json={"kind": "properties.electronic", "project_id": project,
                                                          "params": {"model_file": haldane, "calculations": [BANDS],
                                                                     "recipe": meta}})
    assert r.status_code == 422 and "both selected and skipped" in r.json()["detail"]
    meta.update(selected=[5], skipped=[])
    r = client.post("/api/jobs", headers=advanced, json={"kind": "properties.electronic", "project_id": project,
                                                          "params": {"model_file": haldane, "calculations": [BANDS],
                                                                     "recipe": meta}})
    assert r.status_code == 422 and "recipe.selected" in r.json()["detail"]


def test_postw90_on_the_qe_worker_is_usable_in_the_check(client, advanced, project, haldane, monkeypatch):
    """postw90.x is not in the API process: the recipe check asks the server (QE worker deployed), not this PATH."""
    from prayoga_server.config import get_settings
    calc = {"calculator": "boltzmann.transport", "engine": "postw90", "inputs": {}}
    body = {"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, calc)}
    monkeypatch.setattr(get_settings(), "qe_available", True)
    chk = client.post("/api/properties/recipe/check", headers=advanced, json=body).json()
    assert not any("not installed here" in i["message"] for i in chk["issues"]), chk["issues"]
    assert not any(i["code"] == "calculation.engine_unavailable" for i in chk["issues"])
    monkeypatch.setattr(get_settings(), "qe_available", False)                    # no QE worker: refused, with why
    chk = client.post("/api/properties/recipe/check", headers=advanced, json=body).json()
    assert "Quantum ESPRESSO worker" in (chk["calculations"][1]["refused"] or "")
    assert chk["runnable"] == [0] and chk["default_selection"] == [0]


def test_postw90_on_an_imported_wannier_run_is_usable_in_the_check(client, advanced, project, haldane, monkeypatch):
    """The same for a recipe on an imported Wannier run (wannier.import, not made by this server's QE worker): its
    postw90 calculations run on the QE worker too, so the check accepts them when a QE worker is deployed."""
    import uuid
    from prayoga_server import db as D
    from prayoga_server.config import get_settings
    from prayoga_server.models import Job, User
    zip_fid = upload(client, advanced, project, name="o0_postw90_files.zip", data=b"PK" + b"0" * 100).json()["id"]
    with D.session_factory()() as s:
        u = s.query(User).filter(User.email == "alice@example.org").one()
        jid = uuid.uuid4().hex
        s.add(Job(id=jid, owner_id=u.id, project_id=project, kind="wannier.import", product="wannier",
                  status="succeeded", params={},
                  result={"seed": "o0", "spin": "spinor", "efermi_eV": 0.0, "model_file": haldane,
                          "postw90": {"file": zip_fid, "total_bytes": 102,
                                      "files": {"o0.chk": 1, "o0.eig": 1, "o0.mmn": 1}}}))
        s.commit()
    monkeypatch.setattr(get_settings(), "qe_available", True)
    calc = {"calculator": "boltzmann.transport", "engine": "postw90", "inputs": {}}
    body = {"project_id": project, "model_file": haldane, "recipe": recipe(BANDS, calc, wannier_run=jid)}
    chk = client.post("/api/properties/recipe/check", headers=advanced, json=body).json()
    assert chk["model_file"] == haldane, chk
    assert not any("not installed here" in i["message"] for i in chk["issues"]), chk["issues"]
    assert not chk["calculations"][1].get("refused"), chk["calculations"][1]
    assert chk["runnable"] == [0, 1] and chk["can_run"]
