# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Classes A3 through the API: making a class (teachers only), joining with the code and approval, TAs, assignments
from a template, Start (the student's copy) and Submit (snapshots), removing members, deleting submissions, classes
and assignments (submissions are course records), and the CSV / zip downloads."""
import csv
import datetime
import io
import json
import zipfile

import pytest

from conftest import one_group, upload

PEOPLE = ("tina", "tom", "sam", "sue", "dave")        # teacher, TA, two students, nobody


@pytest.fixture
def school(client, login, admin):
    hs = {n: login(f"{n}@example.org", n.title()) for n in PEOPLE}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    hs["admin"] = admin
    one_group(client, admin)
    assert client.patch(f"/api/admin/users/{ids['tina']}", headers=admin, json={"teacher": True}).status_code == 200
    tpl = client.post("/api/projects", headers=hs["tina"], json={"product": "properties", "name": "MoS2 template"}).json()
    f = upload(client, hs["tina"], tpl["id"], name="model.json", data=b'{"model": 1}').json()
    client.patch(f"/api/projects/{tpl['id']}", headers=hs["tina"],
                 json={"settings": {"properties": {"model_file": f["id"]}}, "settings_version": 1})
    return hs, ids, tpl["id"]


def _class(client, hs, status="open"):
    k = client.post("/api/classes", headers=hs["tina"], json={"title": "Nanoelectronics", "term": "Spring 2027"})
    assert k.status_code == 201, k.text
    k = k.json()
    if status != "draft":
        assert client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": status}).status_code == 200
    return k


def _member(client, hs, ids, k, who):
    """``who`` joins the class and the teacher approves."""
    assert client.post("/api/classes/join", headers=hs[who], json={"code": k["join_code"]}).status_code == 201
    r = client.post(f"/api/classes/{k['id']}/requests/{ids[who]}/approve", headers=hs["tina"])
    assert r.status_code == 200, r.text


def _course(client, hs, ids, tpl):
    """An open class with Tom as TA, Sam and Sue as students, and an open assignment."""
    k = _class(client, hs)
    assert client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "tom@example.org"}).status_code == 201
    for who in ("sam", "sue"):
        _member(client, hs, ids, k, who)
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Bands of MoS2", "template_project_id": tpl}).json()
    assert client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"}).status_code == 200
    return k, a


def _notices(client, h):
    return [n["title"] for n in client.get("/api/me/notifications", headers=h).json()]


def test_only_teachers_make_classes(client, school):
    hs, ids, tpl = school
    r = client.post("/api/classes", headers=hs["sam"], json={"title": "Mine"})
    assert r.status_code == 403 and "Teacher permission" in r.json()["detail"]
    k = _class(client, hs, status="draft")
    assert k["status"] == "draft" and len(k["join_code"]) == 8 and k["my_role"] == "teacher"
    assert client.get("/api/classes", headers=hs["tina"]).json()["can_teach"] is True
    assert client.get("/api/classes", headers=hs["sam"]).json() == {"classes": [], "requests": [], "can_teach": False,
                                                                        "teaching_groups": []}
    code = k["join_code"]
    new = client.post(f"/api/classes/{k['id']}/join-code", headers=hs["tina"]).json()["join_code"]
    assert new != code and client.post(f"/api/classes/{k['id']}/join-code", headers=hs["tom"]).status_code == 404


def test_joining_needs_the_code_and_an_approval(client, school):
    hs, ids, tpl = school
    k = _class(client, hs, status="draft")
    assert client.post("/api/classes/join", headers=hs["sam"], json={"code": k["join_code"]}).status_code == 404
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "open"})
    assert client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "Tom"}).status_code == 201
    code = k["join_code"]
    r = client.post("/api/classes/join", headers=hs["sam"], json={"code": f"{code[:4].lower()}-{code[4:]}",
                                                                   "message": "EE 101"})
    assert r.status_code == 201 and r.json()["status"] == "requested"
    assert client.post("/api/classes/join", headers=hs["sam"], json={"code": code}).json()["status"] == "requested"
    assert any("asks to join" in t for t in _notices(client, hs["tina"]))
    assert any("asks to join" in t for t in _notices(client, hs["tom"]))
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).status_code == 404     # waiting: not a member
    mine = client.get("/api/classes", headers=hs["sam"]).json()
    assert mine["classes"] == [] and mine["requests"][0]["title"] == "Nanoelectronics"
    roster = client.get(f"/api/classes/{k['id']}", headers=hs["tom"]).json()
    assert roster["requests"] == 1 and {(m["role"], m["status"]) for m in roster["members"]} == \
        {("teacher", "active"), ("ta", "active"), ("student", "requested")}
    assert client.post(f"/api/classes/{k['id']}/requests/{ids['sam']}/approve", headers=hs["sue"]).status_code == 404
    assert client.post(f"/api/classes/{k['id']}/requests/{ids['sam']}/approve", headers=hs["tom"]).status_code == 200
    assert any("You are a student" in t for t in _notices(client, hs["sam"]))
    view = client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()
    assert view["my_role"] == "student" and "members" not in view and "join_code" not in view
    # declined: the request goes, the student is told, asking again works
    client.post("/api/classes/join", headers=hs["sue"], json={"code": code})
    assert client.post(f"/api/classes/{k['id']}/requests/{ids['sue']}/decline", headers=hs["tina"]).status_code == 200
    assert any("was declined" in t for t in _notices(client, hs["sue"]))
    assert client.post("/api/classes/join", headers=hs["sue"], json={"code": code}).status_code == 201
    # one role per person per class
    assert client.post("/api/classes/join", headers=hs["tina"], json={"code": code}).status_code == 409
    assert client.post("/api/classes/join", headers=hs["tom"], json={"code": code}).status_code == 409
    assert client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "Sam"}).status_code == 409
    assert client.post("/api/classes/join", headers=hs["dave"], json={"code": "ZZZZZZZZ"}).status_code == 404
    # a class with students (or requests) cannot go back to draft
    assert client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "draft"}).status_code == 409


def test_assignments_start_and_submit(client, school):
    from prayoga_server.db import session_factory
    from prayoga_server.models import Job, Project
    hs, ids, tpl = school
    k = _class(client, hs)
    client.post(f"/api/classes/{k['id']}/tas", headers=hs["tina"], json={"who": "tom@example.org"})
    _member(client, hs, ids, k, "sam")
    # templates: a project the teacher owns
    other = client.post("/api/projects", headers=hs["dave"], json={"product": "dft", "name": "Dave's"}).json()["id"]
    bad = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                      json={"title": "x", "template_project_id": other})
    assert bad.status_code == 404
    assert client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tom"],
                       json={"title": "x", "template_project_id": tpl}).status_code == 403
    a = client.post(f"/api/classes/{k['id']}/assignments", headers=hs["tina"],
                    json={"title": "Bands of MoS2", "template_project_id": tpl, "description": "Plot the bands."})
    assert a.status_code == 201 and a.json()["status"] == "draft"
    a = a.json()
    assert client.get(f"/api/assignments/{a['id']}", headers=hs["sam"]).status_code == 404        # a draft
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).json()["assignments"] == []
    assert client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).status_code == 404
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"})
    # Start: Sam's copy of the inputs; teacher and TA see it read-only; no sharing
    r = client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"])
    assert r.status_code == 200, r.text
    copy = r.json()
    assert copy["assignment_id"] == a["id"] and copy["name"] == "Bands of MoS2" and not copy["frozen_at"]
    assert client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).json()["id"] == copy["id"]
    got = client.get(f"/api/projects/{copy['id']}", headers=hs["sam"]).json()
    assert [f["name"] for f in got["files"]] == ["model.json"] and got["my_role"] == "owner"
    assert got["settings"]["properties"]["model_file"] == got["files"][0]["id"]
    for who in ("tina", "tom"):
        v = client.get(f"/api/projects/{copy['id']}", headers=hs[who]).json()
        assert v["my_role"] == "viewer" and not v["can"]["run"]
    assert client.post(f"/api/projects/{copy['id']}/members", headers=hs["sam"],
                       json={"who": "dave@example.org", "role": "viewer"}).status_code == 403
    assert client.delete(f"/api/projects/{copy['id']}/members/{ids['tom']}", headers=hs["tom"]).status_code == 409
    view = client.get(f"/api/assignments/{a['id']}", headers=hs["sam"]).json()
    assert view["my_copy"]["id"] == copy["id"] and view["my_submissions"] == [] and "students" not in view
    # Submit: a read-only snapshot; not while a calculation runs; late after the due date
    with session_factory()() as s:
        s.add(Job(owner_id=ids["sam"], project_id=copy["id"], product="demo", kind="demo.compute", params={},
                  status="running"))
        s.commit()
    r = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": "first"})
    assert r.status_code == 409 and "running" in r.json()["detail"]
    with session_factory()() as s:
        s.query(Job).filter_by(project_id=copy["id"]).update({"status": "succeeded"})
        s.commit()
    first = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": "first"})
    assert first.status_code == 201, first.text
    first = first.json()
    assert first["late"] is False and first["note"] == "first"
    snap = client.get(f"/api/projects/{first['project_id']}", headers=hs["tina"]).json()
    assert snap["frozen_at"] and snap["my_role"] == "viewer" and len(snap["jobs"]) == 1
    assert client.patch(f"/api/projects/{first['project_id']}", headers=hs["sam"], json={"name": "x"}).status_code == 403
    past = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=1)).isoformat()
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"due_at": past})
    second = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={}).json()
    assert second["late"] is True
    table = client.get(f"/api/assignments/{a['id']}", headers=hs["tom"]).json()
    row = next(r for r in table["students"] if r["user_id"] == ids["sam"])
    assert row["copy"]["id"] == copy["id"] and row["last_job"]["status"] == "succeeded"
    assert [s["late"] for s in row["submissions"]] == [True, False] and table["submitted"] == 1
    with session_factory()() as s:
        assert s.get(Project, second["project_id"]).name == "Bands of MoS2 — Sam — submission 2"
    # an assignment that is closed, or in a closed class: no starting, no submitting
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "closed"})
    assert client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={}).status_code == 409
    client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "open"})
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "closed"})
    assert client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={}).status_code == 409
    assert client.get(f"/api/assignments/{a['id']}", headers=hs["sam"]).status_code == 200    # still seen
    assert client.patch(f"/api/assignments/{a['id']}", headers=hs["tina"], json={"status": "draft"}).status_code == 409


def test_removal_keeps_submissions_and_deletion_needs_their_number(client, school):
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    copy = client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).json()
    sub = client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={}).json()
    client.post(f"/api/assignments/{a['id']}/start", headers=hs["sue"])
    client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sue"], json={})
    # removing Sam: his row stays "removed", his copy is his own again, his snapshot stays with the class
    assert client.delete(f"/api/classes/{k['id']}/members/{ids['sam']}", headers=hs["tom"]).status_code == 403
    assert client.delete(f"/api/classes/{k['id']}/members/{ids['sam']}", headers=hs["tina"]).status_code == 200
    assert client.get(f"/api/classes/{k['id']}", headers=hs["sam"]).status_code == 404
    assert any("removed from the class" in t for t in _notices(client, hs["sam"]))
    mine = client.get(f"/api/projects/{copy['id']}", headers=hs["sam"]).json()
    assert mine["assignment_id"] is None and mine["can"]["manage_members"]
    assert client.get(f"/api/projects/{copy['id']}", headers=hs["tina"]).status_code == 404
    assert client.get(f"/api/projects/{sub['project_id']}", headers=hs["tina"]).status_code == 200
    roster = client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).json()
    assert roster["removed"] == 1 and roster["students"] == 1 and roster["submissions_total"] == 2
    assert {m["name"]: m["submissions"] for m in roster["members"] if m["role"] == "student"} == {"Sam": 1, "Sue": 1}
    row = next(r for r in client.get(f"/api/assignments/{a['id']}", headers=hs["tina"]).json()["students"]
               if r["user_id"] == ids["sam"])
    assert row["status"] == "removed" and row["copy"] is None and row["submissions"][0]["student_removed"] is True
    # the teacher cannot delete an assignment or the class with submissions
    for url in (f"/api/assignments/{a['id']}", f"/api/classes/{k['id']}"):
        r = client.request("DELETE", url, headers=hs["tina"], json={"submissions": 2})
        assert r.status_code == 409 and "close it instead" in r.json()["detail"]
    # "Delete this student's submissions": only with the number shown, only by the teacher
    url = f"/api/classes/{k['id']}/students/{ids['sam']}/submissions"
    assert client.request("DELETE", url, headers=hs["tina"], json={"submissions": 2}).status_code == 409
    assert client.request("DELETE", url, headers=hs["tom"], json={"submissions": 1}).status_code == 403
    assert client.request("DELETE", url, headers=hs["tina"], json={"submissions": 1}).json()["deleted"] == 1
    assert client.get(f"/api/projects/{sub['project_id']}", headers=hs["sam"]).status_code == 404
    # an admin deletes the class with its last submission, with the number; copies stay the students'
    r = client.request("DELETE", f"/api/classes/{k['id']}", headers=hs["admin"], json={})
    assert r.status_code == 409 and "(1)" in r.json()["detail"]
    r = client.request("DELETE", f"/api/classes/{k['id']}", headers=hs["admin"], json={"submissions": 1})
    assert r.status_code == 200 and r.json() == {"ok": True, "deleted_snapshots": 1, "released_copies": 1}
    assert client.get(f"/api/classes/{k['id']}", headers=hs["tina"]).status_code == 404
    sue = client.get("/api/projects", headers=hs["sue"]).json()
    assert [p["assignment_id"] for p in sue] == [None]


def test_a_teacher_deletes_what_has_no_submissions_and_tas_come_and_go(client, school):
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    copy = client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"]).json()
    assert client.get(f"/api/projects/{copy['id']}", headers=hs["tom"]).status_code == 200
    assert client.delete(f"/api/classes/{k['id']}/members/{ids['tom']}", headers=hs["tina"]).status_code == 200
    assert client.get(f"/api/projects/{copy['id']}", headers=hs["tom"]).status_code == 404
    assert client.get(f"/api/classes/{k['id']}", headers=hs["tom"]).status_code == 404
    r = client.request("DELETE", f"/api/assignments/{a['id']}", headers=hs["tina"])
    assert r.status_code == 200 and r.json()["released_copies"] == 1
    assert client.get(f"/api/projects/{copy['id']}", headers=hs["sam"]).json()["assignment_id"] is None
    assert client.request("DELETE", f"/api/classes/{k['id']}", headers=hs["tina"]).status_code == 200
    with session_factory()() as s:
        acts = [x.action for x in s.query(AuditLog).order_by(AuditLog.id) if x.action.startswith(("class.", "assignment."))]
    assert acts[:2] == ["class.created", "class.updated"] and acts[-3:] == ["class.ta_removed", "assignment.deleted",
                                                                            "class.deleted"]
    assert {"class.join_requested", "class.join_approved", "class.ta_added", "assignment.started"} <= set(acts)


def test_downloads(client, school):
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    hs, ids, tpl = school
    k, a = _course(client, hs, ids, tpl)
    client.post(f"/api/assignments/{a['id']}/start", headers=hs["sam"])
    client.post(f"/api/assignments/{a['id']}/submit", headers=hs["sam"], json={"note": "done, I think"})
    for who, want in (("tina", 200), ("tom", 200), ("admin", 200), ("sam", 403), ("dave", 404)):
        assert client.get(f"/api/classes/{k['id']}/submissions.csv", headers=hs[who]).status_code == want, who
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/classes/{k['id']}/submissions.csv",
                                                      headers=hs["tom"]).text)))
    assert len(rows) == 1 and rows[0]["student"] == "Sam" and rows[0]["email"] == "sam@example.org"
    assert rows[0]["assignment"] == "Bands of MoS2" and rows[0]["note"] == "done, I think" and rows[0]["files"] == "1"
    assert rows[0]["late"] == "no" and rows[0]["student_removed"] == "no"
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/classes/{k['id']}/submissions.zip", headers=hs["tina"]).content))
    names = z.namelist()
    base = f"Bands_of_MoS2/Sam_{ids['sam']}/submission_1/"
    assert "submissions.csv" in names and base + "inputs/model.json" in names and base + "jobs.json" in names
    assert z.read(base + "inputs/model.json") == b'{"model": 1}' and json.loads(z.read(base + "jobs.json")) == []
    with session_factory()() as s:
        got = [x.detail["format"] for x in s.query(AuditLog).filter_by(action="class.submissions_downloaded")]
    assert got.count("csv") == 4 and got.count("zip") == 1
