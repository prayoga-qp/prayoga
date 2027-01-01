# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Collaboration C1d: no route lets anyone at another user's projects, files or jobs, and the roles act as access.ACTIONS
says through the API.

1. Every API route is classified here (public, self, admin, token, object); a new route fails the first test until
   it is classified - and an "object" route is then walked by the second.
2. The route walk: Alice has an SKFitter project (DFT data read), a Properties project (a model, a finished
   calculation) and a DFT project (the illustrative hBN run). Bob, who is no member, calls every "object" route with
   Alice's ids in each id field of its path, query and body (the body made from the route's schema): never a 2xx,
   never a 5xx. Alice's own GETs on the same ids show that the ids are real (a 2xx for her, a 404 for Bob).
3. The permission matrix through the API: owner / editor / viewer / not a member / admin (setting on and off) x one
   route per action (members written into the database; adding them through the API is C2).
4. Static: outside access.py no module grants access by comparing owner ids; the owner_id comparisons left are
   listed below with their reason (accounting, the user's own things)."""
import ast
import json
import os
import re
import typing

import pytest

from conftest import ROOT, upload
from test_dft_examples import dft_examples  # noqa: F401 - a small DFT illustrative project (hBN) for Alice

SERVER = os.path.join(ROOT, "server", "prayoga_server")
SK_DATA = os.path.join(ROOT, "examples", "skfitter", "graphene-basic")

CLASSES = {
    "GET /health": "public",
    "POST /auth/dev-login": "public",
    "GET /auth/config": "public",
    "GET /site": "public",
    "GET /groups": "self",
    "POST /groups/{group_id}/join": "self",
    "GET /groups/{group_id}/members": "object",
    "GET /groups/{group_id}/candidates": "object",
    "GET /groups/{group_id}/examples": "object",
    "GET /groups/{group_id}/plans": "object",
    "PUT /groups/{group_id}/plans": "object",
    "PUT /groups/{group_id}/examples": "object",
    "GET /admin/users/{user_id}/classes": "admin",
    "GET /admin/users/{user_id}/studies": "admin",
    "POST /groups/{group_id}/members": "object",
    "POST /groups/{group_id}/members/{user_id}/approve": "object",
    "POST /groups/{group_id}/members/{user_id}/decline": "object",
    "PATCH /groups/{group_id}/members/{user_id}": "object",
    "DELETE /groups/{group_id}/members/{user_id}": "object",
    "GET /packages": "self",                                   # the libraries the user reads (G9b)
    "POST /packages": "self",                                  # into a library the user may add to
    "GET /packages/{package_id}": "object",
    "GET /packages/{package_id}/file": "object",
    "DELETE /packages/{package_id}": "object",
    "POST /classes/{class_id}/packages/{package_id}/use": "object",
    "POST /classes/{class_id}/packages/import": "object",
    "POST /classes/{class_id}/packages/export": "object",
    "GET /admin/groups": "admin",
    "POST /admin/groups": "admin",
    "PATCH /admin/groups/{group_id}": "admin",
    "GET /me": "self",
    "GET /registry": "self",
    "POST /me/access-requests": "self",
    "GET /me/access-requests": "self",
    "GET /me/notifications": "self",
    "POST /me/notifications/read": "self",
    "GET /projects": "self",
    "POST /projects": "self",
    "GET /projects/{project_id}": "object",
    "PATCH /projects/{project_id}": "object",
    "DELETE /projects/{project_id}": "object",
    "GET /projects/{project_id}/archive": "object",
    "GET /projects/{project_id}/members": "object",
    "POST /projects/{project_id}/members": "object",
    "PATCH /projects/{project_id}/members/{user_id}": "object",
    "DELETE /projects/{project_id}/members/{user_id}": "object",
    "POST /projects/{project_id}/transfer": "object",
    "GET /me/invitations": "self",
    "GET /classes": "self",
    "GET /me/due": "self",
    "POST /classes": "self",
    "POST /classes/join": "self",
    "GET /classes/{class_id}": "object",
    "PATCH /classes/{class_id}": "object",
    "DELETE /classes/{class_id}": "object",
    "POST /classes/{class_id}/join-code": "object",
    "POST /classes/{class_id}/requests/{user_id}/approve": "object",
    "POST /classes/{class_id}/requests/{user_id}/decline": "object",
    "POST /classes/{class_id}/tas": "object",
    "DELETE /classes/{class_id}/members/{user_id}": "object",
    "DELETE /classes/{class_id}/students/{user_id}/submissions": "object",
    "GET /classes/{class_id}/submissions.csv": "object",
    "GET /classes/{class_id}/submissions.zip": "object",
    "POST /classes/{class_id}/assignments": "object",
    "GET /assignments/{assignment_id}": "object",
    "GET /assignments/{assignment_id}/questions": "object",
    "POST /assignments/{assignment_id}/questions": "object",
    "PATCH /questions/{question_id}": "object",
    "DELETE /questions/{question_id}": "object",
    "GET /assignments/{assignment_id}/answers": "object",
    "GET /assignments/{assignment_id}/answers/{student_id}": "object",
    "PUT /questions/{question_id}/answer": "object",
    "GET /assignments/{assignment_id}/freezable": "object",
    "GET /assignments/{assignment_id}/freezable/table": "object",
    "GET /assignments/{assignment_id}/freezable/figure": "object",
    "POST /questions/{question_id}/attachments": "object",
    "DELETE /attachments/{attachment_id}": "object",
    "GET /attachments/{attachment_id}/download": "object",
    "PATCH /classes/{class_id}/members/{user_id}": "object",
    "GET /assignments/{assignment_id}/views": "object",
    "GET /assignments/{assignment_id}/marks.csv": "object",
    "GET /assignments/{assignment_id}/answers.csv": "object",
    "GET /assignments/{assignment_id}/similarity": "object",                # similar answers (1.0.1): staff only
    "GET /assignments/{assignment_id}/similarity.csv": "object",
    "PATCH /me": "self",
    "GET /classes/{class_id}/consent": "object",
    "PUT /classes/{class_id}/consent": "object",
    "GET /study/classes": "self",
    "GET /study/classes/{class_id}": "object",
    "PATCH /study/classes/{class_id}": "object",
    "GET /classes/{class_id}/study/documents/{doc_id}": "object",
    "POST /classes/{class_id}/study-request": "object",
    "GET /study/studies": "self",
    "POST /study/studies": "self",
    "PATCH /study/studies/{study_id}": "object",
    "POST /study/studies/{study_id}/documents": "object",
    "GET /study/studies/{study_id}/documents/{doc_id}": "object",
    "GET /study/studies/{study_id}/export.zip": "object",
    "GET /study/studies/{study_id}": "object",
    "POST /study/studies/{study_id}/pause": "object",
    "POST /study/studies/{study_id}/coordinators": "admin",
    "DELETE /study/studies/{study_id}/coordinators/{user_id}": "admin",
    "POST /study/studies/{study_id}/documents/{doc_id}/withdraw": "object",
    "GET /study/classes/{class_id}/settings": "object",
    "GET /study/studies/{study_id}/coordinator-candidates": "admin",
    "GET /classes/{class_id}/ta-candidates": "object",
    "GET /submissions/{submission_id}/marks": "object",
    "PUT /submissions/{submission_id}/marks": "object",
    "PUT /submissions/{submission_id}/marks/all": "object",
    "POST /assignments/{assignment_id}/marks/release": "object",
    "POST /study/classes/{class_id}/release": "object",
    "GET /study/classes/{class_id}/key.csv": "object",
    "GET /study/classes/{class_id}/export.zip": "object",
    "GET /admin/study-coordinators": "admin",
    "PUT /admin/classes/{class_id}/coordinators": "admin",
    "PATCH /assignments/{assignment_id}": "object",
    "DELETE /assignments/{assignment_id}": "object",
    "POST /assignments/{assignment_id}/start": "object",
    "POST /assignments/{assignment_id}/submit": "object",
    "GET /classes/{class_id}/grants": "object",
    "POST /classes/{class_id}/grants": "object",
    "DELETE /grants/{grant_id}": "object",
    "POST /me/invitations/{project_id}/accept": "object",
    "POST /me/invitations/{project_id}/decline": "object",
    "POST /projects/{project_id}/files": "object",
    "GET /files/{file_id}/parts": "object",
    "POST /files/{file_id}/parts/{n}": "object",
    "PUT /uploads/{token}": "token",
    "POST /files/{file_id}/complete": "object",
    "GET /files/{file_id}": "object",
    "GET /files/{file_id}/download": "object",
    "DELETE /files/{file_id}": "object",
    "POST /jobs": "object",
    "GET /jobs": "self",
    "GET /jobs/{job_id}": "object",
    "POST /jobs/{job_id}/figures": "object",
    "POST /jobs/{job_id}/cancel": "object",
    "GET /jobs/{job_id}/events": "object",
    "GET /skfitter/forms": "self",
    "POST /skfitter/bands": "object",
    "POST /skfitter/setup": "object",
    "POST /skfitter/character": "object",
    "POST /skfitter/paramfile": "object",
    "GET /skfitter/paramsets": "object",
    "POST /skfitter/startvalues": "object",
    "POST /skfitter/structure": "object",
    "POST /skfitter/neighbours": "object",
    "POST /skfitter/parammap": "object",
    "POST /skfitter/import_dft": "object",
    "POST /skfitter/recipes/check": "object",
    "GET /skfitter/fits/{job_id}/recipe": "object",
    "GET /dft": "self",
    "GET /dft/templates/{template_id}": "self",
    "GET /dft/pseudos": "object",
    "POST /dft/check": "object",
    "POST /dft/protocol": "self",
    "GET /dft/projects/{project_id}/pseudos": "object",
    "POST /dft/structure/read": "self",
    "POST /dft/structure/view": "object",
    "POST /dft/parse": "self",
    "POST /dft/import": "self",
    "GET /dft/queue": "self",
    "GET /dft/runs": "self",
    "POST /dft/runs/{job_id}/to_skfitter": "object",
    "GET /dft/projects/{project_id}/runs": "object",
    "GET /dft/runs/{job_id}/dos": "object",
    "GET /dft/runs/{job_id}/spin_texture": "object",
    "GET /dft/runs/{job_id}/phonons": "object",
    "POST /dft/compare": "object",
    "GET /dft/databases": "object",
    "POST /dft/databases/search": "object",
    "POST /dft/databases/fetch": "object",
    "PUT /dft/projects/{project_id}/mp_key": "object",
    "DELETE /dft/projects/{project_id}/mp_key": "object",
    "POST /dft/edit/moments": "self",
    "POST /dft/edit/orders": "self",
    "POST /dft/edit/supercell": "self",
    "POST /dft/edit/hubbard": "self",
    "POST /dft/edit/hubbard_v": "self",
    "POST /dft/edit/kpoints": "self",
    "POST /dft/defects/sites": "object",
    "POST /dft/defects/build": "object",
    "POST /dft/defects/reference": "object",
    "GET /dft/runs/{job_id}/defect_levels": "object",
    "POST /dft/defects/charge": "object",
    "POST /dft/defects/element": "object",
    "GET /dft/runs/{job_id}/formation_setup": "object",
    "POST /dft/defects/formation": "object",
    "POST /dft/surfaces/options": "object",
    "POST /dft/surfaces/build": "object",
    "POST /dft/surfaces/sites": "object",
    "POST /dft/surfaces/adsorbate": "object",
    "POST /dft/surfaces/reference": "object",
    "GET /dft/runs/{job_id}/work_function": "object",
    "GET /dft/runs/{job_id}/surface_setup": "object",
    "POST /dft/surfaces/energy": "object",
    "POST /dft/surfaces/adsorption": "object",
    "GET /negf/status": "self",
    "GET /negf/fits": "self",
    "POST /negf/device": "object",
    "GET /properties/registry": "object",
    "GET /properties/fits": "self",
    "GET /properties/textbook": "self",
    "POST /properties/check": "object",
    "POST /properties/continue": "object",
    "POST /properties/recipe/check": "object",
    "POST /properties/recipe/run": "object",
    "GET /properties/recipe/runs": "object",
    "GET /properties/recipe/recipes": "object",
    "POST /properties/recipe/resume": "object",
    "GET /properties/recipe/export": "object",
    "GET /wannier": "self",
    "POST /wannier/check": "object",
    "POST /wannier/parse": "object",
    "POST /wannier/windows": "object",
    "GET /wannier/import/server-files": "self",
    "POST /wannier/runs/{job_id}/export-link": "object",
    "GET /wannier/export/{token}": "token",
    "POST /wannier/import/project": "self",
    "GET /wannier/runs": "self",
    "GET /wannier/projects/{project_id}/runs": "object",
    "GET /wannier/runs/{job_id}/report": "object",
    "GET /wannier/runs/{job_id}/bands": "object",
    "POST /wannier/runs/{job_id}/continue": "object",
    "GET /references": "self",
    "GET /public/references": "public",
    "GET /examples": "self",
    "GET /examples/{example_id}": "self",
    "POST /examples/{example_id}/open": "self",
    "POST /examples/{example_id}/try/{try_id}": "self",
    "GET /admin/users": "admin",
    "GET /admin/users/{user_id}": "admin",
    "PATCH /admin/users/{user_id}": "admin",
    "GET /admin/plans": "admin",
    "POST /admin/plans": "admin",
    "PATCH /admin/plans/{key}": "admin",
    "DELETE /admin/plans/{key}": "admin",
    "GET /admin/access-requests": "admin",
    "POST /admin/access-requests/{request_id}": "admin",
    "GET /admin/jobs": "admin",
    "POST /admin/jobs/{job_id}/cancel": "admin",
    "GET /admin/users/{user_id}/projects": "admin",
    "GET /admin/users/{user_id}/jobs": "admin",
    "GET /admin/users/{user_id}/activity": "admin",
    "GET /admin/users/{user_id}/grants": "admin",
    "GET /admin/users/{user_id}/grants-made": "admin",
    "GET /admin/classes": "admin",
    "PATCH /admin/classes/{class_id}": "admin",
    "POST /admin/users/{user_id}/grants": "admin",
    "DELETE /admin/projects/{project_id}": "admin",
    "DELETE /admin/files/{file_id}": "admin",
    "GET /admin/usage.csv": "admin",
    "POST /admin/cleanup": "admin",
    "GET /admin/audit": "admin",
    "GET /admin/paramsets": "admin",
    "GET /admin/paramsets/{set_id}": "admin",
    "GET /admin/paramsets/{set_id}/preview": "admin",
    "POST /admin/paramsets": "admin",
    "PATCH /admin/paramsets/{set_id}": "admin",
    "POST /admin/paramsets/{set_id}/import": "admin",
    "POST /admin/paramsets/{set_id}/revert": "admin",
    "POST /admin/paramsets/{set_id}/restore": "admin",
    "GET /admin/examples": "admin",
    "PUT /admin/examples/{example_id}": "admin",
    "GET /admin/services": "admin",
    "PUT /admin/services/materials_project": "admin",
    "POST /admin/services/materials_project/test": "admin",
    "DELETE /admin/services/materials_project": "admin",
    "POST /feedback": "self",
    "GET /feedback/mine": "self",
    "GET /admin/feedback": "admin",
    "PATCH /admin/feedback/{feedback_id}": "admin",
}
IDS = {"project_id": "project", "file_id": "file", "model_file": "file", "job_id": "job", "dft_run": "job",
       "dft_job_id": "job", "model_job_id": "model_job", "fit_job_id": "fit", "fit_job": "fit", "host_job": "job",
       "bulk_job": "job", "slab_job": "job", "clean_job": "job", "job_ids": "jobs", "recipe_id": "recipe",
       "class_id": "class", "assignment_id": "assignment", "template_project_id": "project", "question_id": "question",
       "group_id": "group", "package_id": "package"}


def _routes(app):
    from fastapi.routing import APIRoute

    def walk(routes, prefix=""):
        for r in routes:
            if isinstance(r, APIRoute):
                yield prefix + r.path, r
            else:                                # FastAPI includes routers lazily: walk into them
                sub = getattr(r, "router", None) or getattr(r, "original_router", None)
                if sub is not None:
                    yield from walk(sub.routes, prefix + (getattr(r, "prefix", "") or ""))
    for path, r in walk(app.routes):
        for m in sorted(r.methods):
            yield f"{m} {path}", path, m, r


def test_every_route_is_classified(app):
    found = {key for key, *_ in _routes(app)}
    assert found - set(CLASSES) == set(), "classify the new routes in CLASSES (and check their access)"
    assert set(CLASSES) - found == set(), "routes that are gone: remove them from CLASSES"


def _value(ann, name):
    """A plain value for a required field that is not an id."""
    origin = typing.get_origin(ann)
    if origin is typing.Union:
        ann = next(a for a in typing.get_args(ann) if a is not type(None))
        origin = typing.get_origin(ann)
    if ann is int:
        return 1
    if ann is float:
        return 1.0
    if ann is bool:
        return False
    if ann is dict or origin is dict:
        return {}
    if ann is list or origin is list:
        return []
    return {"target": "properties", "database": "cod", "set_id": "harrison"}.get(name, "x")


def _requests(path, route, worlds, k):
    """The request of a route with Alice's ids from her k-th "world" (ids that belong together: a project, a file, a
    run of it...; a kind the world lacks comes from the first world that has it): (url, query, body)."""
    world = worlds[k]

    def pick(kind):
        if kind == "jobs":
            return [pick("job")]
        for w in [world, *worlds]:
            if kind in w:
                return w[kind]
        return pick("job") if kind in ("model_job", "fit") else "x"
    url = path
    for name in re.findall(r"{(\w+)}", path):
        url = url.replace("{" + name + "}", str(pick(IDS[name]) if name in IDS else 1))
    query = {}
    for q in route.dependant.query_params:
        if q.name in IDS:
            query[q.name] = pick(IDS[q.name])
        elif q.field_info.is_required():
            query[q.name] = "C" if q.name == "elements" else "x"
    body = None
    for b in route.dependant.body_params:
        model = getattr(b, "type_", None) or b.field_info.annotation
        fields = getattr(model, "model_fields", None) or {}
        body = {}
        for name, f in fields.items():
            if name in IDS:
                body[name] = pick(IDS[name])
            elif f.is_required():
                body[name] = _value(f.annotation, name)
    return url, query, body


@pytest.fixture
def alice_world(client, login, admin, dft_examples, tmp_path):  # noqa: F811
    """Alice (Advanced plan) with ids that belong together, one "world" each: an SKFitter project (DFT data read, a
    model built, a fit), a Properties project (a model, a calculation, a recipe run; a large upload under way), the DFT
    illustrative project (hBN run) and an imported Wannier run."""
    if not os.path.isfile(os.path.join(SK_DATA, "vasprun.xml")):
        pytest.skip("no SKFitter sample data")
    from prayoga_tb import textbook
    import test_wannier_import_web as WI
    h = login("alice@example.org", "Alice")
    uid = client.get("/api/me", headers=h).json()["id"]
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"plan": "advanced"})

    def job(project, kind, params):
        j = client.post("/api/jobs", headers=h, json={"kind": kind, "project_id": project, "params": params}).json()
        assert j["status"] == "succeeded", (kind, j.get("error"))
        return j
    sk = client.post("/api/projects", headers=h, json={"product": "skfitter", "name": "graphene"}).json()["id"]
    ids = {}
    for role, name in (("vasprun", "vasprun.xml"), ("kpoints", "KPOINTS")):
        with open(os.path.join(SK_DATA, name), "rb") as fh:
            ids[role] = upload(client, h, sk, name=name, data=fh.read()).json()["id"]
    dft_job = job(sk, "skfitter.dft", {"dft": {"code": "vasp", "files": ids}, "seed": "graphene"})
    from test_skfitter_web import CFG, OPTS
    base = {"dft": dft_job["result"]["dft"], "elements": dft_job["result"]["meta"]["elements"], "cfg": dict(CFG)}
    model_job = job(sk, "skfitter.model", base)
    m = model_job["result"]
    fit = job(sk, "skfitter.fit", {**base, "opts": OPTS, "initial": m["initial"], "bounds": m["bounds"], "seed": "graphene"})
    pr = client.post("/api/projects", headers=h, json={"product": "properties", "name": "MoS2"}).json()["id"]
    model = upload(client, h, pr, name="mos2_model.json",
                   data=json.dumps(textbook.mos2_three_band().to_dict()).encode()).json()["id"]
    calc = job(pr, "properties.electronic", {"model_file": model, "calculations": [{"calculator": "electronic.bands"}]})
    rec = client.post("/api/properties/recipe/run", headers=h, json={"project_id": pr, "model_file": model, "recipe": {
        "format": "prayoga-properties-recipe", "version": 1, "source": {"project": "current"},
        "calculations": [{"calculator": "electronic.bands"}]}})
    assert rec.status_code == 201, rec.text
    pending = client.post(f"/api/projects/{pr}/files", headers=h, json={"name": "big.bin", "size": 30_000_000,
                                                                       "parts": True}).json()["file"]["id"]
    hbn = client.post("/api/examples/dft-hbn/open", headers=h)
    assert hbn.status_code in (200, 201), hbn.text
    p = hbn.json()
    wp, wj = WI._import(client, h, tmp_path / "wannier")
    assert wj["status"] == "succeeded", wj.get("error")
    # a class of Alice's (she is a teacher) with an open assignment from her SKFitter project
    from conftest import one_group
    gid = one_group(client, admin)
    client.patch(f"/api/admin/users/{uid}", headers=admin, json={"teacher": True})
    assert client.patch(f"/api/groups/{gid}/members/{uid}", headers=admin, json={"group_admin": True}).status_code == 200
    k = client.post("/api/classes", headers=h, json={"title": "Bands"}).json()["id"]
    client.patch(f"/api/classes/{k}", headers=h, json={"status": "open"})
    asg = client.post(f"/api/classes/{k}/assignments", headers=h, json={"title": "Fit", "template_project_id": sk})
    assert asg.status_code == 201, asg.text
    asg = asg.json()["id"]
    client.patch(f"/api/assignments/{asg}", headers=h, json={"status": "open"})
    question = client.post(f"/api/assignments/{asg}/questions", headers=h, json={"text": "Q1"}).json()["id"]
    from test_package_library import pkg_bytes                  # a course package in Alice's own library (G9b)
    package = client.post("/api/packages?library=user", headers=h,
                          files={"file": ("p.prayoga-course", pkg_bytes(), "application/zip")})
    assert package.status_code == 201, package.text
    worlds = [
        {"project": sk, "file": ids["vasprun"], "job": dft_job["id"], "model_job": model_job["id"], "fit": fit["id"],
         "class": k, "assignment": asg, "question": question, "group": gid, "package": package.json()["id"]},
        {"project": pr, "file": model, "job": calc["id"], "recipe": rec.json()["recipe_id"]},
        {"project": pr, "file": pending, "job": calc["id"]},                       # a large upload under way: its parts
        {"project": p["id"], "job": p["settings"]["dft"]["job"]},
        {"project": sk, "file": ids["kpoints"], "job": fit["id"], "model_job": model_job["id"], "fit": fit["id"]},
        {"project": wp, "file": wj["result"]["model_file"], "job": wj["id"]},
    ]
    return h, worlds


def test_route_walk(client, login, app, alice_world):
    alice, worlds = alice_world
    bob = login("bob@example.org", "Bob")
    assert client.get("/api/me", headers=bob).status_code == 200
    leaks, errors, proven, alice_ok = [], [], set(), set()
    objects = [(key, path, m, r) for key, path, m, r in _routes(app) if CLASSES.get(key) == "object"]
    assert len(objects) >= 75
    # Alice's own GETs first (the ids are real), then Bob's calls (some would change her things if they got through)
    for key, path, m, r in objects:
        if m != "GET":
            continue
        for k in range(len(worlds)):
            url, query, body = _requests(path, r, worlds, k)
            if client.request(m, "/api" + url, headers=alice, params=query, json=body).status_code < 300:
                alice_ok.add((key, k))
    for key, path, m, r in objects:
        for k in range(len(worlds)):
            url, query, body = _requests(path, r, worlds, k)
            res = client.request(m, "/api" + url, headers=bob, params=query, json=body)
            if res.status_code < 300:
                leaks.append((key, url, query, body, res.status_code, res.text[:200]))
            elif res.status_code >= 500:
                errors.append((key, url, res.status_code, res.text[:200]))
            elif (key, k) in alice_ok and res.status_code in (403, 404):
                proven.add(key)
    assert not leaks, leaks
    assert not errors, errors
    gets = sorted(key for key, path, m, r in objects if m == "GET")
    print(f"route walk: {len(objects)} object routes; GETs with Alice 2xx and Bob 403/404: {len(proven)} of "
          f"{len(gets)}; not shown for Alice's ids: {[g for g in gets if g not in proven]}")
    # the GETs whose ids Alice could use and Bob could not: at least the core routes of each product
    for key in ("GET /projects/{project_id}", "GET /projects/{project_id}/archive", "GET /files/{file_id}",
                "GET /files/{file_id}/download", "GET /jobs/{job_id}", "GET /properties/recipe/runs",
                "GET /dft/projects/{project_id}/pseudos", "GET /dft/projects/{project_id}/runs",
                "GET /properties/registry", "GET /properties/recipe/recipes", "GET /jobs/{job_id}/events",
                "GET /files/{file_id}/parts", "GET /projects/{project_id}/members", "GET /skfitter/fits/{job_id}/recipe",
                "GET /skfitter/paramsets", "GET /properties/recipe/export", "GET /wannier/projects/{project_id}/runs",
                "GET /wannier/runs/{job_id}/report", "GET /classes/{class_id}", "GET /assignments/{assignment_id}",
                "GET /classes/{class_id}/submissions.csv", "GET /classes/{class_id}/submissions.zip",
                "GET /assignments/{assignment_id}/questions", "GET /groups/{group_id}/members"):
        assert key in proven, (key, sorted(proven))


# == the permission matrix through the API ============================================================================
@pytest.fixture
def team(client, login):
    """Alice's Properties project with a model and a finished calculation; Bob editor, Carol viewer, Dave no member."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import ProjectMember, User
    from prayoga_tb import textbook
    hs = {n: login(f"{n}@example.org", n.title()) for n in ("alice", "bob", "carol", "dave")}
    hs["admin"] = login("admin@example.org", "Admin")
    for h in hs.values():
        assert client.get("/api/me", headers=h).status_code == 200
    pid = client.post("/api/projects", headers=hs["alice"], json={"product": "properties", "name": "MoS2"}).json()["id"]
    with session_factory()() as s:
        alice = s.query(User).filter_by(email="alice@example.org").one()
        for who, role in (("bob", "editor"), ("carol", "viewer")):
            u = s.query(User).filter_by(email=f"{who}@example.org").one()
            s.add(ProjectMember(project_id=pid, user_id=u.id, role=role, added_by=alice.id))
        s.commit()
    model = upload(client, hs["alice"], pid, name="mos2_model.json",
                   data=json.dumps(textbook.mos2_three_band().to_dict()).encode()).json()["id"]
    return hs, pid, model


def _calc(client, h, pid, model):
    return client.post("/api/jobs", headers=h, json={"kind": "properties.electronic", "project_id": pid, "params": {
        "model_file": model, "calculations": [{"calculator": "electronic.bands"}]}})


@pytest.mark.parametrize("admin_view", [True, False])
def test_permission_matrix_through_the_api(client, env, team, admin_view):
    env(PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=str(admin_view).lower())
    hs, pid, model = team
    job = _calc(client, hs["alice"], pid, model).json()
    assert job["status"] == "succeeded"
    carol_id = client.get("/api/me", headers=hs["carol"]).json()["id"]
    viewers = {"alice", "bob", "carol"} | ({"admin"} if admin_view else set())
    checks = {   # action: (request, who may)
        "view": (lambda h: client.get(f"/api/projects/{pid}", headers=h), viewers),
        "download": (lambda h: client.get(f"/api/files/{model}/download", headers=h), viewers),
        "export": (lambda h: client.get(f"/api/projects/{pid}/archive", headers=h), viewers),
        "view a job": (lambda h: client.get(f"/api/jobs/{job['id']}", headers=h), viewers),
        "upload": (lambda h: client.post(f"/api/projects/{pid}/files", headers=h, json={"name": "x.json", "size": 2}),
                   {"alice", "bob"}),
        "edit_settings": (lambda h: client.patch(f"/api/projects/{pid}", headers=h, json={"settings": {"a": 1}}),
                          {"alice", "bob"}),
        "run": (lambda h: _calc(client, h, pid, model), {"alice", "bob"}),
        "rename": (lambda h: client.patch(f"/api/projects/{pid}", headers=h, json={"name": "renamed"}), {"alice"}),
        "manage_members": (lambda h: client.patch(f"/api/projects/{pid}/members/{carol_id}", headers=h,
                                                  json={"role": "viewer"}), {"alice"}),
        "see the members": (lambda h: client.get(f"/api/projects/{pid}/members", headers=h), viewers),
        "invite": (lambda h: client.post(f"/api/projects/{pid}/members", headers=h, json={"who": "dave@example.org"}),
                   {"alice"}),                            # Alice's (first) invitation goes through; the rest refused
    }
    for action, (call, may) in checks.items():
        for who in ("alice", "bob", "carol", "dave", "admin"):
            code = call(hs[who]).status_code
            want = who in may
            assert (code < 300) == want, (action, who, code)
            if not want:
                assert code == (403 if who in ("bob", "carol") else 404), (action, who, code)
    # a product route: a member whose role does not allow it gets 403 naming the role, a stranger 404
    recipe = {"format": "prayoga-properties-recipe", "version": 1, "source": {"project": "current"},
              "calculations": [{"calculator": "electronic.bands"}]}
    for who, want in (("carol", 403), ("dave", 404)):
        r = client.post("/api/properties/recipe/run", headers=hs[who],
                        json={"project_id": pid, "recipe": recipe, "model_file": model})
        assert r.status_code == want, (who, r.text)
        if want == 403:
            assert "(viewer)" in r.json()["detail"]
    assert client.get("/api/properties/recipe/recipes", headers=hs["carol"], params={"project_id": pid}).status_code == 200
    # cancel: the owner, or the member who started it; delete: the owner, or the member who uploaded / ran it
    bobs = _calc(client, hs["bob"], pid, model).json()
    assert client.post(f"/api/jobs/{bobs['id']}/cancel", headers=hs["bob"]).status_code == 200
    assert client.post(f"/api/jobs/{job['id']}/cancel", headers=hs["bob"]).status_code == 403
    assert client.post(f"/api/jobs/{job['id']}/cancel", headers=hs["carol"]).status_code == 403
    assert client.post(f"/api/jobs/{job['id']}/cancel", headers=hs["admin"]).status_code == 404
    bob_file = upload(client, hs["bob"], pid, name="bob.json", data=b"{}").json()["id"]
    assert client.delete(f"/api/files/{bob_file}", headers=hs["carol"]).status_code == 403
    assert client.delete(f"/api/files/{model}", headers=hs["bob"]).status_code == 403
    assert client.delete(f"/api/files/{bob_file}", headers=hs["bob"]).status_code == 200
    for who in ("bob", "carol", "dave", "admin"):
        assert client.delete(f"/api/projects/{pid}", headers=hs[who]).status_code in (403, 404), who
    # the project lists: members see it, the stranger and the admin do not (admins open it from the admin pages)
    for who, sees in (("alice", True), ("bob", True), ("carol", True), ("dave", False), ("admin", False)):
        assert (pid in [p["id"] for p in client.get("/api/projects", headers=hs[who]).json()]) == sees, who
    assert client.delete(f"/api/projects/{pid}", headers=hs["alice"]).status_code == 200


def test_admin_views_are_in_the_audit_log(client, team):
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, pid, model = team
    assert client.get(f"/api/projects/{pid}", headers=hs["admin"]).status_code == 200
    assert client.get(f"/api/files/{model}/download", headers=hs["admin"]).status_code in (200, 307)
    with session_factory()() as s:
        rows = [(r.action, r.target, r.detail) for r in s.query(AuditLog).filter_by(action="admin.view")]
    assert ("admin.view", f"project:{pid}", {"need": "view"}) in rows
    assert ("admin.view", f"project:{pid}", {"need": "download"}) in rows


# == static: who compares owner ids ===================================================================================
ALLOWED = {   # (module, the comparison's text): why it is not an access decision
    ("api/packages.py", "cp.owner_id == user.id"): "a package's \"mine\" flag in the list (access: packages.py scopes)",
    ("api/jobs.py", "Job.owner_id == user.id"): "GET /jobs: the jobs the user started (their own list)",
    ("api/examples.py", "Project.owner_id == user.id"): "the user's own copies of the illustrative projects",
    ("api/wannier.py", "Job.owner_id == user.id"): "the user's own running QE-worker jobs (a limit)",
    ("products/dft.py", "job.owner_id != user.id"): "the next part of a phonon run: only whoever started it (each "
                                                    "part runs as that user, with that user's QE hours)",
    ("api/wannier.py", "Project.owner_id == user.id"): "the user's own import project",
    ("api/dft.py", "Job.owner_id == user.id"): "the user's own queued / running QE jobs (queue, limit)",
    ("api/projects.py", "f.owner_id != user.id"): "an upload is sent and completed by the member who started it",
    ("products/wannier.py", "Job.owner_id == user.id"): "the user's own running QE-worker jobs (a limit)",
    ("products/dft.py", "Job.owner_id == user.id"): "the user's own QE hours and running jobs (limits)",
    ("access.py", "*"): "the access layer itself",
    ("classes.py", "*"): "the access layer of classes and assignments (as access.py is for projects)",
    ("api/classes.py", "k.owner_id == user.id"): "joining: a class's teacher does not join it as a student",
    ("api/admin.py", "SchoolClass.owner_id == user_id"): "the admin user page's Classes tab: the classes they teach",
    ("api/admin.py", "k.owner_id == user_id"): "the admin user page's Classes tab: their role there",
    ("api/classes.py", "u.id == k.owner_id"): "adding a TA: one role per person per class",
    ("api/classes.py", "Project.owner_id == student_id"): "one student's copies and snapshots of the class",
    ("api/classes.py", "uid != project.owner_id"): "the class's viewer rows are not written for the copy's owner",
    ("api/classes.py", "u != k.owner_id"): "the class's staff list: the teacher once",
    ("api/classes.py", "p.owner_id == user.id"): "the log of staff looks: the owner's own look is not one",
    ("api/classes.py", "Project.owner_id == user.id"): "a student's list of looks at their own work",
    ("api/classes.py", "r.actor_id == k.owner_id"): "the log of staff looks: naming the teacher's role",
    ("api/classes.py", "Project.owner_id == u.id"): "a grant's notice: whether the person has a copy of their own",
    ("api/admin.py", "Project.owner_id == user_id"): "admin pages: the projects a user owns (clean-up)",
    ("api/admin.py", "p.owner_id == user_id"): "admin pages: whether the user owns the project or is a member",
    ("api/admin.py", "Job.owner_id == user_id"): "admin pages: the jobs a user started",
    ("api/members.py", "u.id == p.owner_id"): "the owner cannot be invited to their own project",
    ("api/members.py", "user_id == p.owner_id"): "the owner cannot be removed or leave (hand over first)",
    ("api/projects.py", "p.owner_id == user.id"): "the project list names the owner of projects shared with the user",
    ("quotas.py", "*"): "accounting: what a user has stored, started and owns counts against their plan",
}


def _comparisons():
    out = []
    for dirpath, _, names in os.walk(SERVER):
        for name in names:
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, SERVER).replace(os.sep, "/")
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Compare) and any(isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops):
                    text = ast.unparse(node)
                    if "owner_id" in text:
                        out.append((rel, text))
    return out


def test_owner_ids_decide_access_only_in_access_py():
    wrong = [(rel, text) for rel, text in _comparisons()
             if (rel, "*") not in ALLOWED and (rel, text) not in ALLOWED]
    assert not wrong, "use prayoga_server.access (or list the comparison in ALLOWED with its reason): " + repr(wrong)


def test_no_own_helpers_outside_the_access_layer():
    """The helpers that look up a user's object (own_*, _own_*, _project...) ask access.py; the illustrative-project
    copy finder is the user's own list."""
    bad = []
    for dirpath, _, names in os.walk(os.path.join(SERVER, "api")):
        for name in names:
            if name.endswith(".py"):
                tree = ast.parse(open(os.path.join(dirpath, name), encoding="utf-8").read())
                for fn in ast.walk(tree):
                    if isinstance(fn, ast.FunctionDef) and re.match(r"_?own_", fn.name) and fn.name != "_own_copy":
                        if "A." not in ast.unparse(fn):
                            bad.append((name, fn.name))
    assert not bad, bad
