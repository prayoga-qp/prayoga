# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""G4: what a group admin sees and does - only within their groups. Two groups, A and B, each with a teacher, a class
with a student, a study with a coordinator; Ann administers A, Bea administers B. Ann sees and manages A's members,
Teacher requests, classes (a read-only look, logged with the group), studies (no wording, documents or export), the
usage report and audit log of A - and nothing of B; site-wide things stay with the site admins. A TA from another
group (a co-teacher elsewhere) is shown as outside the group, has no rights in it, is removable by the class group's
admins, and adding them is logged in both groups. (The route walk of every route is G6.)"""
import csv
import io

import pytest


@pytest.fixture
def two(client, login, admin):
    names = ("ann", "tina", "sam", "cora", "lara", "bea", "tom", "sue", "olaf", "bob")
    hs = {n: login(f"{n}@example.org", n.title()) for n in names}
    ids = {n: client.get("/api/me", headers=h).json()["id"] for n, h in hs.items()}
    hs["admin"] = admin
    A = client.post("/api/admin/groups", headers=admin, json={"name": "Group A"}).json()["id"]
    B = client.post("/api/admin/groups", headers=admin, json={"name": "Group B"}).json()["id"]
    for g, people in ((A, ("ann", "tina", "cora", "lara")), (B, ("bea", "tom", "olaf", "bob"))):
        for n in people:
            assert client.post(f"/api/groups/{g}/members", headers=admin, json={"who": f"{n}@example.org"}).status_code == 201
    for g, n in ((A, "ann"), (B, "bea")):
        client.patch(f"/api/groups/{g}/members/{ids[n]}", headers=admin, json={"group_admin": True})
    for g, n in ((A, "tina"), (B, "tom")):
        client.patch(f"/api/admin/users/{ids[n]}", headers=admin, json={"teacher": True, "group_id": g})
    client.patch(f"/api/admin/users/{ids['cora']}", headers=admin, json={"study_coordinator": True, "group_id": A})
    k = {}
    for g, t, s in ((A, "tina", "sam"), (B, "tom", "sue")):
        c = client.post("/api/classes", headers=hs[t], json={"title": f"Class {t}"}).json()
        client.patch(f"/api/classes/{c['id']}", headers=hs[t], json={"status": "open"})
        client.post("/api/classes/join", headers=hs[s], json={"code": c["join_code"]})
        client.post(f"/api/classes/{c['id']}/requests/{ids[s]}/approve", headers=hs[t])
        k[g] = c["id"]
    st = {g: client.post("/api/study/studies", headers=admin, json={"title": f"Study {g[:4]}", "group_id": g}).json()["id"]
          for g in (A, B)}
    return hs, ids, A, B, k, st


def _ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def test_users_and_requests(client, two):
    hs, ids, A, B, k, st = two
    ann = hs["ann"]
    names = {u["name"] for u in _ok(client.get("/api/admin/users", headers=ann))}
    assert names == {"Ann", "Tina", "Sam", "Cora", "Lara"}                # Sam: a student-only member of A
    for n in ("tom", "bea", "sue", "olaf"):
        assert client.get(f"/api/admin/users/{ids[n]}", headers=ann).status_code == 404
        assert client.patch(f"/api/admin/users/{ids[n]}", headers=ann, json={"status": "disabled"}).status_code == 404
    # within A: the account's status and the roles in A; not plans, limits, site roles or illustrative projects
    assert _ok(client.patch(f"/api/admin/users/{ids['lara']}", headers=ann, json={"status": "disabled"}))["status"] == "disabled"
    for body in ({"plan": "advanced"}, {"role": "admin"}, {"examples_closed": True}, {"set_overrides": {"jobs.max_per_day": 99}}):
        assert client.patch(f"/api/admin/users/{ids['lara']}", headers=ann, json=body).status_code == 403, body
    assert client.patch(f"/api/admin/users/{ids['tina']}", headers=ann, json={"teacher": True, "group_id": B}).status_code == 403
    u = _ok(client.patch(f"/api/admin/users/{ids['lara']}", headers=ann, json={"teacher": True}))
    assert [(g["name"], g["teacher"]) for g in u["groups"]] == [("Group A", True)]
    # site-wide pages stay with the site admins
    for m, url in (("GET", "/api/admin/jobs"), ("POST", "/api/admin/plans"), ("POST", "/api/admin/cleanup"),
                   ("GET", f"/api/admin/users/{ids['tina']}/projects"), ("GET", f"/api/admin/users/{ids['tina']}/jobs"),
                   ("GET", "/api/admin/feedback"), ("GET", "/api/admin/groups")):
        assert client.request(m, url, headers=ann, json={"key": "x1", "name": "X"} if m == "POST" else None).status_code == 403, url
    assert _ok(client.get("/api/admin/plans", headers=ann))                 # read: the plan names
    assert client.get("/api/admin/users", headers=hs["tina"]).status_code == 403   # not an admin at all
    # Teacher requests: those made in A
    rq = _ok(client.post("/api/me/access-requests", headers=hs["cora"], json={"limit_key": "role.teacher", "message": "Labs in A"}), 201)
    rb = _ok(client.post("/api/me/access-requests", headers=hs["bob"], json={"limit_key": "role.teacher", "message": "Labs in B"}), 201)
    assert [r["id"] for r in _ok(client.get("/api/admin/access-requests", headers=ann))] == [rq["id"]]
    assert client.post(f"/api/admin/access-requests/{rb['id']}", headers=ann, json={"approve": True}).status_code == 404
    assert _ok(client.post(f"/api/admin/access-requests/{rq['id']}", headers=ann, json={"approve": True}))["group_id"] == A
    # the usage report and the audit log: A only
    rows = list(csv.DictReader(io.StringIO(client.get("/api/admin/usage.csv", headers=ann).text)))
    assert {r["name"] for r in rows} == {"Ann", "Tina", "Sam", "Cora", "Lara"}
    log = _ok(client.get("/api/admin/audit?limit=1000", headers=ann))
    assert log and {a["group_id"] for a in log} == {A}
    assert {"class.created", "group.role", "admin.access_approved"} <= {a["action"] for a in log}
    activity = _ok(client.get(f"/api/admin/users/{ids['tina']}/activity", headers=ann))
    assert activity and all(a["action"] != "group.member_added" or a["detail"].get("user") for a in activity)
    assert client.get(f"/api/admin/users/{ids['tom']}/activity", headers=ann).status_code == 404


def test_classes_and_tas(client, two):
    hs, ids, A, B, k, st = two
    ann, bea = hs["ann"], hs["bea"]
    assert [c["id"] for c in _ok(client.get("/api/admin/classes", headers=ann))] == [k[A]]
    assert client.patch(f"/api/admin/classes/{k[A]}", headers=ann, json={"advanced": True}).status_code == 403
    # the read-only look at A's class (logged with A), nothing of B's
    c = _ok(client.get(f"/api/classes/{k[A]}", headers=ann))
    assert c["my_role"] is None and c["can"]["view_roster"] and not c["can"]["edit"] and not c["can"]["delete"]
    assert client.get(f"/api/classes/{k[A]}/submissions.csv", headers=ann).status_code == 200
    assert client.patch(f"/api/classes/{k[A]}", headers=ann, json={"title": "Mine"}).status_code == 404   # as a site admin
    for url in (f"/api/classes/{k[B]}", f"/api/classes/{k[B]}/submissions.csv"):
        assert client.get(url, headers=ann).status_code == 404
    views = [a for a in _ok(client.get("/api/admin/audit?limit=1000", headers=ann)) if a["action"] == "admin.view"]
    assert views and all(a["target"] == f"class:{k[A]}" for a in views)
    # a TA from group B in A's class: outside the group, no rights in A, removable by A's admins, logged in both
    _ok(client.post(f"/api/classes/{k[A]}/tas", headers=hs["tina"], json={"who": "olaf@example.org"}), 201)
    members = {m["name"]: m for m in _ok(client.get(f"/api/classes/{k[A]}", headers=hs["tina"]))["members"]}
    assert members["Olaf"]["outside_group"] is True
    assert all(g["name"] != "Group A" for g in _ok(client.get("/api/me", headers=hs["olaf"]))["groups"])
    added = {(a["group_id"], a["detail"].get("outside_group")) for a in
             _ok(client.get("/api/admin/audit?limit=1000", headers=hs["admin"])) if a["action"] == "class.ta_added"}
    assert added == {(A, True), (B, True)}
    assert any(a["action"] == "class.ta_added" for a in _ok(client.get("/api/admin/audit", headers=bea)))
    assert client.delete(f"/api/classes/{k[A]}/members/{ids['olaf']}", headers=bea).status_code in (403, 404)
    assert _ok(client.delete(f"/api/classes/{k[A]}/members/{ids['olaf']}", headers=ann))
    assert "Olaf" not in {m["name"] for m in _ok(client.get(f"/api/classes/{k[A]}", headers=hs["tina"]))["members"]}
    # a group admin does not remove students (that is the teacher's)
    assert client.delete(f"/api/classes/{k[A]}/members/{ids['sam']}", headers=ann).status_code == 404


def test_studies(client, two):
    hs, ids, A, B, k, st = two
    ann = hs["ann"]
    assert [s["id"] for s in _ok(client.get("/api/study/studies", headers=ann))] == [st[A]]
    assert client.get(f"/api/study/studies/{st[B]}", headers=ann).status_code == 404
    assert _ok(client.post(f"/api/study/studies/{st[A]}/pause", headers=ann, json={"paused": True}))["status"] == "paused"
    assert client.patch(f"/api/study/studies/{st[A]}", headers=ann, json={"text": "New wording"}).status_code == 403
    assert client.post(f"/api/study/studies/{st[A]}/documents", headers=ann,
                       json={"kind": "info_sheet", "name": "a.pdf", "content_b64": "JVBERg=="}).status_code == 403
    assert client.get(f"/api/study/studies/{st[A]}/export.zip", headers=ann).status_code in (404, 409)
    # coordinators: of A's study and class, by A's admin; not B's
    assert _ok(client.post(f"/api/study/studies/{st[A]}/coordinators", headers=ann, json={"who": "cora@example.org"}), 201)
    assert client.post(f"/api/study/studies/{st[B]}/coordinators", headers=ann, json={"who": "cora@example.org"}).status_code == 404
    assert [c["name"] for c in _ok(client.get("/api/admin/study-coordinators", headers=ann))] == ["Cora"]
    assert _ok(client.put(f"/api/admin/classes/{k[A]}/coordinators", headers=ann, json={"user_ids": [ids["cora"]]}))
    assert client.put(f"/api/admin/classes/{k[B]}/coordinators", headers=ann, json={"user_ids": []}).status_code == 404
    assert client.put(f"/api/admin/classes/{k[A]}/coordinators", headers=hs["tina"], json={"user_ids": []}).status_code == 403
    # groups: B's members are not Ann's business
    assert client.get(f"/api/groups/{B}/members", headers=ann).status_code == 404


def test_user_page_classes_studies_and_candidates(client, two):
    """G5's data: a user's classes (teacher or TA) and studies (coordinated) on the admin user page - a group admin
    sees those of their groups; Admin -> Classes of one group; who a group admin may add."""
    hs, ids, A, B, k, st = two
    admin, ann = hs["admin"], hs["ann"]
    client.post(f"/api/classes/{k[B]}/tas", headers=hs["tom"], json={"who": "tina@example.org"})     # Tina: TA in B
    rows = _ok(client.get(f"/api/admin/users/{ids['tina']}/classes", headers=admin))
    assert sorted((r["group"], r["role"]) for r in rows) == [("Group A", "teacher"), ("Group B", "ta")]
    assert {"students", "assignments", "last_activity", "status"} <= set(rows[0])
    assert [(r["group"], r["role"]) for r in _ok(client.get(f"/api/admin/users/{ids['tina']}/classes", headers=ann))] == \
        [("Group A", "teacher")]
    assert client.get(f"/api/admin/users/{ids['tom']}/classes", headers=ann).status_code == 404
    client.post(f"/api/study/studies/{st[A]}/coordinators", headers=admin, json={"who": "cora@example.org"})
    s = _ok(client.get(f"/api/admin/users/{ids['cora']}/studies", headers=ann))
    assert [(x["id"], x["group"], x["coordinates"]) for x in s] == [(st[A], "Group A", "study")]
    assert {"status", "classes", "consents", "approval"} <= set(s[0])
    assert [c["id"] for c in _ok(client.get(f"/api/admin/classes?group_id={B}", headers=admin))] == [k[B]]
    assert _ok(client.get(f"/api/admin/classes?group_id={B}", headers=ann)) == []
    found = [c["name"] for c in _ok(client.get(f"/api/groups/{A}/candidates?q=o", headers=ann))]
    assert found == []                                                   # two letters at least
    found = [c["name"] for c in _ok(client.get(f"/api/groups/{A}/candidates?q=ob", headers=ann))]
    assert found == ["Bob"]                                              # not Tina (a member already)
    assert client.get(f"/api/groups/{B}/candidates?q=ti", headers=ann).status_code == 404
