# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""G6: the route walk of group admins (as C5 was for projects). Two groups, A and B, each with a teacher, a class with
a TA, a student, an assignment with a question, a submission with marks, a grant, a study with its documents and a
coordinator, and a Teacher request. Ann administers A only.

1. Every "admin" and "object" route (test_access_routes.CLASSES), called by Ann with B's ids - B's class, assignment,
   question, submission, study, document, group, grant, request, users, projects, files and jobs - answers 403 or
   404, never 2xx and never 5xx. Routes without an id of B's that answer 2xx (lists, reports) carry nothing of B's:
   none of its ids, names or e-mail addresses.
2. With A's ids, Ann's GETs of the routes a group admin is for answer 2xx (so the walk is not vacuous).
3. Bea, B's admin, cannot reach A's either (the walk the other way, GETs)."""
import base64
import datetime
import json
import re

import pytest

from test_access_routes import CLASSES, _routes, _value
from test_dft_examples import dft_examples  # noqa: F401  (fixture: the hBN DFT illustrative project)

PDF = b"%PDF-1.4\n%walk\n"
# path parameter -> the kind of id in a world
KIND = {"class_id": "class", "assignment_id": "assignment", "question_id": "question", "submission_id": "submission",
        "study_id": "study", "doc_id": "doc", "group_id": "group", "grant_id": "grant", "request_id": "request",
        "user_id": "user", "project_id": "project", "file_id": "file", "job_id": "job", "template_project_id": "project",
        "package_id": "package"}
# what a group admin uses (with its own group's ids: 2xx expected)
GROUP_ADMIN_GETS = [
    "GET /admin/users/{user_id}", "GET /admin/users/{user_id}/classes", "GET /admin/users/{user_id}/studies",
    "GET /admin/users/{user_id}/activity", "GET /admin/users/{user_id}/grants", "GET /groups/{group_id}/members",
    "GET /classes/{class_id}", "GET /classes/{class_id}/submissions.csv", "GET /classes/{class_id}/submissions.zip",
    "GET /assignments/{assignment_id}", "GET /assignments/{assignment_id}/marks.csv", "GET /study/studies/{study_id}",
    "GET /packages/{package_id}", "GET /packages/{package_id}/file"]


def _today():
    """Today as the server counts it (UTC: prayoga_server.api.study.today), not the machine's local date - they
    differ for part of every day away from UTC (00:00-05:30 in India)."""
    from prayoga_server.api.study import today
    return today()


def _doc(kind, name):
    day = _today()
    out = {"kind": kind, "name": name, "content_b64": base64.b64encode(PDF + name.encode()).decode()}
    if kind != "info_sheet":
        out.update(committee="IEC", approval_number="N-1", pi="PI", institution="Somewhere",
                   valid_from=(day - datetime.timedelta(days=10)).isoformat(),
                   valid_until=(day + datetime.timedelta(days=300)).isoformat())
    return out


def _world(client, hs, ids, admin, g, teacher, ta, student, coordinator, asker):
    """One group's things, made through the API; returns {kind: id} and the words that name them."""
    from conftest import upload
    client.patch(f"/api/admin/users/{ids[teacher]}", headers=admin, json={"teacher": True, "group_id": g})
    client.patch(f"/api/admin/users/{ids[coordinator]}", headers=admin, json={"study_coordinator": True, "group_id": g})
    t = hs[teacher]
    tpl = client.post("/api/projects", headers=t, json={"product": "properties", "name": f"Template {teacher}"}).json()
    f = upload(client, t, tpl["id"], name="model.json", data=b'{"model": 1}').json()
    client.patch(f"/api/projects/{tpl['id']}", headers=t, json={"settings": {"properties": {"model_file": f["id"]}},
                                                               "settings_version": 1})
    k = client.post("/api/classes", headers=t, json={"title": f"Class of {teacher}"}).json()
    client.patch(f"/api/classes/{k['id']}", headers=t, json={"status": "open"})
    assert client.post(f"/api/classes/{k['id']}/tas", headers=t, json={"who": f"{ta}@example.org"}).status_code == 201
    client.post("/api/classes/join", headers=hs[student], json={"code": k["join_code"]})
    assert client.post(f"/api/classes/{k['id']}/requests/{ids[student]}/approve", headers=t).status_code == 200
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=t,
                    json={"title": f"Bands {teacher}", "template_project_id": tpl["id"]}).json()
    client.patch(f"/api/assignments/{a['id']}", headers=t, json={"status": "open"})
    q = client.post(f"/api/assignments/{a['id']}/questions", headers=t, json={"text": "Gap?", "marks": 4}).json()
    client.post(f"/api/assignments/{a['id']}/start", headers=hs[student])
    assert client.post(f"/api/assignments/{a['id']}/submit", headers=hs[student], json={"note": ""}).status_code == 201
    sub = client.get(f"/api/assignments/{a['id']}", headers=hs[student]).json()["my_submissions"][0]
    client.put(f"/api/submissions/{sub['id']}/marks", headers=t, json={"question_id": q["id"], "marks": 3})
    copy = client.get(f"/api/assignments/{a['id']}", headers=hs[student]).json()
    grant = client.post(f"/api/classes/{k['id']}/grants", headers=t,
                        json={"user_id": ids[student], "example_id": "dft-hbn", "reason": "for the project"})
    assert grant.status_code == 201, grant.text
    st = client.post("/api/study/studies", headers=admin, json={"title": f"Study of {teacher}", "group_id": g}).json()
    for d in (_doc("approval", "approval.pdf"), _doc("info_sheet", "information.pdf")):
        r = client.post(f"/api/study/studies/{st['id']}/documents", headers=admin, json=d)
        assert r.status_code == 201, r.text
    doc = r.json()["documents"][0]["id"]
    client.post(f"/api/study/studies/{st['id']}/coordinators", headers=admin, json={"who": f"{coordinator}@example.org"})
    req = client.post("/api/me/access-requests", headers=hs[asker], json={"limit_key": "role.teacher", "message": "Labs here"})
    job = client.post("/api/jobs", headers=hs[student], json={"kind": "properties.electronic", "project_id": copy.get(
        "my_copy", {}).get("project_id") or tpl["id"], "params": {}})
    from test_package_library import pkg_bytes                # a course package in the group's library (G9b)
    pk = client.post(f"/api/packages?library=group&group_id={g}", headers=admin,
                     files={"file": ("p.prayoga-course", pkg_bytes(key=f"pk-{teacher}"), "application/zip")})
    assert pk.status_code == 201, pk.text
    w = {"class": k["id"], "assignment": a["id"], "question": q["id"], "submission": sub["id"], "study": st["id"],
         "doc": doc, "group": g, "grant": grant.json()["id"], "request": req.json()["id"], "user": ids[student],
         "project": tpl["id"], "file": f["id"], "package": pk.json()["id"]}
    if job.status_code < 300:
        w["job"] = job.json()["id"]
    words = {str(v) for v in w.values() if len(str(v)) >= 16} | \
        {f"{n}@example.org" for n in (teacher, ta, student, coordinator, asker)} | {f"Class of {teacher}", f"Study of {teacher}"}
    return w, words


@pytest.fixture
def worlds(client, login, admin, dft_examples):  # noqa: F811
    people = ("ann", "tina", "tara", "sam", "cora", "alex", "bea", "tom", "tim", "sue", "cody", "bob")
    hs = {n: login(f"{n}@example.org", n.title()) for n in people}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    A = client.post("/api/admin/groups", headers=admin, json={"name": "Group A"}).json()["id"]
    B = client.post("/api/admin/groups", headers=admin, json={"name": "Group B"}).json()["id"]
    for g, names in ((A, people[:6]), (B, people[6:])):
        for n in names:
            client.post(f"/api/groups/{g}/members", headers=admin, json={"who": f"{n}@example.org"})
    client.patch(f"/api/groups/{A}/members/{ids['ann']}", headers=admin, json={"group_admin": True})
    client.patch(f"/api/groups/{B}/members/{ids['bea']}", headers=admin, json={"group_admin": True})
    wa, words_a = _world(client, hs, ids, admin, A, "tina", "tara", "sam", "cora", "alex")
    wb, words_b = _world(client, hs, ids, admin, B, "tom", "tim", "sue", "cody", "bob")
    return hs, wa, wb, words_a, words_b


def _call(client, h, method, path, route, world):
    url = path
    for name in re.findall(r"{(\w+)}", path):
        url = url.replace("{" + name + "}", str(world.get(KIND.get(name, ""), "x1")))
    query = {q.name: (world.get(KIND[q.name], "x1") if q.name in KIND else "x")
             for q in route.dependant.query_params if q.name in KIND or q.field_info.is_required()}
    body = None
    for b in route.dependant.body_params:
        model = getattr(b, "type_", None) or b.field_info.annotation
        fields = getattr(model, "model_fields", None) or {}
        body = {n: (world.get(KIND[n], "x1") if n in KIND else _value(f.annotation, n))
                for n, f in fields.items() if n in KIND or f.is_required()}
    return client.request(method, "/api" + url, headers=h, params=query, json=body)


def test_group_admin_route_walk(client, app, worlds, admin):
    hs, wa, wb, words_a, words_b = worlds
    hs = {**hs, "admin": admin}
    ann, bea = hs["ann"], hs["bea"]
    walked = [(key, path, m, r) for key, path, m, r in _routes(app) if CLASSES.get(key) in ("admin", "object")]
    assert len(walked) > 150
    leaks, errors, clean_lists = [], [], 0
    # 2. with A's ids first (GETs only): what a group admin is for works
    ok = {key for key, path, m, r in walked if m == "GET" and key in GROUP_ADMIN_GETS
          and _call(client, ann, m, path, r, wa).status_code < 300}
    assert sorted(set(GROUP_ADMIN_GETS) - ok) == [], "a group admin's own routes"
    # 1. with B's ids: never reached; lists without an id carry nothing of B's
    for key, path, m, r in walked:
        res = _call(client, ann, m, path, r, wb)
        if res.status_code >= 500:
            errors.append((key, res.status_code, res.text[:200]))
        elif res.status_code < 300:
            if re.search(r"{\w+}", path) and any(k in path for k in ("{" + p + "}" for p in KIND)):
                leaks.append((key, res.status_code, res.text[:200]))
            else:
                text = res.text if not res.headers.get("content-type", "").startswith("application/zip") else ""
                found = sorted(w for w in words_b if w in text)
                if found:
                    leaks.append((key, "B's things in a list", found[:5]))
                clean_lists += 1
    assert not errors, errors
    assert not leaks, leaks
    assert clean_lists >= 8                               # users, requests, classes, studies, audit, usage, plans ...
    # 3. the other way round: Bea reaches nothing of A's
    for key, path, m, r in walked:
        if m != "GET" or not re.search(r"{\w+}", path):
            continue
        res = _call(client, bea, m, path, r, wa)
        assert res.status_code in (403, 404, 422), (key, res.status_code, res.text[:200])
    # and A's lists, seen by Ann, do show A's things (so the "nothing of B's" check can find something)
    users = client.get("/api/admin/users", headers=ann).text
    assert "tina@example.org" in users and json.loads(users)
    everyone = client.get("/api/admin/users", headers=hs["admin"]).text            # a site admin's list has B's people
    assert any(w in everyone for w in words_b)
    print(f"group route walk: {len(walked)} routes; lists without B's things: {clean_lists}")


GUIDE = "ANSWER-KEY-7f3a9c-expected-6-eV"


def _bodies(res) -> str:
    """The response's text, with a zip's members unpacked."""
    if res.headers.get("content-type", "").startswith("application/zip") or res.content[:2] == b"PK":
        import io
        import zipfile
        try:
            with zipfile.ZipFile(io.BytesIO(res.content)) as z:
                return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
        except zipfile.BadZipFile:
            pass
    return res.text


@pytest.mark.parametrize("setting", ["never", "released", "always"])
def test_marking_guides_reach_students_only_as_set(client, app, worlds, admin, setting):
    """G9c, 19 Dec: a question's marking guide reaches the teacher and TAs; a student sees it only on their own
    submission's page, and only as the assignment's setting says (never / after the marks are released / always).
    Sam walks every GET route with the class's ids and his submission before and after the release; the exports
    (submissions CSV / zip, answers CSV, marks CSV, the research exports) never carry it."""
    from prayoga_server.db import session_factory
    from prayoga_server.models import AssignmentQuestion
    hs, wa, wb, words_a, words_b = worlds
    tina, tara, sam, cora = hs["tina"], hs["tara"], hs["sam"], hs["cora"]
    a = wa["assignment"]
    r = client.patch(f"/api/questions/{wa['question']}", headers=tina, json={"marking_guide": GUIDE})
    assert r.status_code == 200 and r.json()["marking_guide"] == GUIDE
    assert client.patch(f"/api/assignments/{a}", headers=tina, json={"guides_to_students": setting}).status_code == 200
    with session_factory()() as s:
        assert s.get(AssignmentQuestion, wa["question"]).marking_guide == GUIDE
    assert GUIDE in client.get(f"/api/assignments/{a}", headers=tara).text           # the TA: yes
    client.put(f"/api/questions/{wa['question']}/answer", headers=sam, json={"text": "6 eV"})
    assert client.post(f"/api/assignments/{a}/submit", headers=sam, json={"note": "v2"}).status_code == 201
    subs = client.get(f"/api/assignments/{a}", headers=sam).json()["my_submissions"]
    snap = subs[0]["project_id"]
    assert GUIDE in client.get(f"/api/projects/{snap}", headers=tina).text            # the teacher, on the submission
    client.put(f"/api/submissions/{subs[0]['id']}/marks", headers=tina, json={"question_id": wa["question"], "marks": 4})

    def walk() -> set:
        found, seen = set(), 0
        for world in ({**wa, "submission": subs[0]["id"]}, {**wa, "submission": subs[0]["id"], "project": snap}):
            for key, path, m, route in _routes(app):
                if m != "GET":
                    continue
                res = _call(client, sam, m, path, route, world)
                if res.status_code < 300:
                    seen += 1
                    if GUIDE in _bodies(res):
                        found.add(key)
        assert seen >= 15
        return found
    on_page = {"GET /projects/{project_id}"}                 # his own submission's page (and its print)
    assert walk() == (on_page if setting == "always" else set())
    assert client.post(f"/api/assignments/{a}/marks/release", headers=tina).status_code < 300
    assert walk() == (set() if setting == "never" else on_page)
    page = client.get(f"/api/projects/{snap}", headers=sam).json()["submission"]
    assert ("marking_guides" in page) == (setting != "never")
    # exports, by those who make them: none carries the guide
    exports = [(tina, f"/api/classes/{wa['class']}/submissions.csv"), (tina, f"/api/classes/{wa['class']}/submissions.zip"),
               (tina, f"/api/assignments/{a}/answers.csv"), (tina, f"/api/assignments/{a}/marks.csv"),
               (admin, f"/api/study/studies/{wa['study']}/export.zip"),
               (admin, f"/api/study/classes/{wa['class']}/export.zip"), (cora, f"/api/study/studies/{wa['study']}/export.zip")]
    for h, url in exports:
        res = client.get(url, headers=h)
        assert res.status_code < 500 and GUIDE not in _bodies(res), url
