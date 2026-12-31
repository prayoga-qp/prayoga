# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Groups G3: making groups (site admin), joining (asking, by e-mail domain, as a student through a class), approval
by a group admin, the roles in a group (Teacher, Study coordinator; group admins appointed by a site admin), classes
and studies in a group, and the audit entries tagged with their group."""
import pytest


@pytest.fixture
def site(client, login, admin):
    hs = {n: login(f"{n}@{d}", n.title()) for n, d in (("gita", "iitb.example.org"), ("tina", "iitb.example.org"),
                                                       ("sam", "mail.example.org"), ("lara", "lab.example.org"), ("bob", "x.example.org"))}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    hs["admin"] = admin
    a = client.post("/api/admin/groups", headers=admin, json={"name": "IIT Bombay", "email_domains": ["@IITB.example.org"]})
    b = client.post("/api/admin/groups", headers=admin, json={"name": "Kapila lab", "kind": "lab",
                                                              "approval_required": False})
    assert a.status_code == b.status_code == 201, (a.text, b.text)
    return hs, ids, a.json()["id"], b.json()["id"]


def _audit(group_id=None, action=None):
    from prayoga_server.db import session_factory
    from prayoga_server.models import AuditLog
    with session_factory()() as s:
        q = s.query(AuditLog)
        if action:
            q = q.filter(AuditLog.action == action)
        return [(r.action, r.group_id, r.detail) for r in q.order_by(AuditLog.id)]


def test_making_groups(client, site):
    hs, ids, ga, gb = site
    admin = hs["admin"]
    assert client.post("/api/admin/groups", headers=admin, json={"name": "iit bombay"}).status_code == 409
    assert client.post("/api/admin/groups", headers=admin, json={"name": "X", "email_domains": ["not a domain"]}).status_code == 422
    assert client.post("/api/admin/groups", headers=admin, json={"name": "X", "kind": "club"}).status_code == 422
    assert client.post("/api/admin/groups", headers=hs["gita"], json={"name": "Mine"}).status_code == 403
    rows = {g["name"]: g for g in client.get("/api/admin/groups", headers=admin).json()}
    assert rows["IIT Bombay"]["email_domains"] == ["iitb.example.org"] and rows["Kapila lab"]["kind"] == "lab"
    r = client.patch(f"/api/admin/groups/{gb}", headers=admin, json={"email_domains": ["lab.example.org"], "name": "Kapila Lab"})
    assert r.json()["name"] == "Kapila Lab" and r.json()["email_domains"] == ["lab.example.org"]
    assert ("group.changed", gb, {"name": "Kapila Lab", "email_domains": ["lab.example.org"]}) in _audit(action="group.changed")
    # everyone sees the names (to ask to join) and their own membership
    mine = {g["name"]: g for g in client.get("/api/groups", headers=hs["bob"]).json()}
    assert set(mine) == {"IIT Bombay", "Kapila Lab"} and mine["IIT Bombay"]["membership"] is None


def test_joining_and_approval(client, login, site):
    hs, ids, ga, gb = site
    admin = hs["admin"]
    client.patch(f"/api/admin/groups/{gb}", headers=admin, json={"email_domains": ["lab.example.org"]})
    # by e-mail domain at the first login: pending (the group needs approval)
    ravi = login("ravi@iitb.example.org", "Ravi")
    me = client.get("/api/me", headers=ravi).json()
    assert [(g["name"], g["status"]) for g in me["groups"]] == [("IIT Bombay", "pending")]
    assert me["is_teacher"] is False
    # a group needing no approval: active at once
    lara2 = login("lara2@lab.example.org", "Lara Two")
    assert [(g["name"], g["status"]) for g in client.get("/api/me", headers=lara2).json()["groups"]] == [("Kapila lab", "active")]
    # asking to join
    r = client.post(f"/api/groups/{ga}/join", headers=hs["bob"], json={"message": "I work on 2D magnets"})
    assert r.status_code == 201 and r.json()["status"] == "pending"
    assert client.post(f"/api/groups/{ga}/join", headers=hs["bob"], json={}).status_code == 409
    assert client.post(f"/api/groups/{gb}/join", headers=hs["bob"], json={}).json()["status"] == "active"
    # the group admin: appointed by a site admin only, then approves
    assert client.get(f"/api/groups/{ga}/members", headers=hs["gita"]).status_code == 404
    assert client.post(f"/api/groups/{ga}/members", headers=admin, json={"who": "gita@iitb.example.org"}).status_code == 201
    assert client.patch(f"/api/groups/{ga}/members/{ids['gita']}", headers=admin, json={"group_admin": True}).json()["group_admin"]
    pending = [m["name"] for m in client.get(f"/api/groups/{ga}/members?status=pending", headers=hs["gita"]).json()]
    assert pending == ["Bob", "Ravi"]
    assert client.post(f"/api/groups/{ga}/members/{ids['bob']}/approve", headers=hs["gita"]).json()["status"] == "active"
    rid = client.get("/api/me", headers=ravi).json()["id"]
    assert client.post(f"/api/groups/{ga}/members/{rid}/decline", headers=hs["gita"]).json() == {"ok": True}
    assert client.get("/api/me", headers=ravi).json()["groups"] == []
    notes = [n["title"] for n in client.get("/api/me/notifications", headers=hs["bob"]).json()]
    assert "You are a member of IIT Bombay" in notes
    # a group admin manages only their group, and does not appoint group admins
    assert client.get(f"/api/groups/{gb}/members", headers=hs["gita"]).status_code == 404
    assert client.patch(f"/api/groups/{ga}/members/{ids['bob']}", headers=hs["gita"], json={"group_admin": True}).status_code == 403
    for action in ("group.join_requested", "group.member_approved", "group.member_declined"):
        assert all(g == ga for _a, g, _d in _audit(action=action)), action


def test_roles_classes_and_studies(client, login, site):
    hs, ids, ga, gb = site
    admin = hs["admin"]
    client.post(f"/api/groups/{ga}/members", headers=admin, json={"who": "gita@iitb.example.org"})
    client.patch(f"/api/groups/{ga}/members/{ids['gita']}", headers=admin, json={"group_admin": True})
    # the group admin gives Teacher (the person becomes a full member)
    r = client.patch(f"/api/groups/{ga}/members/{ids['tina']}", headers=hs["gita"], json={"teacher": True})
    assert r.status_code == 404                                         # not a member yet
    client.post(f"/api/groups/{ga}/members", headers=hs["gita"], json={"who": "tina@iitb.example.org"})
    assert client.patch(f"/api/groups/{ga}/members/{ids['tina']}", headers=hs["gita"], json={"teacher": True}).json()["teacher"]
    assert client.get("/api/me", headers=hs["tina"]).json()["is_teacher"] is True
    k = client.post("/api/classes", headers=hs["tina"], json={"title": "Nano"}).json()
    assert k["group_id"] == ga and k["group"] == "IIT Bombay"
    # teaching in two groups: name the group; not one you do not teach in
    client.patch("/api/admin/users/{}".format(ids["tina"]), headers=admin, json={"teacher": True, "group_id": gb})
    assert client.post("/api/classes", headers=hs["tina"], json={"title": "Lab course"}).status_code == 422
    assert client.post("/api/classes", headers=hs["tina"], json={"title": "Lab", "group_id": gb}).json()["group_id"] == gb
    other = client.post("/api/admin/groups", headers=admin, json={"name": "Elsewhere"}).json()["id"]
    assert client.post("/api/classes", headers=hs["tina"], json={"title": "X", "group_id": other}).status_code == 403
    groups = client.get("/api/classes", headers=hs["tina"]).json()["teaching_groups"]
    assert [g["name"] for g in groups] == ["IIT Bombay", "Kapila lab"]
    # a student approved into the class: a student-only member of its group (no rights there)
    client.patch(f"/api/classes/{k['id']}", headers=hs["tina"], json={"status": "open"})
    client.post("/api/classes/join", headers=hs["sam"], json={"code": k["join_code"]})
    client.post(f"/api/classes/{k['id']}/requests/{ids['sam']}/approve", headers=hs["tina"])
    sam = client.get("/api/me", headers=hs["sam"]).json()["groups"]
    assert [(g["name"], g["status"], g["student_only"]) for g in sam] == [("IIT Bombay", "active", True)]
    # a role makes a student-only member full; student-only takes the roles away
    r = client.patch(f"/api/groups/{ga}/members/{ids['sam']}", headers=hs["gita"], json={"study_coordinator": True})
    assert r.json()["student_only"] is False and r.json()["study_coordinator"] is True
    r = client.patch(f"/api/groups/{ga}/members/{ids['sam']}", headers=hs["gita"], json={"student_only": True})
    assert r.json()["student_only"] is True and r.json()["study_coordinator"] is False
    assert client.get("/api/me", headers=hs["sam"]).json()["is_study_coordinator"] is False
    # studies belong to a group; a class's coordinators need the role in the class's group
    client.post(f"/api/groups/{gb}/join", headers=hs["lara"], json={})
    client.patch(f"/api/admin/users/{ids['lara']}", headers=admin, json={"study_coordinator": True, "group_id": gb})
    st = client.post("/api/study/studies", headers=hs["lara"], json={"title": "Lab study"}).json()
    assert st["group_id"] == gb and st["group"] == "Kapila lab"
    assert client.post("/api/study/studies", headers=admin, json={"title": "Any"}).status_code == 422   # 3 groups
    assert client.post("/api/study/studies", headers=admin, json={"title": "Any", "group_id": ga}).json()["group_id"] == ga
    r = client.put(f"/api/admin/classes/{k['id']}/coordinators", headers=admin, json={"user_ids": [ids["lara"]]})
    assert r.status_code == 422 and "class's group" in r.json()["detail"]
    # every one of these is in the group's audit
    tagged = _audit(action="group.role")
    assert {(g, d["role"]) for _a, g, d in tagged} >= {(ga, "teacher"), (gb, "teacher"), (gb, "study_coordinator")}
    assert ("class.created", ga) in [(a, g) for a, g, _d in _audit(action="class.created")]


def test_teacher_request_in_a_group(client, site):
    hs, ids, ga, gb = site
    admin = hs["admin"]
    client.post(f"/api/groups/{gb}/join", headers=hs["lara"], json={})
    r = client.post("/api/me/access-requests", headers=hs["lara"], json={"limit_key": "role.teacher", "message": "Labs"})
    assert r.status_code == 201 and r.json()["group_id"] == gb, r.text                                   # her only group
    d = client.post(f"/api/admin/access-requests/{r.json()['id']}", headers=admin, json={"approve": True})
    assert d.json()["group_id"] == gb
    assert [(g["name"], g["teacher"]) for g in client.get("/api/me", headers=hs["lara"]).json()["groups"]] == [("Kapila lab", True)]
    assert client.post("/api/me/access-requests", headers=hs["lara"],
                       json={"limit_key": "role.teacher", "message": "x", "group_id": gb}).status_code == 409
    # Bob, in no group, on a site of two groups: the request has none; approving needs one
    r = client.post("/api/me/access-requests", headers=hs["bob"], json={"limit_key": "role.teacher", "message": "Quantum mechanics"})
    assert r.status_code == 201 and r.json()["group_id"] is None, r.text
    d = client.post(f"/api/admin/access-requests/{r.json()['id']}", headers=admin, json={"approve": True})
    assert d.status_code == 422 and "Choose the group" in d.json()["detail"]
    d = client.post(f"/api/admin/access-requests/{r.json()['id']}", headers=admin, json={"approve": True, "group_id": ga})
    assert d.status_code == 200 and client.get("/api/me", headers=hs["bob"]).json()["groups"][0]["teacher"] is True


def test_removing(client, site):
    hs, ids, ga, gb = site
    admin = hs["admin"]
    client.post(f"/api/groups/{ga}/members", headers=admin, json={"who": "gita@iitb.example.org"})
    client.patch(f"/api/groups/{ga}/members/{ids['gita']}", headers=admin, json={"group_admin": True})
    client.post(f"/api/groups/{ga}/members", headers=hs["gita"], json={"who": "tina@iitb.example.org"})
    assert client.delete(f"/api/groups/{ga}/members/{ids['gita']}", headers=hs["gita"]).status_code == 403
    assert client.delete(f"/api/groups/{ga}/members/{ids['tina']}", headers=hs["gita"]).json() == {"ok": True}
    assert client.get("/api/me", headers=hs["tina"]).json()["groups"] == []
